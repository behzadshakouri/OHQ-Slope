import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from validation.a1_hydrology_protocol import (PERIOD_ORDER, SENSORS,
    _block_bootstrap_rmse_ci, _matched_arrays, _stat, _verify_positive_part_relationship,
    main, run_task, sensor_period_statistics, source_hydrology_protocol)
from validation.external_cases import A1_CASE
from validation.reference_history import read_history, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
ORACLE_PATH = (DROPBOX_ROOT / 'Progress/303_Codex_A1_Adapter_Acceptance_and_Hydrology_Protocol_2026-12-29'
                / 'source_hydrology_stat_oracles.json')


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


# A 14-point grid (step 2h, 0..26) shared by the structural tests below:
# fit (through_h=26 incl.) sees all 14; cal (through_h=20 incl.) sees 11
# (t=0..20); held_out ((20,26] excl./incl.) sees only 3 (t=22,24,26) --
# deliberately BELOW BOOTSTRAP_BLOCK(8), so this single fixture exercises
# both the defined (fit/cal) and undefined (held_out) bootstrap paths via
# the real fixed period boundaries, with no special-casing.
_TIMES = [0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0, 26.0]
_OBS = [1.0, 2.0, 3.0, 2.0, 4.0, 3.0, 5.0, 4.0, 6.0, 5.0, 7.0, 6.0, 8.0, 7.0]
# full/_raw: matches observations closely but with one negative raw value
# at t=0 (so the positive-part clip is nontrivial) and small, varying error.
_FULL_RAW = [-0.5, 2.2, 2.8, 2.3, 3.7, 3.2, 4.8, 4.3, 5.7, 5.2, 6.8, 6.3, 7.8, 7.2]
_FINE_RAW = [-0.6, 2.1, 2.9, 2.2, 3.8, 3.1, 4.9, 4.2, 5.8, 5.1, 6.9, 6.2, 7.9, 7.1]
# split/_raw: matches well for t<=20, then diverges sharply in the held-out
# window (t=22,24,26) so held_out's own stats are non-degenerate.
_SPLIT_RAW = [-0.4, 1.9, 3.1, 1.8, 4.1, 2.9, 5.1, 3.9, 6.1, 4.9, 7.1, 20.0, -5.0, 30.0]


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
        with self.assertRaisesRegex(ValueError, 'is not the positive part'):
            _verify_positive_part_relationship(rows, 'full', 'full_raw', 'P2')

    def test_rejects_mismatched_time_keys(self):
        rows = [r for r in _structural_history() if not (r['variant'] == 'full_raw' and r['location_id'] == 'P2' and r['time_h'] == 26.0)]
        with self.assertRaisesRegex(ValueError, 'missing or mismatched time keys'):
            _verify_positive_part_relationship(rows, 'full', 'full_raw', 'P2')


class SensorPeriodStatisticsTests(unittest.TestCase):
    def test_fixed_period_sample_counts_and_boundary(self):
        rows = _structural_history()
        by_sensor = sensor_period_statistics(rows)
        p2 = by_sensor['P2']['periods']
        self.assertEqual(p2['fit']['n'], 14)
        self.assertEqual(p2['cal']['n'], 11)
        self.assertEqual(p2['held_out']['n'], 3)  # (20,26]: t=22,24,26 only -- t=20 itself excluded

    def test_bootstrap_defined_for_fit_and_cal_undefined_for_held_out(self):
        rows = _structural_history()
        p2 = sensor_period_statistics(rows)['P2']['periods']
        self.assertIsNone(p2['fit']['rmse_ci95_undefined_reason'])
        self.assertIsNone(p2['cal']['rmse_ci95_undefined_reason'])
        self.assertIsNotNone(p2['held_out']['rmse_ci95_undefined_reason'])
        self.assertIsNone(p2['held_out']['rmse_ci95_lo'])

    def test_nrmse_denominator_is_the_whole_record_peak_for_every_period(self):
        rows = _structural_history()
        p2 = sensor_period_statistics(rows)['P2']
        whole_peak = p2['whole_record_observed_peak_kPa']
        self.assertAlmostEqual(whole_peak, max(_OBS))
        for period in PERIOD_ORDER:
            s = p2['periods'][period]
            self.assertAlmostEqual(s['nrmse_pct'], 100 * s['rmse'] / whole_peak)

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

    def test_rejects_mismatched_observation_model_time_keys(self):
        # Drop an 'observations' row (not a model row), so the earlier
        # raw-vs-positive-part guard (which only compares 'full' against
        # 'full_raw') cannot be the one that raises. The pooled, all-sensor
        # compare() cross-check (computed once per period, before the
        # per-sensor loop) is actually what raises first here, with its own
        # message; _matched_arrays's "time keys differ" message is reached
        # instead whenever the mismatch is confined to one sensor that
        # compare()'s OWN pooled keys still happen to satisfy (see the next
        # test for that case).
        rows = [r for r in _structural_history() if not (r['variant'] == 'observations' and r['location_id'] == 'P2' and r['time_h'] == 4.0)]
        with self.assertRaisesRegex(ValueError, 'identical nonempty'):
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
        rows = _structural_history() + [row(1.0, 'pore_pressure', 'P2', 'observations', 9.0)]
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
        for period in PERIOD_ORDER:
            s = self.by_sensor['P2']['periods'][period]
            self.assertIsNone(s['r2'])
            self.assertIsNone(s['kge'])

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


if __name__ == '__main__':
    unittest.main()
