import json
import math
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import numpy as np

from validation.a1_hydrology_protocol import (METHODOLOGICAL_LIMITS, NRMSE_PASS_PCT, NSE_DISPLAY_FLOOR,
    SCIPY_UNAVAILABLE_REASON, PERIOD_ORDER, SENSORS, _assert_registered_grid, _block_bootstrap_rmse_ci,
    _matched_arrays, _onset_time, _pooled_fit_residuals, _raw_signed_diagnostic, _stat,
    _verify_positive_part_relationship, pooled_fit_residual_normality, main, run_task,
    sensor_period_statistics, source_hydrology_protocol, write_metrics_view, write_parity_view,
    write_residual_normality_view, write_sensor_residuals_view, write_pressure_chart_workbook,
    CAL_HELD_OUT_VARIANT, FIT_VARIANT, OBSERVATION_VARIANT, _series, PERIODS)
from validation.external_cases import A1_CASE
from validation.reference_history import compare, read_history, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
ORACLE_PATH = (DROPBOX_ROOT / 'Progress/303_Codex_A1_Adapter_Acceptance_and_Hydrology_Protocol_2026-12-29'
                / 'source_hydrology_stat_oracles.json')
VALIDATE_STATS_ORACLE_PATH = (DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/A1_validated_code/'
                               'A1_validated_code/reference_results/stats.json')


class StatFormulaTests(unittest.TestCase):
    """Direct, hand-verified checks of _stat, decoupled from the history/
    sensor plumbing -- a concrete small oracle in the style Worker284's own
    guidance doc used: o=[1,2,3], m=[0,3,3] -> errors=[-1,1,0]."""

    def test_hand_verified_bias_mae_rmse_max_abs(self):
        o, m = np.array([1.0, 2.0, 3.0]), np.array([0.0, 3.0, 3.0])
        rng = np.random.default_rng(1)
        got = _stat(o, m, rng, peak=3.0)
        self.assertEqual(got['n'], 3)
        self.assertAlmostEqual(got['bias'], 0.0)          # mean(-1,1,0)
        self.assertAlmostEqual(got['mae'], 2 / 3)          # mean(1,1,0)
        self.assertAlmostEqual(got['rmse'], math.sqrt(2 / 3))
        self.assertAlmostEqual(got['max_abs'], 1.0)
        self.assertAlmostEqual(got['nrmse_pct'], 100 * math.sqrt(2 / 3) / 3.0)
        self.assertIsNone(got['nrmse_undefined_reason'])

    def test_hand_verified_slope_and_intercept(self):
        # Same o=[1,2,3], m=[0,3,3] oracle as above. OLS of m on o:
        # cov(o,m)=mean([(1-2)(0-2),(2-2)(3-2),(3-2)(3-2)])=mean([2,0,1])=1
        # var(o)=mean([1,0,1])=2/3 -> slope=1/(2/3)=1.5, intercept=2-1.5*2=-1.
        o, m = np.array([1.0, 2.0, 3.0]), np.array([0.0, 3.0, 3.0])
        rng = np.random.default_rng(1)
        got = _stat(o, m, rng, peak=3.0)
        self.assertAlmostEqual(got['slope'], 1.5)
        self.assertAlmostEqual(got['intercept'], -1.0)
        self.assertIsNone(got['slope_intercept_undefined_reason'])
        # Cross-check the SAME two arrays against two independent numpy
        # code paths (polyfit, lstsq) -- not just the hand derivation.
        slope_pf, intercept_pf = np.polyfit(o, m, 1)
        self.assertAlmostEqual(got['slope'], slope_pf)
        self.assertAlmostEqual(got['intercept'], intercept_pf)
        A = np.vstack([o, np.ones_like(o)]).T
        slope_ls, intercept_ls = np.linalg.lstsq(A, m, rcond=None)[0]
        self.assertAlmostEqual(got['slope'], slope_ls)
        self.assertAlmostEqual(got['intercept'], intercept_ls)

    def test_slope_and_intercept_are_exact_on_a_perfectly_linear_series(self):
        # By construction m = 2*o + 5 exactly for every point -> the UNIQUE
        # OLS solution is exactly slope=2, intercept=5 (zero residual), not
        # just close to it.
        o = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        m = 2.0*o + 5.0
        rng = np.random.default_rng(1)
        got = _stat(o, m, rng, peak=15.0)
        self.assertAlmostEqual(got['slope'], 2.0, places=10)
        self.assertAlmostEqual(got['intercept'], 5.0, places=10)
        # NOTE: rmse here is stat()'s own m-o error, NOT the regression
        # residual -- a perfect o/m linear relationship does not make it 0.

    def test_onset_time_hand_verified_interpolated_crossing(self):
        # Crosses lvl=0.5 strictly between indices 1 (0.3) and 2 (0.7):
        # interp(0.5, [0.3,0.7], [1,2]) = 1 + (0.5-0.3)/(0.7-0.3) = 1.5.
        times = np.array([0.0, 1.0, 2.0, 3.0])
        values = np.array([0.0, 0.3, 0.7, 0.9])
        self.assertAlmostEqual(_onset_time(times, values), 1.5)

    def test_onset_time_is_zero_when_the_very_first_sample_already_exceeds(self):
        times = np.array([0.0, 1.0, 2.0])
        values = np.array([0.6, 0.7, 0.9])
        self.assertEqual(_onset_time(times, values), 0.0)

    def test_onset_time_is_none_when_the_series_never_exceeds_the_threshold(self):
        times = np.array([0.0, 1.0, 2.0])
        values = np.array([0.1, 0.2, 0.3])
        self.assertIsNone(_onset_time(times, values))

    def test_onset_time_respects_a_non_default_level(self):
        times = np.array([0.0, 1.0, 2.0, 3.0])
        values = np.array([0.0, 1.0, 2.0, 3.0])  # exact integers -> exact crossing
        self.assertAlmostEqual(_onset_time(times, values, lvl=1.5), 1.5)

    def test_slope_and_intercept_undefined_when_observed_series_has_zero_variance(self):
        # SAME fixture as the r2/kge zero-variance test above: the source's
        # own stat() guards slope/intercept with the identical condition
        # (`if o.std() > 0 and m.std() > 0 else None`) it uses for sl.
        o, m = np.array([2.0, 2.0, 2.0, 2.0]), np.array([1.0, 2.0, 3.0, 2.5])
        rng = np.random.default_rng(1)
        got = _stat(o, m, rng, peak=2.0)
        self.assertIsNone(got['slope'])
        self.assertIsNone(got['intercept'])
        self.assertIn('zero variance', got['slope_intercept_undefined_reason'])

    def test_nrmse_uses_the_peak_argument_not_this_windows_own_max(self):
        # A caller passing a WHOLE-RECORD peak that is larger than this
        # window's own observed max must change the NRMSE denominator --
        # this is the exact source semantic (sensor_period_statistics always
        # passes the whole 0-26h peak, never a per-window one).
        o, m = np.array([1.0, 2.0]), np.array([1.0, 2.0])
        rng = np.random.default_rng(1)
        window_peak = _stat(o, m, rng, peak=2.0)['nrmse_pct']
        whole_record_peak = _stat(o, m, rng, peak=10.0)['nrmse_pct']
        self.assertAlmostEqual(window_peak, 0.0)
        self.assertAlmostEqual(whole_record_peak, 0.0)  # both zero here (exact match)
        o2, m2 = np.array([1.0, 2.0]), np.array([1.0, 3.0])  # now a real error exists
        self.assertGreater(_stat(o2, m2, rng, peak=2.0)['nrmse_pct'], _stat(o2, m2, rng, peak=10.0)['nrmse_pct'])

    def test_r2_and_kge_undefined_when_observed_series_has_zero_variance(self):
        o, m = np.array([2.0, 2.0, 2.0, 2.0]), np.array([1.0, 2.0, 3.0, 2.5])
        rng = np.random.default_rng(1)
        got = _stat(o, m, rng, peak=2.0)
        self.assertIsNone(got['r2'])
        self.assertIn('zero variance', got['r2_undefined_reason'])
        self.assertIsNone(got['kge'])
        self.assertIn('zero variance', got['kge_undefined_reason'])
        # NSE is undefined for exactly the same reason here (ss = sum((o-mean(o))^2) = 0).
        self.assertIsNone(got['nse'])

    def test_kge_undefined_when_observed_mean_is_not_positive_even_if_r_is_defined(self):
        o, m = np.array([-1.0, 0.0, 1.0]), np.array([-2.0, 0.5, 2.0])  # mean(o) == 0, nonzero variance
        rng = np.random.default_rng(1)
        got = _stat(o, m, rng, peak=1.0)
        self.assertIsNotNone(got['r2'])  # correlation itself is well-defined
        self.assertIsNone(got['kge'])
        self.assertIn('not positive', got['kge_undefined_reason'])

    def test_nrmse_undefined_when_peak_is_zero(self):
        o, m = np.array([0.0, 0.0, 0.0]), np.array([0.0, 0.1, -0.1])
        rng = np.random.default_rng(1)
        got = _stat(o, m, rng, peak=0.0)
        self.assertIsNone(got['nrmse_pct'])
        self.assertIn('peak is zero', got['nrmse_undefined_reason'])

    def test_bootstrap_ci_undefined_below_block_size(self):
        errors = np.array([1.0, -1.0, 2.0])  # n=3 < BOOTSTRAP_BLOCK(8)
        rng = np.random.default_rng(1)
        lo, hi, reason = _block_bootstrap_rmse_ci(errors, rng)
        self.assertIsNone(lo)
        self.assertIsNone(hi)
        self.assertIn('fewer than', reason)

    def test_bootstrap_ci_defined_at_or_above_block_size(self):
        errors = np.array([1.0, -1.0, 2.0, -2.0, 0.5, -0.5, 1.5, -1.5])  # n=8
        rng = np.random.default_rng(1)
        lo, hi, reason = _block_bootstrap_rmse_ci(errors, rng)
        self.assertIsNone(reason)
        self.assertIsNotNone(lo)
        self.assertIsNotNone(hi)
        self.assertLessEqual(lo, hi)

    def test_bootstrap_ci_is_deterministic_given_a_fresh_seeded_rng(self):
        errors = np.array([1.0, -1.0, 2.0, -2.0, 0.5, -0.5, 1.5, -1.5, 0.2, -0.3])
        a = _block_bootstrap_rmse_ci(errors, np.random.default_rng(1))
        b = _block_bootstrap_rmse_ci(errors, np.random.default_rng(1))
        self.assertEqual(a, b)


# The source's OWN quarter-hour grid (105 points, 0..26h -- see the
# module's _QUARTER_HOUR_GRID/_assert_registered_grid, added per Codex's
# A13: a history on any other grid is now rejected outright, so every
# structural fixture must use this exact grid too). fit sees all 105;
# cal (through_h=20 incl.) sees 81 (indices 0..80); held_out ((20,26]
# excl./incl.) sees the remaining 24 (indices 81..104) -- both comfortably
# >= BOOTSTRAP_BLOCK(8), so (unlike an arbitrary coarser grid) the bootstrap
# is always defined for every period on a real quarter-hour history; the
# <8-sample-undefined path is covered directly at the unit level instead
# (test_bootstrap_ci_undefined_below_block_size above).
_TIMES = tuple(round(i*0.25, 10) for i in range(105))
_OBS = tuple(2.0 + 0.5*math.sin(i*0.3) + 0.02*i for i in range(105))
# full/_raw: obs shifted down (guarantees negative raw values early on, so
# the positive-part clip is nontrivial) plus a small varying perturbation.
_FULL_RAW = tuple(v - 2.3 + 0.1*math.cos(i*0.37) for i, v in enumerate(_OBS))
_FINE_RAW = tuple(v - 2.35 + 0.1*math.cos(i*0.33) for i, v in enumerate(_OBS))
# split/_raw: shifted down like full/fine through cal (i<=80, t<=20h --
# guarantees negative values there too, same as full/fine_raw, so the
# positive-part clip genuinely bites for 'split' as well), then diverges
# sharply for held_out (i>80) so held_out's own stats are non-degenerate
# and clearly distinguishable from cal's.
_SPLIT_RAW = tuple((v - 2.1 + 0.1*math.cos(i*0.41)) if i <= 80 else (v + 8.0 + 0.1*math.sin(i))
                    for i, v in enumerate(_OBS))


def _structural_history():
    rows = []
    for sensor in SENSORS:
        for t, v in zip(_TIMES, _OBS):
            rows.append(row(t, 'pore_pressure', sensor, 'observations', v))
        for raw_variant, values in (('full_raw', _FULL_RAW), ('split_raw', _SPLIT_RAW), ('fine_raw', _FINE_RAW)):
            clipped_variant = raw_variant.removesuffix('_raw')
            for t, v in zip(_TIMES, values):
                rows.append(row(t, 'pore_pressure', sensor, raw_variant, v))
                rows.append(row(t, 'pore_pressure', sensor, clipped_variant, max(v, 0.0)))
    return rows


class PositivePartRelationshipTests(unittest.TestCase):
    def test_accepts_a_genuine_positive_part_pair(self):
        rows = _structural_history()
        _verify_positive_part_relationship(rows, 'full', 'full_raw', 'P2')  # must not raise

    def test_rejects_a_variant_that_is_not_actually_the_positive_part(self):
        rows = _structural_history()
        for r in rows:
            if r['variant'] == 'full' and r['location_id'] == 'P2' and r['time_h'] == 0.0:
                r['value'] = 99.0  # no longer max(full_raw, 0) == max(-0.5, 0) == 0.0
        with self.assertRaisesRegex(ValueError, 'is not exactly the positive part'):
            _verify_positive_part_relationship(rows, 'full', 'full_raw', 'P2')

    def test_rejects_mismatched_time_keys(self):
        rows = [r for r in _structural_history() if not (r['variant'] == 'full_raw' and r['location_id'] == 'P2' and r['time_h'] == 26.0)]
        with self.assertRaisesRegex(ValueError, 'missing or mismatched time keys'):
            _verify_positive_part_relationship(rows, 'full', 'full_raw', 'P2')


class RegisteredGridTests(unittest.TestCase):
    """Codex's A13: a block of 8 samples means 2h ONLY on the actual
    quarter-hour grid, so every sensor/variant must be checked against it
    directly -- not just paired agreement with its own counterpart."""

    def test_accepts_the_real_quarter_hour_grid(self):
        rows = _structural_history()
        _assert_registered_grid(rows, 'observations', 'P2')  # must not raise
        _assert_registered_grid(rows, 'full', 'P2')
        _assert_registered_grid(rows, 'full_raw', 'P2')

    def test_rejects_a_missing_sample(self):
        rows = [r for r in _structural_history() if not (r['variant'] == 'full' and r['location_id'] == 'P3' and r['time_h'] == 13.0)]
        with self.assertRaisesRegex(ValueError, 'not exactly the source'):
            _assert_registered_grid(rows, 'full', 'P3')

    def test_rejects_an_irregular_grid_even_with_the_same_sample_count(self):
        # Same COUNT (105) as the real grid, but shifted by one quarter-
        # hour throughout -- a mere count check would miss this.
        rows = [row(r['time_h'] + 0.25 if r['variant'] == 'full' and r['location_id'] == 'P2' else r['time_h'],
                    r['quantity'], r['location_id'], r['variant'], r['value'])
                for r in _structural_history()]
        with self.assertRaisesRegex(ValueError, 'not exactly the source'):
            _assert_registered_grid(rows, 'full', 'P2')


class RawSignedDiagnosticTests(unittest.TestCase):
    """Codex's 303/A13: the original signed-pressure diagnostic must be
    PERSISTED per sensor/period, reusing compare() directly (not a new
    raw-stat/bootstrap kernel) and kept separate from the clipped source
    metrics."""

    def test_matches_an_independent_compare_call_on_the_raw_variant(self):
        rows = _structural_history()
        got = _raw_signed_diagnostic(rows, 'full_raw', 'P2', after_h=None, through_h=26.0)
        expected = compare([r for r in rows if r['variant'] == 'full_raw' and r['quantity'] == 'pore_pressure'],
                            [r for r in rows if r['variant'] == 'observations' and r['quantity'] == 'pore_pressure'],
                            'full_raw', 'observations', after_h=None, through_h=26.0)
        expected_entry = next(e for e in expected['by_location'] if e['location_id'] == 'P2')
        self.assertEqual(got, dict(n=expected_entry['n'], bias=expected_entry['bias'], rmse=expected_entry['rmse'],
                                    max_absolute=expected_entry['max_absolute']))

    def test_persisted_in_every_sensor_period_and_distinct_from_the_clipped_metrics(self):
        rows = _structural_history()
        for sensor in SENSORS:
            for period in PERIOD_ORDER:
                s = sensor_period_statistics(rows)[sensor]['periods'][period]
                raw = s['raw_signed_diagnostic']
                self.assertIn('bias', raw)
                self.assertIn('rmse', raw)
                self.assertIn('max_absolute', raw)
                # The raw (unclipped) comparison must differ from the
                # clipped source metric whenever clipping actually bit --
                # this fixture's full/split/fine_raw all go negative early
                # on, so the fit/cal windows (which include t=0) see this.
                if period in ('fit', 'cal'):
                    self.assertNotAlmostEqual(raw['bias'], s['bias'])

    def test_limits_present_in_the_protocol_report(self):
        rows = _structural_history()
        report = source_hydrology_protocol(rows)
        self.assertEqual(report['limits'], list(METHODOLOGICAL_LIMITS))
        self.assertTrue(any('leakage' in limit or 'held-out' in limit for limit in report['limits']))
        self.assertTrue(any('conformal' in limit for limit in report['limits']))
        self.assertTrue(any('not independent physical validation' in limit for limit in report['limits']))


class SensorPeriodStatisticsTests(unittest.TestCase):
    def test_fixed_period_sample_counts_and_boundary(self):
        rows = _structural_history()
        by_sensor = sensor_period_statistics(rows)
        p2 = by_sensor['P2']['periods']
        self.assertEqual(p2['fit']['n'], 105)
        self.assertEqual(p2['cal']['n'], 81)
        self.assertEqual(p2['held_out']['n'], 24)  # (20,26]: t=20.25..26.0 -- t=20.0 itself excluded

    def test_bootstrap_defined_for_every_period_on_a_full_quarter_hour_grid(self):
        rows = _structural_history()
        p2 = sensor_period_statistics(rows)['P2']['periods']
        for period in PERIOD_ORDER:
            self.assertIsNone(p2[period]['rmse_ci95_undefined_reason'])
            self.assertIsNotNone(p2[period]['rmse_ci95_lo'])

    def test_nrmse_denominator_is_the_whole_record_peak_for_every_period(self):
        rows = _structural_history()
        p2 = sensor_period_statistics(rows)['P2']
        whole_peak = p2['whole_record_observed_peak_kPa']
        self.assertAlmostEqual(whole_peak, max(_OBS))
        for period in PERIOD_ORDER:
            s = p2['periods'][period]
            self.assertAlmostEqual(s['nrmse_pct'], 100 * s['rmse'] / whole_peak)

    def test_onset_peak_u26_is_wired_in_with_the_right_shape(self):
        # Structural-wiring check only -- _onset_time's own exact numeric
        # behavior is covered directly above; the real archive's actual
        # values are covered in RealArchivedHistoryReproductionTests below.
        rows = _structural_history()
        diag = sensor_period_statistics(rows)['P2']['onset_peak_u26']
        self.assertEqual(set(diag), {'onset_meas_h', 'onset_model_h', 'onset_meas_undefined_reason',
                                      'onset_model_undefined_reason', 'peak_meas_kPa', 'peak_model_kPa',
                                      'u26_meas_kPa', 'u26_model_kPa'})
        self.assertIsInstance(diag['peak_meas_kPa'], float)
        self.assertIsInstance(diag['u26_meas_kPa'], float)
        # (diag['u26_meas_kPa'] must be the LAST, t=26h, sample -- not a max/first.)
        self.assertAlmostEqual(diag['u26_meas_kPa'], _OBS[-1])
        self.assertAlmostEqual(diag['peak_meas_kPa'], max(_OBS))

    def test_all_four_sensors_present_and_identical_given_the_identical_fixture(self):
        rows = _structural_history()
        by_sensor = sensor_period_statistics(rows)
        self.assertEqual(set(by_sensor), set(SENSORS))
        for sensor in SENSORS[1:]:
            self.assertEqual(by_sensor[sensor]['periods']['fit']['rmse'], by_sensor['P2']['periods']['fit']['rmse'])

    def test_rejects_when_a_tracked_sensor_is_missing_entirely(self):
        rows = [r for r in _structural_history() if r['location_id'] != 'P5']
        with self.assertRaises(ValueError):
            sensor_period_statistics(rows)

    def test_rejects_an_observation_missing_one_sample(self):
        # Drop a single 'observations' row for one sensor: _assert_
        # registered_grid (called for every sensor/variant, before the
        # pooled compare() cross-check even runs) is what catches this --
        # every per-sensor grid check passing is what makes compare()'s own
        # pooled-key check (and _matched_arrays's pairwise one) unreachable
        # for a plain missing-sample scenario; both remain directly unit-
        # tested on their own (test_matched_arrays_rejects_a_per_sensor_key
        # _mismatch_directly below; reference_history.compare's pooled
        # check is covered in tests/test_a1_calibration_objective.py).
        rows = [r for r in _structural_history() if not (r['variant'] == 'observations' and r['location_id'] == 'P2' and r['time_h'] == 4.0)]
        with self.assertRaisesRegex(ValueError, 'not exactly the source'):
            sensor_period_statistics(rows)

    def test_matched_arrays_rejects_a_per_sensor_key_mismatch_directly(self):
        # Within sensor_period_statistics's own pipeline, the pooled (all-
        # sensor) compare() cross-check always runs before _matched_arrays
        # for the same variant/window, and a pooled-key match over
        # (quantity, location, time) triples -- location included --
        # mathematically implies every per-sensor subset already matches
        # too; so this guard's own raise branch is only reachable by
        # calling it directly (as a defensive per-function contract, e.g.
        # for any future caller that skips the pooled precomputation).
        rows = _structural_history() + [row(1.1, 'pore_pressure', 'P2', 'observations', 9.0)]  # t=1.1 is off-grid
        with self.assertRaisesRegex(ValueError, 'time keys differ'):
            _matched_arrays(rows, 'full', 'P2', None, 26.0)

    def test_rejects_malformed_row_elsewhere_in_history_even_though_it_would_be_filtered_out(self):
        rows = _structural_history()
        rows.append(row(0.0, 'factor_of_safety', 'slope', 'full', float('nan')))
        with self.assertRaisesRegex(ValueError, 'must be finite'):
            sensor_period_statistics(rows)

    def test_fine_nrmse_is_separate_from_fit_nrmse_when_fine_and_full_differ(self):
        rows = _structural_history()
        entry = sensor_period_statistics(rows)['P2']
        self.assertNotAlmostEqual(entry['fine_nrmse_pct'], entry['periods']['fit']['nrmse_pct'])

    def test_source_hydrology_protocol_wraps_schema_and_period_windows(self):
        rows = _structural_history()
        report = source_hydrology_protocol(rows)
        self.assertEqual(report['sensors'], list(SENSORS))
        self.assertEqual(report['periods']['held_out'], dict(after_h_exclusive=20.0, through_h_inclusive=26.0))
        self.assertIn('P2', report['by_sensor'])


def _pass_fail_rows(full_matches_exactly, split_diverges_after_20):
    """A controlled fixture for source_pass_fit/source_pass_held_out: when
    full_matches_exactly, 'full'/'fine' equal 'observations' exactly over
    the whole record (NRMSE=0%, well under the 15% pass criterion);
    otherwise they diverge sharply only in the fit window. Symmetric for
    the held-out criterion via split_diverges_after_20."""
    rows = []
    for sensor in SENSORS:
        for t, v in zip(_TIMES, _OBS):
            rows.append(row(t, 'pore_pressure', sensor, 'observations', v))
        full_vals = list(_OBS) if full_matches_exactly else [v + 50.0 for v in _OBS]
        for variant in ('full', 'fine'):
            for t, v in zip(_TIMES, full_vals):
                rows.append(row(t, 'pore_pressure', sensor, variant, v))
            for t, v in zip(_TIMES, full_vals):
                rows.append(row(t, 'pore_pressure', sensor, variant + '_raw', v))
        split_vals = [v + (50.0 if (split_diverges_after_20 and t > 20.0) else 0.0) for t, v in zip(_TIMES, _OBS)]
        for t, v in zip(_TIMES, split_vals):
            rows.append(row(t, 'pore_pressure', sensor, 'split', v))
            rows.append(row(t, 'pore_pressure', sensor, 'split_raw', v))
    return rows


class SourcePassFlagTests(unittest.TestCase):
    def test_passes_fit_fails_held_out(self):
        rows = _pass_fail_rows(full_matches_exactly=True, split_diverges_after_20=True)
        entry = sensor_period_statistics(rows)['P2']
        self.assertTrue(entry['source_pass_fit'])
        self.assertFalse(entry['source_pass_held_out'])

    def test_fails_fit_passes_held_out(self):
        rows = _pass_fail_rows(full_matches_exactly=False, split_diverges_after_20=False)
        entry = sensor_period_statistics(rows)['P2']
        self.assertFalse(entry['source_pass_fit'])
        self.assertTrue(entry['source_pass_held_out'])

    def test_flags_are_plain_booleans_not_fabricated_truthy_values(self):
        rows = _pass_fail_rows(full_matches_exactly=True, split_diverges_after_20=True)
        entry = sensor_period_statistics(rows)['P2']
        self.assertIsInstance(entry['source_pass_fit'], bool)
        self.assertIsInstance(entry['source_pass_held_out'], bool)


def _write_fake_run(output, *, case_id=A1_CASE, spoil_hash=False, state='completed', backend='external_a1_fem'):
    output = Path(output)
    output.mkdir()
    write_history(output / 'history.csv', _structural_history())
    manifest = dict(schema='ohq-slope.reference-history.v1', case_id=case_id, backend=backend,
                     state=state, history_sha256=sha256(output / 'history.csv'))
    if spoil_hash:
        manifest['history_sha256'] = '0' * 64
    write_json(output / 'manifest.json', manifest)
    return output


class RunTaskAndCliTests(unittest.TestCase):
    def test_run_task_contract(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            report = run_task(dict(run=str(run)))
            self.assertEqual(report['mode'], 'archived_history_source_protocol_not_candidate_simulation')
            self.assertEqual(report['case_id'], A1_CASE)
            self.assertEqual(report['run_backend'], 'external_a1_fem')
            self.assertEqual(report['history_sha256'], sha256(run / 'history.csv'))
            self.assertIn('P2', report['protocol']['by_sensor'])

    def test_rejects_case_id_mismatch(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            with self.assertRaisesRegex(ValueError, 'Case id mismatch'):
                run_task(dict(run=str(run), case_id='some_other_case'))

    def test_rejects_incomplete_run(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run', state='running')
            with self.assertRaisesRegex(ValueError, 'completed normalized-history run'):
                run_task(dict(run=str(run)))

    def test_rejects_hash_mismatch(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run', spoil_hash=True)
            with self.assertRaisesRegex(ValueError, 'hash differs from manifest'):
                run_task(dict(run=str(run)))

    def test_bootstrap_seed_is_reproducible_end_to_end(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            a = run_task(dict(run=str(run)))['protocol']['by_sensor']['P2']['periods']['fit']
            b = run_task(dict(run=str(run)))['protocol']['by_sensor']['P2']['periods']['fit']
            self.assertEqual(a['rmse_ci95_lo'], b['rmse_ci95_lo'])
            self.assertEqual(a['rmse_ci95_hi'], b['rmse_ci95_hi'])

    def test_cli_writes_report_csv_and_markdown(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            config_path = Path(tmp) / 'config.json'
            write_json(config_path, dict(run=str(run)))
            output = Path(tmp) / 'out'
            main(['--config', str(config_path), '--output', str(output)])
            report = json.loads((output / 'report.json').read_text())
            self.assertEqual(report['schema'], 'ohq-slope.a1-hydrology-protocol.v1')
            self.assertTrue((output / 'sensor_period_statistics.csv').is_file())
            self.assertTrue((output / 'report.md').is_file())
            self.assertTrue((output / 'pressure_period_view.png').is_file())
            self.assertTrue((output / 'residual_normality_view.png').is_file())
            self.assertTrue((output / 'metrics_view.png').is_file())
            self.assertTrue((output / 'parity_view.png').is_file())
            effective = json.loads((output / 'effective_config.json').read_text())
            self.assertEqual(effective['run'], str(run))
            self.assertEqual(effective['case_id'], A1_CASE)
            self.assertEqual(effective['bootstrap_seed'], 1)
            self.assertIn('Methodological limits', (output / 'report.md').read_text())
            csv_header = (output / 'sensor_period_statistics.csv').read_text().splitlines()[0]
            self.assertIn('slope', csv_header)
            self.assertIn('intercept', csv_header)
            self.assertIn('| slope | intercept |', (output / 'report.md').read_text())

    def test_cli_rejects_output_already_existing(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            config_path = Path(tmp) / 'config.json'
            write_json(config_path, dict(run=str(run)))
            output = Path(tmp) / 'out'
            main(['--config', str(config_path), '--output', str(output)])
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(output)])

    def test_cli_rejects_output_equal_to_or_nested_under_the_config_file(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            config_path = Path(tmp) / 'config.json'
            write_json(config_path, dict(run=str(run)))
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(config_path)])
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(config_path / 'nested')])

    def test_source_files_unchanged_after_a_run(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            before_history = (run / 'history.csv').read_bytes()
            before_manifest = (run / 'manifest.json').read_bytes()
            run_task(dict(run=str(run)))
            self.assertEqual((run / 'history.csv').read_bytes(), before_history)
            self.assertEqual((run / 'manifest.json').read_bytes(), before_manifest)


@unittest.skipUnless(REAL_RUN.is_dir() and ORACLE_PATH.is_file(), 'real Dropbox archive/oracle not available')
class RealArchivedHistoryReproductionTests(unittest.TestCase):
    """Reproduces Progress/303's own source_hydrology_stat_oracles.json
    (an attributed AST extraction of validate.py's real stat(), computed on
    this exact real completed archive) bit-for-bit. Oracle keys use
    validate.py's own 'blind' label for the held-out period; this module
    calls it 'held_out' (see PERIOD_ORDER) -- mapped explicitly below, not
    a semantic difference."""

    PERIOD_TO_ORACLE_KEY = dict(fit='fit', cal='cal', held_out='blind')
    FIELD_TO_ORACLE_KEY = dict(n='n', bias='bias', mae='mae', rmse='rmse', max_abs='max_abs', nrmse_pct='nrmse',
                                r2='r2', nse='nse', kge='kge', rmse_ci95_lo='ci_lo', rmse_ci95_hi='ci_hi')

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')
        cls.oracle = json.loads(ORACLE_PATH.read_text())
        cls.by_sensor = sensor_period_statistics(cls.rows)

    def test_matches_every_scalar_oracle_and_seeded_ci_endpoint(self):
        for sensor in SENSORS:
            for period, oracle_key in self.PERIOD_TO_ORACLE_KEY.items():
                got, expected = self.by_sensor[sensor]['periods'][period], self.oracle[sensor][oracle_key]
                for field, okey in self.FIELD_TO_ORACLE_KEY.items():
                    gv, ev = got[field], expected[okey]
                    if ev is None or gv is None:
                        self.assertEqual(gv, ev, f'{sensor}/{period}/{field}')
                    else:
                        self.assertAlmostEqual(gv, ev, places=9, msg=f'{sensor}/{period}/{field}')

    def test_matches_fine_nrmse_and_source_pass_flags(self):
        for sensor in SENSORS:
            entry, expected = self.by_sensor[sensor], self.oracle[sensor]
            self.assertAlmostEqual(entry['fine_nrmse_pct'], expected['fine_nrmse'], places=9)
            self.assertEqual(entry['source_pass_fit'], expected['source_pass_fit'])
            self.assertEqual(entry['source_pass_held_out'], expected['source_pass_blind'])

    def test_p2_is_entirely_negative_raw_pressure_so_clipped_variant_is_constant_zero(self):
        # Ground truth for why P2's r2/kge are null in the oracle: every raw
        # sample is negative, so the clipped ('full'/'split'/'fine') series
        # is identically 0 -> zero variance -> r (hence r2, kge) undefined.
        # The SAME zero-variance model series makes slope/intercept
        # undefined too (314): not in the oracle (scipy-blocked there), but
        # governed by the identical guard, so this is the real evidence for
        # it rather than only the synthetic StatFormulaTests fixture.
        for period in PERIOD_ORDER:
            s = self.by_sensor['P2']['periods'][period]
            self.assertIsNone(s['r2'])
            self.assertIsNone(s['kge'])
            self.assertIsNone(s['slope'])
            self.assertIsNone(s['intercept'])
            self.assertIn('zero variance', s['slope_intercept_undefined_reason'])

    def test_slope_and_intercept_are_defined_and_finite_for_the_other_three_sensors(self):
        # P3/P4/P5 all have a non-degenerate modeled series in every period
        # on the real archive, so slope/intercept must be defined numbers
        # (never None, never NaN/inf) -- real evidence, not fabricated.
        for sensor in ('P3', 'P4', 'P5'):
            for period in PERIOD_ORDER:
                s = self.by_sensor[sensor]['periods'][period]
                self.assertIsNone(s['slope_intercept_undefined_reason'])
                self.assertIsInstance(s['slope'], float)
                self.assertIsInstance(s['intercept'], float)
                self.assertTrue(math.isfinite(s['slope']))
                self.assertTrue(math.isfinite(s['intercept']))

    def test_p2_model_never_reaches_onset_but_its_observations_genuinely_do(self):
        # P2's MODEL series is constant zero (see the test above this
        # class) so its own onset is correctly undefined -- but P2's real
        # SENSOR reading is not constant and does cross 0.5 kPa late in
        # the record (the model simply fails to reproduce P2 at all,
        # already known from source_pass_fit/held_out both being False
        # for P2 -- this is real evidence of that same known gap, not a
        # new finding).
        diag = self.by_sensor['P2']['onset_peak_u26']
        self.assertIsNone(diag['onset_model_h'])
        self.assertIn('model series never exceeds', diag['onset_model_undefined_reason'])
        self.assertEqual(diag['peak_model_kPa'], 0.0)
        self.assertIsNotNone(diag['onset_meas_h'])
        self.assertGreater(diag['peak_meas_kPa'], 0.0)

    def test_onset_peak_u26_defined_for_the_other_three_sensors_and_matches_whole_record_peak(self):
        for sensor in ('P3', 'P4', 'P5'):
            diag = self.by_sensor[sensor]['onset_peak_u26']
            self.assertIsNone(diag['onset_meas_undefined_reason'])
            self.assertIsNone(diag['onset_model_undefined_reason'])
            self.assertTrue(0.0 <= diag['onset_meas_h'] <= 26.0)
            self.assertTrue(0.0 <= diag['onset_model_h'] <= 26.0)
            # peak_meas_kPa must be the SAME number whole_record_observed_
            # peak_kPa already reports (one underlying whole_o array).
            self.assertEqual(diag['peak_meas_kPa'], self.by_sensor[sensor]['whole_record_observed_peak_kPa'])

    def test_run_task_on_the_real_archive(self):
        report = run_task(dict(run=str(REAL_RUN)))
        self.assertEqual(report['case_id'], A1_CASE)
        self.assertAlmostEqual(report['protocol']['by_sensor']['P3']['periods']['fit']['rmse'],
                                self.oracle['P3']['fit']['rmse'], places=9)

    def test_cli_against_the_real_archive_writes_report(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / 'config.json'
            write_json(config_path, dict(run=str(REAL_RUN)))
            output = Path(tmp) / 'out'
            main(['--config', str(config_path), '--output', str(output)])
            report = json.loads((output / 'report.json').read_text())
            self.assertAlmostEqual(report['protocol']['by_sensor']['P5']['periods']['held_out']['rmse'],
                                    self.oracle['P5']['blind']['rmse'], places=9)

    def test_source_file_unchanged_after_real_run(self):
        before = (REAL_RUN / 'manifest.json').read_bytes()
        run_task(dict(run=str(REAL_RUN)))
        self.assertEqual((REAL_RUN / 'manifest.json').read_bytes(), before)

    def test_raw_signed_diagnostic_on_the_real_archive_differs_sharply_for_p2(self):
        # P2's raw pressure is negative at every real sample (see the test
        # above), so its raw signed bias/rmse must differ hugely from its
        # (identically-zero-clipped) positive-part metrics -- the two stay
        # genuinely separate, not just structurally present.
        fit = self.by_sensor['P2']['periods']['fit']
        self.assertNotAlmostEqual(fit['raw_signed_diagnostic']['bias'], fit['bias'])
        self.assertGreater(fit['raw_signed_diagnostic']['rmse'], fit['rmse'])


@unittest.skipUnless(VALIDATE_STATS_ORACLE_PATH.is_file(), 'Original validate.py stats.json oracle is not available.')
class PooledFitResidualNormalityTests(unittest.TestCase):
    """Reproduces validate.py's own `rf = pool('full', T<=26); dict(mean=
    rf.mean(), sd=rf.std(), shapiro_p=stats.shapiro(rf).pvalue)` against the
    author's OWN saved reference_results/stats.json['resid_fit'] -- the most
    direct oracle available (the actual author run, not a re-derived
    extraction)."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')
        cls.oracle = json.loads(VALIDATE_STATS_ORACLE_PATH.read_text())['resid_fit']
        cls.result = pooled_fit_residual_normality(cls.rows)

    def test_pooled_sample_count_is_four_sensors_times_the_105_point_fit_grid(self):
        self.assertEqual(self.result['n'], 4 * 105)

    def test_mean_and_sd_match_the_real_author_oracle_to_float64_precision(self):
        self.assertAlmostEqual(self.result['mean'], self.oracle['mean'], places=12)
        self.assertAlmostEqual(self.result['sd'], self.oracle['sd'], places=12)

    def test_shapiro_p_closely_agrees_with_the_real_author_oracle(self):
        # Shapiro-Wilk's own statistic is an iterative numerical routine, so
        # unlike mean/sd (exact arithmetic) its last few digits can differ
        # slightly across scipy/LAPACK builds -- agreement to 7 significant
        # figures is the expected, benign outcome, not a looser threshold
        # papering over a real discrepancy.
        rel_diff = abs(self.result['shapiro_p'] - self.oracle['shapiro_p']) / self.oracle['shapiro_p']
        self.assertLess(rel_diff, 1e-6)

    def test_residuals_are_clearly_non_normal_matching_the_source_own_result(self):
        # The source's own shapiro_p is astronomically small (~1.8e-22) --
        # confirms this reproduction lands in the same qualitative regime,
        # not just numerically close to an arbitrary number.
        self.assertLess(self.result['shapiro_p'], 1e-10)

    def test_is_surfaced_in_the_full_protocol_report_never_as_a_pass_fail_field(self):
        protocol = source_hydrology_protocol(self.rows)
        pn = protocol['pooled_fit_residual_normality']
        self.assertEqual(pn, self.result)
        self.assertNotIn('passed', pn)
        self.assertNotIn('pass', pn)


class ResidualNormalityViewTests(unittest.TestCase):
    """write_residual_normality_view (fig_residuals' pooled-histogram/Q-Q
    half) against the real archive -- the per-sensor fit/held-out half of
    validate.py's own fig_residuals is the separate write_sensor_
    residuals_view, covered by SensorResidualsViewTests below."""

    @classmethod
    def setUpClass(cls):
        if not REAL_RUN.is_dir():
            raise unittest.SkipTest('Real A1 archive is not available.')
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def test_shares_the_exact_pooled_array_pooled_fit_residual_normality_reports(self):
        pooled = _pooled_fit_residuals(self.rows)
        stat = pooled_fit_residual_normality(self.rows)
        self.assertEqual(pooled.size, stat['n'])
        self.assertAlmostEqual(float(pooled.mean()), stat['mean'], places=12)
        self.assertAlmostEqual(float(pooled.std()), stat['sd'], places=12)

    def test_writes_a_real_nontrivial_png(self):
        with TemporaryDirectory() as tmp:
            path = write_residual_normality_view(Path(tmp), self.rows)
            self.assertEqual(path, Path(tmp) / 'residual_normality_view.png')
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 5000)

    def test_does_not_mutate_the_history_rows_it_is_given(self):
        before = len(self.rows)
        with TemporaryDirectory() as tmp:
            write_residual_normality_view(Path(tmp), self.rows)
        self.assertEqual(len(self.rows), before)


class SensorResidualsViewTests(unittest.TestCase):
    """write_sensor_residuals_view (fig_residuals' per-sensor fit/held-out
    boxplot half) against the real archive. Unlike
    ResidualNormalityViewTests' figure, this one needs no scipy."""

    @classmethod
    def setUpClass(cls):
        if not REAL_RUN.is_dir():
            raise unittest.SkipTest('Real A1 archive is not available.')
        cls.rows = read_history(REAL_RUN / 'history.csv')
        cls.protocol = source_hydrology_protocol(cls.rows)

    def test_writes_a_real_nontrivial_png(self):
        with TemporaryDirectory() as tmp:
            path = write_sensor_residuals_view(Path(tmp), self.rows)
            self.assertEqual(path, Path(tmp) / 'sensor_residuals_view.png')
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 5000)

    def test_per_sensor_residuals_match_the_already_tested_bias_and_rmse(self):
        # Independently recomputes the exact (model - observed) residual
        # arrays the figure plots, using the same _matched_arrays/PERIODS
        # inputs the production code uses, then cross-checks their mean/
        # RMS against sensor_period_statistics' own already-tested bias/
        # rmse for every sensor x {fit, held_out} -- a real check on the
        # residual computation itself, not just that a file was written.
        for period_name in ('fit', 'held_out'):
            spec = PERIODS[period_name]
            for sensor in SENSORS:
                o, m = _matched_arrays(self.rows, spec['variant'], sensor, spec['after_h'], spec['through_h'])
                residual = m - o
                expected = self.protocol['by_sensor'][sensor]['periods'][period_name]
                self.assertAlmostEqual(float(residual.mean()), expected['bias'], places=10)
                self.assertAlmostEqual(float(np.sqrt(np.mean(residual**2))), expected['rmse'], places=10)

    def test_the_actual_function_plots_exactly_these_residual_arrays(self):
        # Unlike the previous test (which only confirms what the residuals
        # SHOULD be), this captures what write_sensor_residuals_view itself
        # actually hands to Axes.boxplot, so a real bug in its own
        # computation (wrong sensor order, wrong period, wrong sign) would
        # be caught here even if it still produced a valid-looking PNG.
        expected = []
        for period_name in ('fit', 'held_out'):
            spec = PERIODS[period_name]
            for sensor in SENSORS:
                o, m = _matched_arrays(self.rows, spec['variant'], sensor, spec['after_h'], spec['through_h'])
                expected.append(m - o)

        captured = {}
        import matplotlib.axes
        real_boxplot = matplotlib.axes.Axes.boxplot

        def _spy(self_ax, data, **kwargs):
            captured['data'] = data
            return real_boxplot(self_ax, data, **kwargs)

        with mock.patch.object(matplotlib.axes.Axes, 'boxplot', _spy):
            with TemporaryDirectory() as tmp:
                write_sensor_residuals_view(Path(tmp), self.rows)

        self.assertEqual(len(captured['data']), len(expected))
        for actual_arr, expected_arr in zip(captured['data'], expected):
            np.testing.assert_allclose(actual_arr, expected_arr)

    def test_never_requires_scipy(self):
        with mock.patch.dict(sys.modules, {'scipy': None, 'scipy.stats': None}):
            with TemporaryDirectory() as tmp:
                path = write_sensor_residuals_view(Path(tmp), self.rows)
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 5000)

    def test_does_not_mutate_the_history_rows_it_is_given(self):
        before = len(self.rows)
        with TemporaryDirectory() as tmp:
            write_sensor_residuals_view(Path(tmp), self.rows)
        self.assertEqual(len(self.rows), before)


class MetricsViewTests(unittest.TestCase):
    """write_metrics_view (fig_metrics): NRMSE/NSE by sensor, read from the
    already-computed/already-tested by_sensor statistics, never recomputed
    here."""

    @classmethod
    def setUpClass(cls):
        if not REAL_RUN.is_dir():
            raise unittest.SkipTest('Real A1 archive is not available.')
        cls.rows = read_history(REAL_RUN / 'history.csv')
        cls.protocol = source_hydrology_protocol(cls.rows)

    def test_writes_a_real_nontrivial_png(self):
        with TemporaryDirectory() as tmp:
            path = write_metrics_view(Path(tmp), self.rows)
            self.assertEqual(path, Path(tmp) / 'metrics_view.png')
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 5000)

    def test_the_real_archive_genuinely_exercises_the_nse_clipping_path(self):
        # Confirms the clipping/annotation branch is not merely present in
        # code but actually hit by real data, on at least one sensor/period.
        values = [self.protocol['by_sensor'][s]['periods'][p]['nse']
                  for s in SENSORS for p in ('fit', 'held_out')]
        self.assertTrue(any(v is not None and v < NSE_DISPLAY_FLOOR for v in values))

    def test_passing_a_precomputed_protocol_matches_computing_it_internally(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'a').mkdir()
            (Path(tmp) / 'b').mkdir()
            with_protocol = write_metrics_view(Path(tmp) / 'a', self.rows, protocol=self.protocol)
            without = write_metrics_view(Path(tmp) / 'b', self.rows)
            self.assertEqual(with_protocol.read_bytes(), without.read_bytes())

    def test_thresholds_are_the_already_established_constants_not_new_ones(self):
        self.assertEqual(NRMSE_PASS_PCT, 15.0)
        self.assertEqual(NSE_DISPLAY_FLOOR, -4.0)


class ParityViewTests(unittest.TestCase):
    """write_parity_view (fig_parity): model-vs-measured scatter, the
    already-computed fit regression line (never refit here), and the
    real archive's own P2 zero-variance case (no fabricated regression)."""

    @classmethod
    def setUpClass(cls):
        if not REAL_RUN.is_dir():
            raise unittest.SkipTest('Real A1 archive is not available.')
        cls.rows = read_history(REAL_RUN / 'history.csv')
        cls.protocol = source_hydrology_protocol(cls.rows)

    def test_writes_a_real_nontrivial_png(self):
        with TemporaryDirectory() as tmp:
            path = write_parity_view(Path(tmp), self.rows)
            self.assertEqual(path, Path(tmp) / 'parity_view.png')
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 5000)

    def test_the_real_archive_genuinely_exercises_the_undefined_regression_path(self):
        # P2's fit model series is all-zero on the real archive (the
        # original report's own text: "no positive pressure is computed")
        # -- confirms the None-slope branch is actually hit, not merely
        # present in code.
        self.assertIsNone(self.protocol['by_sensor']['P2']['periods']['fit']['slope'])
        self.assertIsNotNone(self.protocol['by_sensor']['P3']['periods']['fit']['slope'])

    def test_passing_a_precomputed_protocol_matches_computing_it_internally(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'a').mkdir()
            (Path(tmp) / 'b').mkdir()
            with_protocol = write_parity_view(Path(tmp) / 'a', self.rows, protocol=self.protocol)
            without = write_parity_view(Path(tmp) / 'b', self.rows)
            self.assertEqual(with_protocol.read_bytes(), without.read_bytes())

    def test_does_not_mutate_the_history_rows_it_is_given(self):
        before = len(self.rows)
        with TemporaryDirectory() as tmp:
            write_parity_view(Path(tmp), self.rows)
        self.assertEqual(len(self.rows), before)


class PressureChartWorkbookTests(unittest.TestCase):
    """write_pressure_chart_workbook: validate.py's own native-chart xlsx
    (Pressure_timeseries data sheet + one ScatterChart per sensor on a
    Charts sheet), reproduced with real openpyxl chart objects bound to
    this sheet's own cells -- never a PNG, never new computation."""

    @classmethod
    def setUpClass(cls):
        if not REAL_RUN.is_dir():
            raise unittest.SkipTest('Real A1 archive is not available.')
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def test_writes_a_real_nontrivial_workbook(self):
        with TemporaryDirectory() as tmp:
            path = write_pressure_chart_workbook(Path(tmp), self.rows)
            self.assertEqual(path, Path(tmp) / 'pressure_timeseries_workbook.xlsx')
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 5000)

    def test_data_sheet_matches_series_independently_read_from_history(self):
        import openpyxl
        with TemporaryDirectory() as tmp:
            path = write_pressure_chart_workbook(Path(tmp), self.rows)
            wb = openpyxl.load_workbook(path)
        ws = wb['Pressure_timeseries']
        header = [c.value for c in ws[1]]
        self.assertEqual(header[0], 'time_h')
        rows_by_col = {col: [ws.cell(row=r, column=col).value for r in range(2, ws.max_row + 1)]
                       for col in range(1, ws.max_column + 1)}
        times = rows_by_col[1]
        for i, sensor in enumerate(SENSORS):
            obs = dict(_series(self.rows, OBSERVATION_VARIANT, sensor))
            fit = dict(_series(self.rows, FIT_VARIANT, sensor))
            cal = dict(_series(self.rows, CAL_HELD_OUT_VARIANT, sensor))
            base = 2 + i*3
            self.assertEqual(header[base - 1: base + 2],
                              [f'{sensor}_measured', f'{sensor}_model_fit_0_26h', f'{sensor}_model_cal_0_20h'])
            # xlsx's own float<->decimal-string round trip can lose the very
            # last ULP (Excel's numeric XML serialization, not this
            # module's own layout logic -- confirmed by write_json/read_json
            # round trips elsewhere in this suite staying exact); compare
            # with a tight tolerance, not bit-for-bit.
            for col, source in ((base, obs), (base + 1, fit), (base + 2, cal)):
                actual = rows_by_col[col]
                expected = [source[t] for t in times]
                for a, e in zip(actual, expected):
                    self.assertAlmostEqual(a, e, places=9, msg=f'{sensor} col {col}')

    def test_each_sensor_gets_its_own_chart_bound_to_its_own_columns(self):
        import openpyxl
        with TemporaryDirectory() as tmp:
            path = write_pressure_chart_workbook(Path(tmp), self.rows)
            wb = openpyxl.load_workbook(path)
        charts = wb['Charts']._charts
        self.assertEqual(len(charts), len(SENSORS))
        n = len(dict(_series(self.rows, OBSERVATION_VARIANT, SENSORS[0])))
        for i, (sensor, chart) in enumerate(zip(SENSORS, charts)):
            self.assertEqual(chart.title.tx.rich.p[0].r[0].t, f'{sensor}: pore-water pressure')
            self.assertEqual(chart.x_axis.title.tx.rich.p[0].r[0].t, 'Time (h)')
            self.assertEqual(chart.y_axis.title.tx.rich.p[0].r[0].t, 'u (kPa)')
            base = 2 + i*3
            expected_labels = ('Measured', 'Model fit 0-26h', 'Model cal 0-20h')
            self.assertEqual(len(chart.series), 3)
            for j, series in enumerate(chart.series):
                self.assertEqual(series.tx.v, expected_labels[j])
                self.assertEqual(series.xVal.numRef.f, f"'Pressure_timeseries'!$A$2:$A${n + 1}")
                col = openpyxl.utils.get_column_letter(base + j)
                self.assertEqual(series.yVal.numRef.f, f"'Pressure_timeseries'!${col}$2:${col}${n + 1}")
                self.assertIsNone(series.marker.symbol)  # NestedNoneSet('none') -> explicit <symbol val="none"/>

    def test_a_broken_column_offset_is_caught_by_the_binding_test(self):
        # Non-tautological check: a deliberately wrong offset (as if P3's
        # chart were bound to P2's columns) must fail the assertion above,
        # confirming it actually checks the reference string and is not
        # vacuously true.
        import openpyxl
        with TemporaryDirectory() as tmp:
            path = write_pressure_chart_workbook(Path(tmp), self.rows)
            wb = openpyxl.load_workbook(path)
        charts = wb['Charts']._charts
        wrong_col = openpyxl.utils.get_column_letter(2)  # P2's own 'Measured' column
        with self.assertRaises(AssertionError):
            self.assertEqual(charts[1].series[0].yVal.numRef.f, f"'Pressure_timeseries'!${wrong_col}$2:${wrong_col}$106")

    def test_sensors_with_mismatched_time_grids_raise_instead_of_misaligning(self):
        rows = [r for r in self.rows]
        # Drop P3's very first 'full' sample only, so its series is one
        # point shorter than observations/cal and than every other
        # sensor -- must raise, never silently shift rows out of
        # alignment.
        dropped = False
        filtered = []
        for r in rows:
            if not dropped and r['variant'] == FIT_VARIANT and r['location_id'] == 'P3' and r['time_h'] == 0.0:
                dropped = True
                continue
            filtered.append(r)
        self.assertTrue(dropped)
        with TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            write_pressure_chart_workbook(Path(tmp), filtered)

    def test_does_not_mutate_the_history_rows_it_is_given(self):
        before = len(self.rows)
        with TemporaryDirectory() as tmp:
            write_pressure_chart_workbook(Path(tmp), self.rows)
        self.assertEqual(len(self.rows), before)


class PressureChartWorkbookOptInFlagTests(unittest.TestCase):
    """build_and_save_report's xlsx flag (Codex's 384 review): the
    workbook export is opt-in, exactly case_report.py's own --xlsx
    pattern, never unconditional -- repeating the mandatory-optional-
    dependency regression this project already fixed once for scipy
    (test_build_and_save_report_succeeds_without_scipy_skipping_only_
    that_figure, above) would be the same mistake with openpyxl."""

    @classmethod
    def setUpClass(cls):
        if not REAL_RUN.is_dir():
            raise unittest.SkipTest('Real A1 archive is not available.')

    def test_xlsx_is_opt_in_and_does_not_change_default_outputs(self):
        from validation.a1_hydrology_protocol import build_and_save_report
        with TemporaryDirectory() as tmp:
            _, without = build_and_save_report(dict(run=str(REAL_RUN)), Path(tmp)/'without')
            self.assertFalse((without/'pressure_timeseries_workbook.xlsx').exists())
            _, with_xlsx = build_and_save_report(dict(run=str(REAL_RUN), xlsx=True), Path(tmp)/'with')
            self.assertTrue((with_xlsx/'pressure_timeseries_workbook.xlsx').is_file())
            for name in ('report.json', 'pressure_period_view.png', 'metrics_view.png', 'parity_view.png'):
                self.assertTrue((with_xlsx/name).exists())

    def test_missing_openpyxl_blocks_only_requested_xlsx_before_output_created(self):
        from validation.a1_hydrology_protocol import build_and_save_report
        with TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {'openpyxl': None}):
                default_out = Path(tmp)/'out_default'
                _, output = build_and_save_report(dict(run=str(REAL_RUN)), default_out)  # xlsx not requested: unaffected
                self.assertTrue((output/'report.json').is_file())
                self.assertFalse((output/'pressure_timeseries_workbook.xlsx').exists())

                xlsx_out = Path(tmp)/'out_xlsx'
                with self.assertRaisesRegex(ValueError, 'openpyxl'):
                    build_and_save_report(dict(run=str(REAL_RUN), xlsx=True), xlsx_out)
                self.assertFalse(xlsx_out.exists())  # nothing created on the readiness failure


class _BlockSciPyWithValueError:
    """Simulates scipy's own real numpy-ABI-incompatibility failure mode
    (`ValueError: numpy.dtype size changed...`) -- the exact mechanism
    this worker originally diagnosed on this very host before upgrading
    scipy, and which Codex's 366 review confirmed the first draft of
    `_scipy_stats` (ImportError-only) let escape uncaught. A meta_path
    hook, not an installed-package change -- the real scipy package is
    never touched."""

    def find_module(self, name, path=None):
        if name == 'scipy' or name.startswith('scipy.'):
            return self
        return None

    def load_module(self, name):
        raise ValueError('numpy.dtype size changed, may indicate binary incompatibility. '
                          'Expected 96 from C header, got 88 from PyObject')

    def __enter__(self):
        # sys.modules is consulted BEFORE sys.meta_path: if scipy (or
        # scipy.stats) is already cached from an earlier, successful
        # import elsewhere in this same test process, the finder below
        # is never even consulted and the real cached module comes back
        # (confirmed: without this purge/restore, the test this guards
        # passed even with the bug this class exists to reproduce still
        # present). Purge, then restore on exit, so this can't affect
        # any other test.
        self._saved = {name: mod for name, mod in sys.modules.items()
                        if name == 'scipy' or name.startswith('scipy.')}
        for name in self._saved:
            del sys.modules[name]
        sys.meta_path.insert(0, self)
        return self

    def __exit__(self, *exc_info):
        sys.meta_path.remove(self)
        for name in list(sys.modules):
            if name == 'scipy' or name.startswith('scipy.'):
                del sys.modules[name]
        sys.modules.update(self._saved)


class ScipyPortabilityTests(unittest.TestCase):
    """Codex's 362 review: a module-level `from scipy import stats` here
    made `import backend.server` fail outright on a host without a
    working scipy, via backend.archived_catalog ->
    validation.a1_archived_workflow -> validation.a1_hydrology_protocol.
    Reproduced directly before this fix (a controlled process with
    scipy's import blocked raised ImportError straight out of
    `import backend.server`); these tests mock scipy absent the same way
    test_case_report.py already mocks openpyxl absent
    (sys.modules['name']=None forces ImportError, no real package
    touched) and confirm the whole chain now degrades gracefully instead.
    Codex's follow-up 366 review then found the first draft only caught
    ImportError, while the real ABI failure mode is ValueError -- the
    _BlockSciPyWithValueError-based tests below cover that second,
    independently-confirmed gap."""

    @classmethod
    def setUpClass(cls):
        if not REAL_RUN.is_dir():
            raise unittest.SkipTest('Real A1 archive is not available.')
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def test_backend_server_imports_without_scipy(self):
        # Purges the PARENT packages too (backend, validation), not just
        # the leaf modules: otherwise `from validation import
        # a1_hydrology_protocol` can resolve via the parent package's own
        # already-cached attribute without ever re-executing the leaf
        # module's code, silently skipping the very import this test
        # means to exercise (confirmed: without this, the test passed
        # even with the bug deliberately reintroduced).
        chain = ['backend', 'backend.server', 'backend.archived_catalog',
                  'validation', 'validation.a1_archived_workflow', 'validation.a1_hydrology_protocol']
        saved = {name: sys.modules.pop(name, None) for name in chain}
        try:
            with mock.patch.dict(sys.modules, {'scipy': None}):
                import backend.server  # must not raise
        finally:
            for name in chain:
                sys.modules.pop(name, None)
            for name, mod in saved.items():
                if mod is not None:
                    sys.modules[name] = mod

    def test_pooled_fit_residual_normality_reports_explicit_unavailable_without_scipy(self):
        with_scipy = pooled_fit_residual_normality(self.rows)
        with mock.patch.dict(sys.modules, {'scipy': None}):
            without_scipy = pooled_fit_residual_normality(self.rows)
        self.assertFalse(without_scipy['available'])
        self.assertIsNone(without_scipy['shapiro_p'])
        self.assertEqual(without_scipy['reason'], SCIPY_UNAVAILABLE_REASON)
        # n/mean/sd need no scipy, so they must be unaffected by its absence.
        self.assertEqual(without_scipy['n'], with_scipy['n'])
        self.assertEqual(without_scipy['mean'], with_scipy['mean'])
        self.assertEqual(without_scipy['sd'], with_scipy['sd'])

    def test_write_residual_normality_view_writes_nothing_without_scipy(self):
        with TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {'scipy': None}):
                result = write_residual_normality_view(Path(tmp), self.rows)
            self.assertIsNone(result)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_build_and_save_report_succeeds_without_scipy_skipping_only_that_figure(self):
        from validation.a1_hydrology_protocol import build_and_save_report
        with TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {'scipy': None}):
                report, output = build_and_save_report(dict(run=str(REAL_RUN)), Path(tmp)/'out')
            pn = report['protocol']['pooled_fit_residual_normality']
            self.assertFalse(pn['available'])
            self.assertTrue((output/'pressure_period_view.png').is_file())
            self.assertTrue((output/'metrics_view.png').is_file())
            self.assertTrue((output/'parity_view.png').is_file())
            self.assertFalse((output/'residual_normality_view.png').exists())

    def test_scipy_stats_returns_none_not_valueerror_on_abi_incompatibility(self):
        from validation.a1_hydrology_protocol import _scipy_stats
        with _BlockSciPyWithValueError():
            self.assertIsNone(_scipy_stats())

    def test_pooled_fit_residual_normality_also_degrades_on_abi_valueerror(self):
        with _BlockSciPyWithValueError():
            result = pooled_fit_residual_normality(self.rows)
        self.assertFalse(result['available'])
        self.assertIsNone(result['shapiro_p'])
        self.assertEqual(result['reason'], SCIPY_UNAVAILABLE_REASON)


if __name__ == '__main__':
    unittest.main()
