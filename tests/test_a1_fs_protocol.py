import csv
import json
import math
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from validation.a1_fs_protocol import (GAMMA_KN_M3, HS1_M, HS4_M, METHODOLOGICAL_LIMITS,
    PAPER_ANALYTICAL_AFTER_H, PAPER_ANALYTICAL_THROUGH_H, PERIOD_ORDER, _assert_registered_grid,
    _correlation, _load_analytical_csv, compute_fs0, fs_at_failure, fs_depth_fit, fs_from_pressure,
    fstat, fs_period_statistics, main, paper_analytical_statistics, run_task, source_fs_protocol)
from validation.external_cases import A1_CASE
from validation.reference_history import read_history, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
A1_VALIDATED_CODE = (DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/A1_validated_code/'
                     'A1_validated_code')
ORACLE_PATH = A1_VALIDATED_CODE / 'reference_results/stats.json'
ANALYTICAL_CSV_PATH = A1_VALIDATED_CODE / 'Fig15_A1_analytical.csv'


class FsFormulaTests(unittest.TestCase):
    def test_fs_from_pressure_hand_verified(self):
        # FS = fs0*(1 - u4/(gamma*hs4)/2), gamma=16.17, hs4=1.07 (module's own literal constants).
        denom = GAMMA_KN_M3*HS4_M
        got = fs_from_pressure(np.array([0.0, 10.0, 20.0]), fs0=1.5)
        np.testing.assert_allclose(got, [1.5, 1.5*(1-10/denom/2), 1.5*(1-20/denom/2)])

    def test_fstat_hand_verified_bias_mae_rmse_max_abs_max_rel(self):
        ref = np.array([1.0, 2.0, 4.0])
        val = np.array([1.1, 1.8, 4.4])
        out = fstat(val, ref)
        e = val - ref  # [0.1, -0.2, 0.4]
        self.assertAlmostEqual(out['bias'], np.mean(e))
        self.assertAlmostEqual(out['mae'], np.mean(np.abs(e)))
        self.assertAlmostEqual(out['rmse'], math.sqrt(np.mean(e**2)))
        self.assertAlmostEqual(out['max_abs'], 0.4)
        self.assertAlmostEqual(out['max_rel_pct'], 100*max(0.1/1.0, 0.2/2.0, 0.4/4.0))
        self.assertEqual(out['n'], 3)

    def test_fstat_passed_is_the_max_relative_error_threshold(self):
        ref = np.array([1.0, 1.0])
        just_under = fstat(np.array([1.0, 1.1499]), ref)
        just_over = fstat(np.array([1.0, 1.1501]), ref)
        self.assertTrue(just_under['passed'])
        self.assertFalse(just_over['passed'])

    def test_r2_undefined_when_either_series_has_zero_variance(self):
        r, reason = _correlation(np.array([1.0, 1.0, 1.0]), np.array([1.0, 2.0, 3.0]))
        self.assertTrue(math.isnan(r))
        self.assertIn('measured', reason)
        out = fstat(np.array([1.0, 2.0, 3.0]), np.array([1.0, 1.0, 1.0]))
        self.assertIsNone(out['r2'])
        self.assertIsNotNone(out['r2_undefined_reason'])

    def test_r2_defined_for_a_genuine_correlated_pair(self):
        out = fstat(np.array([1.1, 2.2, 2.9]), np.array([1.0, 2.0, 3.0]))
        self.assertIsNotNone(out['r2'])
        self.assertIsNone(out['r2_undefined_reason'])
        self.assertGreater(out['r2'], 0.9)

    def test_negative_reference_fs_is_explicitly_undefined_not_a_fabricated_pass(self):
        # Codex's 306 review: fstat(ones(3), -ones(3)) previously returned
        # max_rel_pct=-200 and passed=True -- a silently flipped-sign
        # denominator fabricating a pass for a nonsensical reference.
        out = fstat(np.ones(3), -np.ones(3))
        self.assertIsNone(out['max_rel_pct'])
        self.assertIsNone(out['passed'])
        self.assertIsNotNone(out['max_rel_undefined_reason'])
        # Other fields (not pass/fail) remain real, finite numbers -- only
        # the percentage-error criterion itself is undefined.
        self.assertTrue(math.isfinite(out['rmse']))
        self.assertTrue(math.isfinite(out['bias']))

    def test_zero_reference_fs_is_also_explicitly_undefined(self):
        out = fstat(np.array([1.0, 1.1, 0.9]), np.array([1.0, 1.0, 0.0]))
        self.assertIsNone(out['max_rel_pct'])
        self.assertIsNone(out['passed'])
        self.assertIsNotNone(out['max_rel_undefined_reason'])

    def test_a_single_nonpositive_sample_in_an_otherwise_valid_window_still_triggers_it(self):
        # Not just an all-nonpositive window: ANY nonpositive reference
        # sample anywhere in the window must trip the guard, since the
        # unguarded source formula divides pointwise.
        out = fstat(np.array([1.5, 1.5, 1.5, 1.5]), np.array([1.5, 1.5, -0.001, 1.5]))
        self.assertIsNone(out['max_rel_pct'])
        self.assertIsNone(out['passed'])

    def test_compute_fs0_rejects_a_nonpositive_or_nonfinite_mean(self):
        rows = [row(t, 'factor_of_safety', 'slope', 'observations', v)
                for t, v in zip((0.0, 2.0, 4.0), (-1.0, -1.0, -1.0))]
        with self.assertRaisesRegex(ValueError, 'fs0 must be finite and positive'):
            compute_fs0(rows)


# A real-shaped 105-point quarter-hour grid, FS and P4 pressure both
# strictly positive throughout (matching the real archive's own range),
# with a clear fit/held-out divergence so blind_20_26 is non-degenerate.
_TIMES = tuple(round(i*0.25, 10) for i in range(105))
_FS0 = 1.5
_PAPER_FS = tuple(_FS0 - 0.35*(1 - math.exp(-i*0.03)) for i in range(105))  # strictly decreasing toward ~1.15
_P4_OBS = tuple(max(0.0, 6.0*(1 - math.exp(-max(0, i-20)*0.03))) for i in range(105))  # 0 until ~t=5h, rises after
_P4_FULL = tuple(v*1.02 for v in _P4_OBS)  # close fit throughout
_P4_SPLIT = tuple(v*1.02 if i <= 80 else v*3.0 + 5.0 for i, v in enumerate(_P4_OBS))  # diverges sharply after t=20h


def _structural_history():
    rows = []
    for t, v in zip(_TIMES, _PAPER_FS):
        rows.append(row(t, 'factor_of_safety', 'slope', 'observations', v))
    for t, p4 in zip(_TIMES, _P4_OBS):
        rows.append(row(t, 'pore_pressure', 'P4', 'observations', p4))
        full_fs = fs_from_pressure(np.array([_P4_FULL[_TIMES.index(t)]]), _FS0)[0]
        split_fs = fs_from_pressure(np.array([_P4_SPLIT[_TIMES.index(t)]]), _FS0)[0]
        rows.append(row(t, 'pore_pressure', 'P4', 'full', _P4_FULL[_TIMES.index(t)]))
        rows.append(row(t, 'pore_pressure', 'P4', 'split', _P4_SPLIT[_TIMES.index(t)]))
        rows.append(row(t, 'factor_of_safety', 'slope', 'full', float(full_fs)))
        rows.append(row(t, 'factor_of_safety', 'slope', 'split', float(split_fs)))
        rows.append(row(t, 'factor_of_safety', 'slope', 'fine', float(full_fs)))
    return rows


class RegisteredGridTests(unittest.TestCase):
    def test_accepts_the_real_quarter_hour_grid(self):
        rows = _structural_history()
        _assert_registered_grid(rows, 'factor_of_safety', 'slope', 'observations')
        _assert_registered_grid(rows, 'pore_pressure', 'P4', 'full')

    def test_rejects_a_missing_sample(self):
        rows = [r for r in _structural_history()
                 if not (r['variant'] == 'observations' and r['quantity'] == 'factor_of_safety' and r['time_h'] == 13.0)]
        with self.assertRaisesRegex(ValueError, 'not exactly the source'):
            _assert_registered_grid(rows, 'factor_of_safety', 'slope', 'observations')


class FsPeriodStatisticsTests(unittest.TestCase):
    def test_fixed_period_sample_counts_and_boundary(self):
        rows = _structural_history()
        fs0, periods = fs_period_statistics(rows)
        self.assertEqual(periods['check_measured_0_26']['n'], 105)
        self.assertEqual(periods['fit_0_26']['n'], 105)
        self.assertEqual(periods['cal_0_20']['n'], 81)
        self.assertEqual(periods['blind_20_26']['n'], 24)  # (20,26]: t=20.25..26.0

    def test_fs0_matches_compute_fs0_and_is_the_early_window_mean(self):
        rows = _structural_history()
        fs0, _ = fs_period_statistics(rows)
        self.assertAlmostEqual(fs0, compute_fs0(rows))
        expected = np.mean([v for t, v in zip(_TIMES, _PAPER_FS) if t < 8.0])
        self.assertAlmostEqual(fs0, expected)

    def test_check_measured_reconstructs_eq7_from_measured_pressure_directly(self):
        rows = _structural_history()
        fs0, periods = fs_period_statistics(rows)
        # Fully independent recomputation, bypassing the module's own helper call graph.
        expected_recon = [fs0*(1 - (p4/(GAMMA_KN_M3*HS4_M))/2) for p4 in _P4_OBS]
        e = np.array(expected_recon) - np.array(_PAPER_FS)
        self.assertAlmostEqual(periods['check_measured_0_26']['rmse'], math.sqrt(np.mean(e**2)), places=9)

    def test_full_and_split_candidates_pass_fit_and_fail_held_out_by_construction(self):
        rows = _structural_history()
        fs0, periods = fs_period_statistics(rows)
        self.assertTrue(periods['fit_0_26']['passed'])
        self.assertTrue(periods['cal_0_20']['passed'])
        self.assertFalse(periods['blind_20_26']['passed'])  # split diverges 1.5x after t=20h, by construction

    def test_rejects_a_missing_observation_sample(self):
        rows = [r for r in _structural_history()
                 if not (r['variant'] == 'observations' and r['quantity'] == 'factor_of_safety' and r['time_h'] == 4.0)]
        with self.assertRaisesRegex(ValueError, 'not exactly the source'):
            fs_period_statistics(rows)

    def test_cross_check_against_compare_passes_silently_on_consistent_data(self):
        # The cross_check in fs_period_statistics compares this module's own
        # fstat() output against an independent reference_history.compare()
        # call on the SAME stored rows -- the two can only disagree if the
        # windowing/matching logic itself has a bug (not reproducible by
        # spoiling fixture data, since both paths would read the identical
        # spoiled value); this just confirms it runs clean on consistent
        # data, which every other test in this class already exercises too.
        rows = _structural_history()
        fs_period_statistics(rows)  # must not raise


class FsAtFailureAndDepthFitTests(unittest.TestCase):
    def test_fs_at_failure_interpolates_at_the_fixed_time(self):
        rows = _structural_history()
        fs0, _ = fs_period_statistics(rows)
        out = fs_at_failure(rows, fs0)
        self.assertEqual(out['t'], 23.1)
        self.assertEqual(out['fs0'], fs0)
        t_arr = np.array(_TIMES)
        expected_paper = float(np.interp(23.1, t_arr, np.array(_PAPER_FS)))
        self.assertAlmostEqual(out['paper'], expected_paper)

    def test_fs_depth_fit_recovers_hs4_closely_when_full_matches_measured_relationship(self):
        # Build a fixture where the archived pressure/FS relationship EXACTLY
        # follows Eq. 7 with the literal HS4_M, so the re-fit should recover
        # it closely (not merely run without error).
        rows = []
        for t, p4 in zip(_TIMES, _P4_OBS):
            fs0 = 1.4
            fs_val = fs0*(1 - (p4/(GAMMA_KN_M3*HS4_M))/2)
            rows.append(row(t, 'pore_pressure', 'P4', 'observations', p4))
            rows.append(row(t, 'factor_of_safety', 'slope', 'observations', fs_val))
        out = fs_depth_fit(rows, 1.4)
        self.assertIsNone(out['hs_P1'])
        self.assertAlmostEqual(out['hs_P4'], HS4_M, places=6)
        self.assertAlmostEqual(out['rmse_with_fitted_depths'], 0.0, places=9)
        self.assertEqual(out['geometry_hs_P1'], HS1_M)
        self.assertEqual(out['geometry_hs_P4'], HS4_M)
        self.assertIsNone(out['depth_fit_undefined_reason'])

    def test_fs_depth_fit_is_explicitly_undefined_for_all_zero_measured_pressure(self):
        # Codex's 306 review: an all-zero P4 pressure record (zero
        # regressor norm) previously produced hs_P4=NaN/rmse=NaN by silent
        # division -- now explicit null + reason instead.
        rows = []
        for t in _TIMES:
            rows.append(row(t, 'pore_pressure', 'P4', 'observations', 0.0))
            rows.append(row(t, 'factor_of_safety', 'slope', 'observations', 1.4))
        out = fs_depth_fit(rows, 1.4)
        self.assertIsNone(out['hs_P4'])
        self.assertIsNone(out['rmse_with_fitted_depths'])
        self.assertIsNotNone(out['depth_fit_undefined_reason'])
        # geometry constants are still reported for reference even when the
        # fit itself is undefined.
        self.assertEqual(out['geometry_hs_P4'], HS4_M)

    def test_fs_depth_fit_output_is_json_safe_even_when_undefined(self):
        rows = []
        for t in _TIMES:
            rows.append(row(t, 'pore_pressure', 'P4', 'observations', 0.0))
            rows.append(row(t, 'factor_of_safety', 'slope', 'observations', 1.4))
        out = fs_depth_fit(rows, 1.4)
        json.dumps(out, allow_nan=False)  # must not raise: no NaN/Infinity anywhere


def _write_analytical_csv(path, pairs):
    import csv
    with open(path, 'w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_h', 'FS'])
        writer.writerows(pairs)


class PaperAnalyticalStatisticsTests(unittest.TestCase):
    def test_window_is_exactly_91_points_on_the_real_grid_matching_t_in_3_4_26(self):
        # Independent of any fixture: on the fixed 0..26h quarter-hour
        # grid, t>=3.4 first includes t=3.5 (3.25 is excluded), so this is
        # a property of PAPER_ANALYTICAL_AFTER_H/THROUGH_H and the grid
        # alone -- matches the oracle's own recorded n=91 exactly.
        grid = tuple(round(i*0.25, 10) for i in range(105))
        windowed = [t for t in grid if PAPER_ANALYTICAL_AFTER_H <= t <= PAPER_ANALYTICAL_THROUGH_H]
        self.assertEqual(len(windowed), 91)
        self.assertEqual(windowed[0], 3.5)
        self.assertEqual(windowed[-1], 26.0)

    def test_load_analytical_csv_round_trips_and_hashes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])
            times, values, digest = _load_analytical_csv(path)
            np.testing.assert_allclose(times, [1.0, 24.0])
            np.testing.assert_allclose(values, [1.0, 1.3])
            self.assertEqual(digest, sha256(path))

    def test_load_analytical_csv_rejects_wrong_header(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'bad.csv'
            path.write_text('t,fs\n1.0,1.0\n')
            with self.assertRaisesRegex(ValueError, 'expected header'):
                _load_analytical_csv(path)

    def test_load_analytical_csv_rejects_fewer_than_two_rows(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'one.csv'
            _write_analytical_csv(path, [(1.0, 1.0)])
            with self.assertRaisesRegex(ValueError, 'at least 2 data rows'):
                _load_analytical_csv(path)

    def test_load_analytical_csv_rejects_non_finite_values(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'nonfinite.csv'
            path.write_text('time_h,FS\n1.0,1.0\n2.0,nan\n3.0,1.1\n')
            with self.assertRaisesRegex(ValueError, 'must all be finite'):
                _load_analytical_csv(path)

    def test_load_analytical_csv_rejects_duplicate_times(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'dup.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (1.0, 1.1), (2.0, 1.2)])
            with self.assertRaisesRegex(ValueError, 'strictly increasing'):
                _load_analytical_csv(path)

    def test_load_analytical_csv_rejects_out_of_order_times_without_silently_sorting(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'unsorted.csv'
            _write_analytical_csv(path, [(2.0, 1.0), (1.0, 1.1)])  # descending, not a duplicate
            with self.assertRaisesRegex(ValueError, 'strictly increasing'):
                _load_analytical_csv(path)

    def test_paper_analytical_statistics_interpolates_holds_endpoints_and_windows_correctly(self):
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])  # 2 points -> exercises endpoint hold
            out = paper_analytical_statistics(rows, path)
            expected_sha256 = sha256(path)
        t_arr = np.array(_TIMES)
        windowed_mask = (t_arr >= PAPER_ANALYTICAL_AFTER_H) & (t_arr <= PAPER_ANALYTICAL_THROUGH_H)
        ref = np.array(_PAPER_FS)[windowed_mask]
        # Same constant-endpoint-hold np.interp the production code uses --
        # this test's job is the WIRING (grid, window, which series, which
        # helper), not re-deriving interpolation arithmetic (np.interp is a
        # trusted numpy primitive, as test_fs_at_failure_... already treats it).
        val = np.interp(t_arr[windowed_mask], [1.0, 24.0], [1.0, 1.3])
        expected = fstat(val, ref)
        self.assertEqual(out['n'], 91)
        for key in ('rmse', 'bias', 'mae', 'max_abs', 'max_rel_pct', 'r2', 'passed'):
            if isinstance(expected[key], bool) or expected[key] is None:
                self.assertEqual(out[key], expected[key], key)
            else:
                self.assertAlmostEqual(out[key], expected[key], places=9, msg=key)
        self.assertEqual(out['label'], 'paper_analytical_0_26')
        self.assertEqual(out['after_h_inclusive'], 3.4)
        self.assertEqual(out['through_h_inclusive'], 26.0)
        self.assertEqual(out['source_points'], 2)
        self.assertEqual(out['source_sha256'], expected_sha256)
        self.assertEqual(out['source_time_range_h'], [1.0, 24.0])
        self.assertEqual(out['max_source_gap_h'], 23.0)
        self.assertEqual(out['scored_time_range_h'], [3.5, 26.0])
        self.assertEqual(out['held_endpoint_scored_times_h'], list(np.arange(24.25, 26.01, 0.25)))
        self.assertEqual([p['time_h'] for p in out['scored_curve']], list(t_arr[windowed_mask]))
        np.testing.assert_array_equal([p['fs'] for p in out['scored_curve']], val)
        self.assertIn('constant endpoint hold', out['interpolation_operator'])
        # Endpoint hold, checked directly: t=26.0 is far past the source's
        # last point (24.0) yet must equal the held value (1.3), not an
        # extrapolated slope continuation.
        self.assertAlmostEqual(val[-1], 1.3, places=12)

    def test_plot_uses_the_exact_scored_analytical_values_and_marks_endpoint_holds(self):
        from unittest.mock import patch
        import matplotlib.pyplot as plt
        from validation.a1_fs_protocol import write_fs_period_view

        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder/'analytical.csv'
            _write_analytical_csv(source, [(4.0, 2.0), (24.0, 1.3)])
            protocol = source_fs_protocol(rows, analytical_csv=source)
            comparison = protocol['paper_analytical_0_26']
            self.assertEqual(comparison['held_endpoint_scored_times_h'][:2], [3.5, 3.75])
            with patch.object(plt, 'close'):
                image = write_fs_period_view(folder, rows, protocol=protocol)
                figure = plt.gcf()
            try:
                axis = figure.axes[0]
                curve = next(line for line in axis.lines if line.get_label().startswith('published analytical'))
                np.testing.assert_array_equal(curve.get_xdata(), [p['time_h'] for p in comparison['scored_curve']])
                np.testing.assert_array_equal(curve.get_ydata(), [p['fs'] for p in comparison['scored_curve']])
                held = next(c for c in axis.collections if c.get_label() == 'analytical endpoint-held samples')
                np.testing.assert_array_equal(held.get_offsets()[:, 0], comparison['held_endpoint_scored_times_h'])
                self.assertTrue(image.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'))
            finally:
                plt.close(figure)


def _labeled_lines(axis):
    """Explicitly-labeled Line2D artists only -- excludes axhline/axvline's
    own auto-added, auto-labeled ('_child...') Line2D entries, which
    matplotlib itself excludes from legends by the same '_' convention."""
    return [l for l in axis.lines if not l.get_label().startswith('_')]


class FsReportFigureTests(unittest.TestCase):
    """write_fs_report_figure -- the three-panel reproduction of the
    delivered report's own fig_fs.png (validate.py lines ~148-157):
    left (time histories), centre (parity), right (signed residuals).
    A separate function from write_fs_period_view (that one stays the
    existing, already-used single-panel diagnostic; see its own
    docstring and write_fs_report_figure's own docstring)."""

    @contextmanager
    def _figure(self, rows, protocol=None):
        """protocol=None is this test helper's own convenience (a fresh
        source_fs_protocol call) for tests that don't care which one --
        write_fs_report_figure itself now requires protocol explicitly
        and never computes one, so every such default lives here, not
        in production code."""
        from unittest.mock import patch
        import matplotlib.pyplot as plt
        from validation.a1_fs_protocol import write_fs_report_figure
        if protocol is None:
            protocol = source_fs_protocol(rows)
        with TemporaryDirectory() as tmp:
            with patch.object(plt, 'close'):
                image = write_fs_report_figure(Path(tmp), rows, protocol)
                figure = plt.gcf()
            self.assertTrue(image.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'))
        try:
            yield figure
        finally:
            plt.close(figure)

    def test_protocol_is_required_and_never_silently_recomputed(self):
        """Per Codex's own write_pressure_report_figure (committed the
        same tick as its sibling for Figure 1): a report-only figure
        writer must never rescore its own input. protocol has no
        default, and source_fs_protocol is never called from inside
        write_fs_report_figure itself."""
        from unittest.mock import patch
        from validation.a1_fs_protocol import write_fs_report_figure
        with self.assertRaises(TypeError):
            write_fs_report_figure('/unused', _structural_history())
        rows = _structural_history()
        protocol = source_fs_protocol(rows)
        with patch('validation.a1_fs_protocol.source_fs_protocol',
                   side_effect=AssertionError('No rescore')):
            with self._figure(rows, protocol=protocol):
                pass

    def test_three_panels_with_expected_structure_and_no_analytical(self):
        rows = _structural_history()
        with self._figure(rows) as figure:
            self.assertEqual(len(figure.axes), 3)
            ax0, ax1, ax2 = figure.axes
            self.assertEqual([l.get_label() for l in _labeled_lines(ax0)],
                              ['Xu et al. (Fig. 15, experimental)', 'Model, calibrated 0-26 h',
                               'Model, calibrated 0-20 h'])
            self.assertEqual(len(ax1.collections), 2)  # 1:1 line is a plain Line2D, not a collection
            self.assertEqual([l.get_label() for l in _labeled_lines(ax2)],
                              ['fit', '0-20 h cal. / hold-out'])

    def test_left_panel_includes_the_analytical_curve_only_when_configured(self):
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            source = Path(tmp)/'analytical.csv'
            _write_analytical_csv(source, [(0.0, 1.4), (26.0, 1.1)])
            protocol = source_fs_protocol(rows, analytical_csv=source)
        with self._figure(rows, protocol=protocol) as figure:
            labels = [l.get_label() for l in _labeled_lines(figure.axes[0])]
            self.assertIn('Xu et al. analytical (Iverson)', labels)

    def test_parity_panel_masks_the_split_series_to_105_full_vs_24_held_out(self):
        """The structural fixture's own split series matches the fit
        series until t=20h then diverges sharply (see _structural_
        history's own _P4_SPLIT) -- a real, checkable mask boundary,
        not a tautology."""
        rows = _structural_history()
        with self._figure(rows) as figure:
            ax1 = figure.axes[1]
            full_scatter, split_scatter = ax1.collections
            self.assertEqual(len(full_scatter.get_offsets()), 105)
            self.assertEqual(len(split_scatter.get_offsets()), 24)

    def test_residual_panel_plots_the_whole_grid_unmasked_for_both_lines(self):
        """Per the source script's own fig_fs.png: the hold-out residual
        line is NOT masked to T>20 -- it is plotted over the whole
        record, covering both its 0-20h calibration part and its
        (20,26]h hold-out part (the label says so: '0-20 h cal. /
        hold-out')."""
        rows = _structural_history()
        with self._figure(rows) as figure:
            for line in _labeled_lines(figure.axes[2]):
                self.assertEqual(len(line.get_xdata()), 105)

    def test_residual_values_are_signed_model_minus_paper(self):
        """Exact cross-check against fs_from_pressure itself (the real
        Eq. 7 code path, not a reconstructed formula): the plotted
        residual arrays must equal fs_from_pressure(P4_variant, FS0) -
        paper_fs elementwise, confirming higher PWP after t=20h (the
        fixture's own _P4_SPLIT *3.0+5.0 divergence) correctly reads
        as LOWER FS (negative residual), never mistaken for higher."""
        rows = _structural_history()
        protocol = source_fs_protocol(rows)
        with self._figure(rows, protocol=protocol) as figure:
            ax2 = figure.axes[2]
            fit_line = next(l for l in _labeled_lines(ax2) if l.get_label() == 'fit')
            split_line = next(l for l in _labeled_lines(ax2) if l.get_label() == '0-20 h cal. / hold-out')
            paper = np.array(_PAPER_FS)
            expected_fit = fs_from_pressure(np.array(_P4_FULL), _FS0) - paper
            expected_split = fs_from_pressure(np.array(_P4_SPLIT), _FS0) - paper
            np.testing.assert_allclose(fit_line.get_ydata(), expected_fit)
            np.testing.assert_allclose(split_line.get_ydata(), expected_split)
            held = np.array(_TIMES) > 20.0
            self.assertTrue(np.all(expected_split[held] < -0.5))

    def test_parity_title_shows_the_fit_periods_own_r2(self):
        rows = _structural_history()
        protocol = source_fs_protocol(rows)
        with self._figure(rows, protocol=protocol) as figure:
            r2 = protocol['by_period']['fit_0_26']['r2']
            self.assertIn(f'{r2:.2f}', figure.axes[1].get_title())

    @unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
    def test_mean_plotted_residual_matches_the_scored_bias_on_the_real_archive(self):
        """Cross-check against fs_period_statistics' own fstat (bias =
        mean(model - paper)): the fit line's mean must equal fit_0_26's
        bias exactly (same full 0-26h window), and the split line's
        mean restricted to T>20h must equal blind_20_26's bias exactly
        -- proving the plotted arrays are the real scored series, not a
        separate, potentially-diverging re-derivation."""
        rows = read_history(REAL_RUN / 'history.csv')
        protocol = source_fs_protocol(rows)
        with self._figure(rows, protocol=protocol) as figure:
            ax2 = figure.axes[2]
            fit_line = next(l for l in _labeled_lines(ax2) if l.get_label() == 'fit')
            split_line = next(l for l in _labeled_lines(ax2) if l.get_label() == '0-20 h cal. / hold-out')
            self.assertAlmostEqual(float(np.mean(fit_line.get_ydata())),
                                    protocol['by_period']['fit_0_26']['bias'], places=12)
            held = fit_line.get_xdata() > 20.0
            self.assertAlmostEqual(float(np.mean(split_line.get_ydata()[held])),
                                    protocol['by_period']['blind_20_26']['bias'], places=12)

    def test_supplied_protocol_does_not_bypass_the_series_grid_check(self):
        """protocol and history_rows are two separate arguments: a
        protocol computed from a correctly-gridded run must not mask
        history_rows having since drifted off that same grid."""
        from validation.a1_fs_protocol import write_fs_report_figure
        rows = _structural_history()
        protocol = source_fs_protocol(rows)
        broken = [dict(r) for r in rows]
        target = next(r for r in broken if r['quantity'] == 'factor_of_safety'
                      and r['variant'] == 'full' and r['time_h'] == 26.0)
        target['time_h'] = 26.1
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / 'new'
            with self.assertRaisesRegex(ValueError, 'not exactly the source'):
                write_fs_report_figure(out, broken, protocol)
            self.assertFalse(out.exists())

    def test_existing_report_figure_is_preserved(self):
        """Per Codex's own write_pressure_report_figure (its sibling
        for Figure 1): an existing target PNG must be refused, not
        silently replaced."""
        from validation.a1_fs_protocol import write_fs_report_figure
        rows = _structural_history()
        protocol = source_fs_protocol(rows)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fs_report_figure.png'
            path.write_bytes(b'preserve prior artifact')
            with self.assertRaises(FileExistsError):
                write_fs_report_figure(tmp, rows, protocol)
            self.assertEqual(path.read_bytes(), b'preserve prior artifact')

    def test_figure_is_closed_even_when_the_save_itself_fails(self):
        """Per Codex's own 15:15UTC review: a failed save must not leak
        an open matplotlib figure."""
        import matplotlib.pyplot as plt
        from unittest.mock import patch
        from validation.a1_fs_protocol import write_fs_report_figure
        rows = _structural_history()
        protocol = source_fs_protocol(rows)
        before = set(plt.get_fignums())
        with TemporaryDirectory() as tmp:
            with patch('matplotlib.figure.Figure.savefig', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    write_fs_report_figure(tmp, rows, protocol)
        self.assertEqual(set(plt.get_fignums()), before)


def _supplemental_reference(path, case_id, expected_sha256=None):
    return dict(schema='ohq-slope.a1-supplemental-reference.v1', purpose='paper_analytical_0_26',
                case_id=case_id, source_path=str(path), units={'time': 'hours', 'value': 'dimensionless_fs'},
                label='test fixture', expected_sha256=expected_sha256 or sha256(path))


class AnalyticalCsvHashIdentityTests(unittest.TestCase):
    """Codex's A37/362 review: run_task given a real analytical_csv AND a
    deliberately wrong analytical_csv_expected_sha256 ('0'*64) previously
    returned a normal, fully-scored report against the file's real hash --
    the expected-pin field was accepted but never actually read back out
    of config, let alone compared. Reproduced directly before fixing
    (confirmed the exact same call returned a scored report on the
    pre-fix code); these tests cover the fix across paper_analytical_
    statistics, source_fs_protocol, and run_task."""

    def test_paper_analytical_statistics_rejects_wrong_pin_before_scoring(self):
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                paper_analytical_statistics(rows, analytical_csv=path, analytical_csv_expected_sha256='0'*64)

    def test_correct_pin_scores_identically_to_the_unpinned_call(self):
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])
            real_sha = sha256(path)
            unpinned = paper_analytical_statistics(rows, analytical_csv=path)
            pinned = paper_analytical_statistics(rows, analytical_csv=path, analytical_csv_expected_sha256=real_sha)
            for key in ('n', 'rmse', 'bias', 'max_rel_pct', 'source_sha256'):
                self.assertEqual(pinned[key], unpinned[key], key)
            self.assertIsNone(pinned['supplemental_reference'])

    def test_run_task_rejects_wrong_pin_before_any_report_is_produced(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            csv_path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(csv_path, [(1.0, 1.0), (24.0, 1.3)])
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                run_task(dict(run=str(run), analytical_csv=str(csv_path),
                               analytical_csv_expected_sha256='0'*64))

    def test_run_task_with_correct_pin_matches_the_unpinned_report(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            csv_path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(csv_path, [(1.0, 1.0), (24.0, 1.3)])
            real_sha = sha256(csv_path)
            unpinned = run_task(dict(run=str(run), analytical_csv=str(csv_path)))
            pinned = run_task(dict(run=str(run), analytical_csv=str(csv_path),
                                    analytical_csv_expected_sha256=real_sha))
            self.assertEqual(pinned['protocol']['paper_analytical_0_26']['n'],
                              unpinned['protocol']['paper_analytical_0_26']['n'])

    def test_cli_with_wrong_pin_fails_before_creating_any_output(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            csv_path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(csv_path, [(1.0, 1.0), (24.0, 1.3)])
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run), analytical_csv=str(csv_path),
                                          analytical_csv_expected_sha256='0'*64))
            output = Path(tmp)/'out'
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(output)])
            self.assertFalse(output.exists())


class SupplementalReferenceTests(unittest.TestCase):
    """The full versioned descriptor (the same shape backend.archived_
    catalog's own entries already use), accepted directly by run_task/
    source_fs_protocol as an alternative to a bare analytical_csv path --
    reuses validation.analytical_reference.load_reference, no second
    parser or hash check."""

    def test_source_fs_protocol_scores_identically_via_descriptor_or_bare_path(self):
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])
            via_path = source_fs_protocol(rows, analytical_csv=path)
            via_descriptor = source_fs_protocol(
                rows, supplemental_reference=_supplemental_reference(path, A1_CASE), case_id=A1_CASE)
            pa_path, pa_desc = via_path['paper_analytical_0_26'], via_descriptor['paper_analytical_0_26']
            for key in ('n', 'rmse', 'bias', 'max_rel_pct', 'source_sha256'):
                self.assertEqual(pa_desc[key], pa_path[key], key)
            self.assertIsNone(pa_path['supplemental_reference'])
            self.assertEqual(pa_desc['supplemental_reference']['case_id'], A1_CASE)

    def test_wrong_pin_in_descriptor_is_rejected_before_scoring(self):
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])
            bad = _supplemental_reference(path, A1_CASE, expected_sha256='0'*64)
            with self.assertRaises(ValueError):
                source_fs_protocol(rows, supplemental_reference=bad, case_id=A1_CASE)

    def test_supplying_both_analytical_csv_and_supplemental_reference_is_rejected(self):
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])
            with self.assertRaisesRegex(ValueError, 'not be combined'):
                source_fs_protocol(rows, analytical_csv=path,
                                    supplemental_reference=_supplemental_reference(path, A1_CASE), case_id=A1_CASE)

    def test_supplemental_reference_rejects_a_conflicting_loose_pin_too(self):
        # Codex's A40/370 review: a valid descriptor plus a conflicting
        # loose analytical_csv_expected_sha256 (no analytical_csv path)
        # previously scored anyway -- the descriptor branch never looked at
        # the loose pin at all, so it was silently ignored despite looking
        # like a second identity check. Reproduced directly before fixing.
        rows = _structural_history()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(path, [(1.0, 1.0), (24.0, 1.3)])
            with self.assertRaisesRegex(ValueError, 'not be combined'):
                source_fs_protocol(rows, analytical_csv_expected_sha256='0'*64,
                                    supplemental_reference=_supplemental_reference(path, A1_CASE), case_id=A1_CASE)

    def test_loose_pin_with_no_path_and_no_descriptor_is_rejected(self):
        # Codex's A40/370 review: analytical_csv_expected_sha256 alone (no
        # analytical_csv, no supplemental_reference) previously fell through
        # to the "nothing configured" branch, silently dropping the pin.
        # Reproduced directly before fixing.
        rows = _structural_history()
        with self.assertRaisesRegex(ValueError, 'requires analytical_csv'):
            source_fs_protocol(rows, analytical_csv_expected_sha256='0'*64)

    def test_run_task_accepts_supplemental_reference_from_config(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            csv_path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(csv_path, [(1.0, 1.0), (24.0, 1.3)])
            result = run_task(dict(run=str(run),
                                    supplemental_reference=_supplemental_reference(csv_path, A1_CASE)))
            pa = result['protocol']['paper_analytical_0_26']
            self.assertIsNotNone(pa)
            self.assertEqual(pa['supplemental_reference']['case_id'], A1_CASE)

    def test_cli_with_supplemental_reference_records_it_in_effective_config(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            csv_path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(csv_path, [(1.0, 1.0), (24.0, 1.3)])
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run),
                                          supplemental_reference=_supplemental_reference(csv_path, A1_CASE)))
            output = Path(tmp)/'out'
            main(['--config', str(config_path), '--output', str(output)])
            effective = json.loads((output/'effective_config.json').read_text())
            self.assertEqual(effective['supplemental_reference']['case_id'], A1_CASE)
            report = json.loads((output/'report.json').read_text())
            self.assertIsNotNone(report['protocol']['paper_analytical_0_26'])


class SourceFsProtocolTests(unittest.TestCase):
    def test_wraps_schema_constants_and_limits(self):
        rows = _structural_history()
        report = source_fs_protocol(rows)
        self.assertEqual(report['schema'], 'ohq-slope.a1-fs-protocol.v1')
        self.assertEqual(report['gamma_kN_m3'], GAMMA_KN_M3)
        self.assertEqual(report['geometry_hs4_m'], HS4_M)
        self.assertEqual(report['limits'], list(METHODOLOGICAL_LIMITS))
        self.assertTrue(any('paper_analytical_0_26' in limit for limit in report['limits']))
        for period in PERIOD_ORDER:
            self.assertIn(period, report['by_period'])
        self.assertIn('fs_at_failure', report)
        self.assertIn('fs_depth_fit', report)
        # analytical_csv omitted (this test's default call) must never fabricate a result.
        self.assertIsNone(report['paper_analytical_0_26'])
        self.assertIsNotNone(report['paper_analytical_0_26_unavailable_reason'])
        self.assertNotIn('paper_analytical_0_26', report['by_period'])


def _write_fake_run(output, *, case_id=A1_CASE, spoil_hash=False, state='completed', backend='external_a1_fem',
                     rows=None):
    output = Path(output)
    output.mkdir(parents=True)
    rows = _structural_history() if rows is None else rows
    write_history(output/'history.csv', rows)
    manifest = dict(schema='ohq-slope.reference-history.v1', case_id=case_id, backend=backend, state=state,
                    history_sha256='0'*64 if spoil_hash else __import__('validation.reference_history',
                        fromlist=['sha256']).sha256(output/'history.csv'))
    write_json(output/'manifest.json', manifest)
    return output


class RunTaskAndCliTests(unittest.TestCase):
    def test_run_task_contract(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            result = run_task(dict(run=str(run)))
            self.assertEqual(result['case_id'], A1_CASE)
            self.assertEqual(result['schema'], 'ohq-slope.a1-fs-protocol.v1')
            self.assertEqual(result['mode'], 'archived_history_source_protocol_not_candidate_simulation')

    def test_run_task_wires_analytical_csv_through_when_configured(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            csv_path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(csv_path, [(1.0, 1.0), (24.0, 1.3)])
            result = run_task(dict(run=str(run), analytical_csv=str(csv_path)))
            pa = result['protocol']['paper_analytical_0_26']
            self.assertIsNotNone(pa)
            self.assertIsNone(result['protocol']['paper_analytical_0_26_unavailable_reason'])
            self.assertEqual(pa['n'], 91)
            # Omitting it is still the default and still never fabricates a result.
            result_without = run_task(dict(run=str(run)))
            self.assertIsNone(result_without['protocol']['paper_analytical_0_26'])

    def test_rejects_case_id_mismatch(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            with self.assertRaisesRegex(ValueError, 'Case id mismatch'):
                run_task(dict(run=str(run), case_id='not_a1'))

    def test_rejects_incomplete_run(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run', state='running')
            with self.assertRaises(ValueError):
                run_task(dict(run=str(run)))

    def test_rejects_hash_mismatch(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run', spoil_hash=True)
            with self.assertRaises(ValueError):
                run_task(dict(run=str(run)))

    def test_cli_writes_report_csv_markdown_and_plot(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run)))
            output = Path(tmp)/'out'
            main(['--config', str(config_path), '--output', str(output)])
            report = json.loads((output/'report.json').read_text())
            self.assertEqual(report['schema'], 'ohq-slope.a1-fs-protocol.v1')
            self.assertTrue((output/'fs_period_statistics.csv').is_file())
            self.assertTrue((output/'report.md').is_file())
            self.assertTrue((output/'fs_period_view.png').is_file())
            effective = json.loads((output/'effective_config.json').read_text())
            self.assertEqual(effective['run'], str(run))
            self.assertEqual(effective['case_id'], A1_CASE)
            self.assertIn('Methodological limits', (output/'report.md').read_text())

    def test_cli_with_analytical_csv_records_it_in_effective_config_and_markdown(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            csv_path = Path(tmp)/'fig15.csv'
            _write_analytical_csv(csv_path, [(1.0, 1.0), (24.0, 1.3)])
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run), analytical_csv=str(csv_path)))
            output = Path(tmp)/'out'
            main(['--config', str(config_path), '--output', str(output)])
            report = json.loads((output/'report.json').read_text())
            self.assertIsNotNone(report['protocol']['paper_analytical_0_26'])
            effective = json.loads((output/'effective_config.json').read_text())
            self.assertEqual(effective['analytical_csv'], str(csv_path.resolve()))
            md = (output/'report.md').read_text()
            self.assertIn('Paper analytical reference', md)
            self.assertNotIn('Not computed:', md)
            csv_rows = list(csv.DictReader((output/'fs_period_statistics.csv').open()))
            self.assertEqual([row['period'] for row in csv_rows],
                              [*PERIOD_ORDER, 'paper_analytical_0_26'])

    def test_cli_without_analytical_csv_has_no_extra_csv_row(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run)))
            output = Path(tmp)/'out'
            main(['--config', str(config_path), '--output', str(output)])
            csv_rows = list(csv.DictReader((output/'fs_period_statistics.csv').open()))
            self.assertEqual([row['period'] for row in csv_rows], list(PERIOD_ORDER))

    def test_cli_rejects_output_already_existing(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run)))
            output = Path(tmp)/'out'
            output.mkdir()
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(output)])

    def test_cli_rejects_output_equal_to_or_nested_under_the_config_file(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run)))
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(config_path)])

    def test_source_files_unchanged_after_a_run(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run')
            before = (run/'manifest.json').read_bytes()
            run_task(dict(run=str(run)))
            self.assertEqual((run/'manifest.json').read_bytes(), before)

    def test_no_output_directory_is_created_when_the_config_is_rejected(self):
        # Codex's 306 review: build_and_save_report must reject (via
        # run_task) BEFORE new_output creates anything on disk.
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run', spoil_hash=True)
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run)))
            output = Path(tmp)/'out'
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(output)])
            self.assertFalse(output.exists())

    def test_cli_end_to_end_on_a_zero_pressure_archive_writes_a_json_safe_undefined_report(self):
        # A full CLI run on a degenerate (all-zero P4 pressure) but
        # otherwise registered-grid-valid archive must still succeed and
        # produce a finite, JSON-safe report -- never crash on a NaN/
        # Infinity, and never silently fabricate a pass.
        rows = []
        for t, v in zip(_TIMES, _PAPER_FS):
            rows.append(row(t, 'factor_of_safety', 'slope', 'observations', v))
            rows.append(row(t, 'pore_pressure', 'P4', 'observations', 0.0))
            rows.append(row(t, 'pore_pressure', 'P4', 'full', 0.0))
            rows.append(row(t, 'pore_pressure', 'P4', 'split', 0.0))
            rows.append(row(t, 'factor_of_safety', 'slope', 'full', v))
            rows.append(row(t, 'factor_of_safety', 'slope', 'split', v))
            rows.append(row(t, 'factor_of_safety', 'slope', 'fine', v))
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp)/'run', rows=rows)
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(run)))
            output = Path(tmp)/'out'
            main(['--config', str(config_path), '--output', str(output)])
            report_text = (output/'report.json').read_text()
            report = json.loads(report_text)
            json.dumps(report, allow_nan=False)  # re-serializes cleanly: no NaN/Infinity reached the file
            self.assertIsNone(report['protocol']['fs_depth_fit']['hs_P4'])
            self.assertIsNotNone(report['protocol']['fs_depth_fit']['depth_fit_undefined_reason'])


@unittest.skipUnless(REAL_RUN.is_dir() and ORACLE_PATH.is_file(),
                      'Real archived A1 run or the original validate.py stats.json oracle is not available.')
class RealArchivedHistoryReproductionTests(unittest.TestCase):
    FIELD_TO_ORACLE_KEY = dict(n='n', rmse='rmse', bias='bias', mae='mae', max_abs='max_abs',
                               max_rel_pct='max_rel', r2='r2', passed='passed')

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN/'history.csv')
        cls.oracle = json.loads(ORACLE_PATH.read_text())
        cls.report = source_fs_protocol(cls.rows)
        cls.report_with_analytical = (source_fs_protocol(cls.rows, analytical_csv=ANALYTICAL_CSV_PATH)
                                       if ANALYTICAL_CSV_PATH.is_file() else None)

    def test_matches_every_scalar_oracle_field_for_every_period(self):
        for period in PERIOD_ORDER:
            mine = self.report['by_period'][period]
            theirs = self.oracle['fs'][period]
            for mk, ok in self.FIELD_TO_ORACLE_KEY.items():
                if isinstance(mine[mk], bool):
                    self.assertEqual(mine[mk], theirs[ok], f'{period}/{mk}')
                else:
                    self.assertAlmostEqual(mine[mk], theirs[ok], places=6, msg=f'{period}/{mk}')

    def test_matches_fs_at_failure_oracle(self):
        mine = self.report['fs_at_failure']
        theirs = self.oracle['fs_at_failure']
        for key in ('t', 'paper', 'fit', 'blind_model', 'fs0', 'min_paper', 'min_fit'):
            self.assertAlmostEqual(mine[key], theirs[key], places=6, msg=key)

    @unittest.skipUnless(ANALYTICAL_CSV_PATH.is_file(), 'Fig15_A1_analytical.csv is not available.')
    def test_matches_paper_analytical_0_26_oracle_against_the_real_delivered_csv(self):
        mine = self.report_with_analytical['paper_analytical_0_26']
        theirs = self.oracle['fs']['paper_analytical_0_26']
        for mk, ok in self.FIELD_TO_ORACLE_KEY.items():
            if isinstance(mine[mk], bool):
                self.assertEqual(mine[mk], theirs[ok], mk)
            else:
                self.assertAlmostEqual(mine[mk], theirs[ok], places=6, msg=mk)
        self.assertEqual(mine['source_sha256'],
                          'e4b0520a2beee7c0a026a3bf90ac21d30019b5cebeb4716cd2f2d9452d61fc8c')
        self.assertIsNone(self.report_with_analytical['paper_analytical_0_26_unavailable_reason'])
        # PERIOD_ORDER/by_period/periods must be completely unaffected by
        # configuring analytical_csv -- this is what keeps
        # a1_archived_workflow.py's own strict by_period key-set check safe.
        self.assertNotIn('paper_analytical_0_26', self.report_with_analytical['by_period'])
        self.assertNotIn('paper_analytical_0_26', self.report_with_analytical['periods'])
        for period in PERIOD_ORDER:
            self.assertEqual(self.report_with_analytical['by_period'][period], self.report['by_period'][period])

    def test_matches_fs_depth_fit_oracle(self):
        mine = self.report['fs_depth_fit']
        theirs = self.oracle['fs_depth_fit']
        self.assertIsNone(mine['hs_P1'])
        self.assertIsNone(theirs['hs_P1'])
        for key in ('hs_P4', 'rmse_with_fitted_depths', 'geometry_hs_P1', 'geometry_hs_P4'):
            self.assertAlmostEqual(mine[key], theirs[key], places=6, msg=key)

    def test_run_task_on_the_real_archive(self):
        result = run_task(dict(run=str(REAL_RUN)))
        self.assertEqual(result['case_id'], A1_CASE)
        self.assertAlmostEqual(result['protocol']['fs0'], self.oracle['fs_at_failure']['fs0'], places=6)

    def test_cli_against_the_real_archive_writes_report(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp)/'config.json'
            write_json(config_path, dict(run=str(REAL_RUN)))
            output = Path(tmp)/'out'
            main(['--config', str(config_path), '--output', str(output)])
            self.assertTrue((output/'report.json').is_file())
            self.assertTrue((output/'fs_period_view.png').is_file())

    def test_source_file_unchanged_after_real_run(self):
        before = (REAL_RUN/'manifest.json').read_bytes()
        run_task(dict(run=str(REAL_RUN)))
        self.assertEqual((REAL_RUN/'manifest.json').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
