import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from validation.a1_calibration_objective import (MAX_PARAMETER_ULPS, SOLVER_FAILURE_LOSS,
    AlwaysFailingBackend, ArchivedHistoryBackend, SolverFailure, ToyParameterDependentBackend,
    _ulps_between, archived_pressure_objective, boundary_penalty, decode_parameters,
    evaluate_candidate, main, parameters_match, run_task, signed_pressure_diagnostic)
from validation.external_cases import A1_CASE
from validation.reference_history import read_history, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
REVIEW_296 = DROPBOX_ROOT / 'Progress/296_Codex_Integration_Unblock_Review_2026-12-29'
SENSORS = ('P2', 'P3', 'P4', 'P5')

# The four decoder/penalty oracle cases independently computed by Codex's own
# review (AST-extracted par(), no source import) -- see 296's
# review_and_objective_oracles.json::pure_A1_parameter_oracles.
ORACLE_CASES = [
    ([0.0] * 8, dict(Ks=0.005000000000000002, Ka=0.3, por=0.3, psi0=5.0,
                      layers=[0.05000000000000001] * 3, hp=0.0), 0.0),
    ([0.5] * 8, dict(Ks=0.038729833462074176, Ka=3.0000000000000004, por=0.375, psi0=12.5,
                      layers=[1.0, 1.0, 1.0], hp=0.3), 0.0),
    ([1.0] * 8, dict(Ks=0.30000000000000004, Ka=30.000000000000014, por=0.45, psi0=20.0,
                      layers=[19.999999999999996] * 3, hp=0.6), 0.0),
    ([-0.25, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 1.25],
     dict(Ks=0.005000000000000002, Ka=3.0000000000000004, por=0.375, psi0=12.5,
          layers=[1.0, 1.0, 1.0], hp=0.6), 1.0),
]


class DecodeAndPenaltyOracleTests(unittest.TestCase):
    def test_matches_calibrate_A1_decoder_oracles(self):
        for u, expected, _ in ORACLE_CASES:
            self.assertEqual(decode_parameters(u), expected)

    def test_matches_calibrate_A1_boundary_penalty_oracles(self):
        for u, _, expected_penalty in ORACLE_CASES:
            self.assertEqual(boundary_penalty(u), expected_penalty)

    def test_decode_rejects_wrong_length(self):
        with self.assertRaisesRegex(ValueError, 'Expected 8'):
            decode_parameters([0.5] * 7)

    def test_penalty_rejects_wrong_length(self):
        with self.assertRaisesRegex(ValueError, 'Expected 8'):
            boundary_penalty([0.5] * 7)

    def test_decode_rejects_nonfinite_u(self):
        with self.assertRaisesRegex(ValueError, 'must be finite'):
            decode_parameters([0.5] * 7 + [float('nan')])

    def test_penalty_rejects_nonfinite_u(self):
        with self.assertRaisesRegex(ValueError, 'must be finite'):
            boundary_penalty([0.5] * 7 + [float('inf')])

    def test_decode_clips_but_penalty_uses_raw_u(self):
        # u=-0.25 and u=1.25 decode as if clipped to 0/1 (in-bounds physical
        # parameters), but still contribute to the boundary penalty.
        u = [-0.25, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 1.25]
        decoded = decode_parameters(u)
        self.assertEqual(decoded['Ks'], decode_parameters([0.0] + list(u[1:7]) + [1.0])['Ks'])
        self.assertGreater(boundary_penalty(u), 0.0)

    def test_parameters_match_tolerates_roundoff_but_not_real_differences(self):
        # ULP-scale bound (Progress/301's review): the real archived oracles
        # diverge from their bound snapshot by 0-1 ULP, so that is the
        # premise to test "roundoff" with -- not an arbitrary 1e-12 relative
        # nudge, which 301 measured at ~5582 ULPs and is rightly rejected.
        a = decode_parameters([0.5] * 8)
        one_ulp_away = dict(a, Ks=math.nextafter(a['Ks'], math.inf))
        self.assertTrue(parameters_match(a, one_ulp_away))
        old_tolerance_relative_nudge = dict(a, Ks=a['Ks'] * (1 + 1e-12))  # ~5582 ULPs: a real difference
        self.assertFalse(parameters_match(a, old_tolerance_relative_nudge))
        c = decode_parameters([0.6] * 8)  # a genuinely different candidate
        self.assertFalse(parameters_match(a, c))

    def test_parameters_match_rejects_the_1e8_u_perturbation_301_found_accepted(self):
        # Progress/301's own probe: candidate_u[0] += 1e-8 was accepted by
        # the old rel_tol=1e-6/abs_tol=1e-9 policy and returned the
        # identical old loss. Reproduced here directly on the decoded
        # parameters (the real-run version is in
        # RealArchivedHistoryReproductionTests).
        u = [0.5622987196516421, 0.5564443593210266, 0.9502502054108366, 0.8617178652447365,
             0.363536143465057, 0.22384976153256025, 0.5283172018577335, 0.6891514343316522]
        perturbed_u = [u[0] + 1e-8] + u[1:]
        a, b = decode_parameters(u), decode_parameters(perturbed_u)
        self.assertGreater(_ulps_between(a['Ks'], b['Ks']), 1000)  # not a rounding-scale difference
        self.assertFalse(parameters_match(a, b))

    def test_parameters_match_rejects_malformed_layers(self):
        a = decode_parameters([0.5] * 8)
        truncated = dict(a, layers=a['layers'][:1])  # zip() alone would silently truncate to this
        with self.assertRaisesRegex(ValueError, 'exactly 3 elements'):
            parameters_match(a, truncated)


def _synthetic_history(variant='model_raw'):
    """All four tracked sensors carry the SAME (model, observations) pattern
    at t=0,1,2, so pooling them does not change the per-pair RMSE/bias
    numbers from a single-sensor fixture -- just repeats them 4x. Plus one
    quantity and one sensor this module must exclude."""
    rows = []
    for sensor in SENSORS:
        rows += [
            row(0.0, 'pore_pressure', sensor, variant, -2.0),  # negative -> clipped to 0
            row(1.0, 'pore_pressure', sensor, variant, 3.0),
            row(2.0, 'pore_pressure', sensor, variant, 5.0),   # excluded by through_h=1
            row(0.0, 'pore_pressure', sensor, 'observations', 1.0),
            row(1.0, 'pore_pressure', sensor, 'observations', 2.0),
            row(2.0, 'pore_pressure', sensor, 'observations', 4.0),
        ]
    rows += [
        row(0.0, 'factor_of_safety', 'slope', variant, 1.5),       # wrong quantity: excluded
        row(0.0, 'factor_of_safety', 'slope', 'observations', 1.4),
        row(0.0, 'pore_pressure', 'P9', variant, 9.0),             # non-tracked sensor: excluded
        row(0.0, 'pore_pressure', 'P9', 'observations', 9.0),
    ]
    return rows


class ArchivedPressureObjectiveTests(unittest.TestCase):
    def test_clips_negative_model_values_before_comparing(self):
        rows = _synthetic_history()
        result = archived_pressure_objective(rows, 'model_raw', through_h=2.0)
        pooled = result['pooled']['pore_pressure']
        # Per sensor, errors (0-1),(3-2),(5-4) = -1,1,1; repeated identically
        # across all 4 sensors leaves RMSE/bias unchanged, just n x4.
        self.assertEqual(pooled['n'], 12)
        self.assertAlmostEqual(pooled['rmse'], 1.0)
        self.assertAlmostEqual(pooled['bias'], 1 / 3)

    def test_through_h_window_is_inclusive(self):
        rows = _synthetic_history()
        at_one = archived_pressure_objective(rows, 'model_raw', through_h=1.0)
        self.assertEqual(at_one['pooled']['pore_pressure']['n'], 8)  # 4 sensors x (t=0,1)
        just_under_two = archived_pressure_objective(rows, 'model_raw', through_h=1.9999)
        self.assertEqual(just_under_two['pooled']['pore_pressure']['n'], 8)

    def test_rejects_nonfinite_or_nonpositive_through_h(self):
        rows = _synthetic_history()
        for bad in (float('nan'), float('inf'), 0.0, -1.0):
            with self.assertRaisesRegex(ValueError, 'through_h_inclusive'):
                archived_pressure_objective(rows, 'model_raw', through_h=bad)

    def test_excludes_other_quantities_and_untracked_sensors(self):
        rows = _synthetic_history()
        result = archived_pressure_objective(rows, 'model_raw', through_h=2.0)
        self.assertEqual(set(result['pooled']), {'pore_pressure'})  # no factor_of_safety leaked in
        self.assertEqual({d['location_id'] for d in result['by_location']}, set(SENSORS))  # P9 excluded

    def test_mismatched_keys_raise(self):
        rows = _synthetic_history() + [row(3.0, 'pore_pressure', 'P2', 'model_raw', 1.0)]
        with self.assertRaisesRegex(ValueError, 'identical nonempty'):
            archived_pressure_objective(rows, 'model_raw', through_h=3.0)

    def test_rejects_when_a_tracked_sensor_is_missing_from_both_sides(self):
        # compare() alone would accept the matching P2/P3/P4 subset; the
        # extra check here must still refuse because P5 is absent.
        rows = [r for r in _synthetic_history() if r['location_id'] != 'P5']
        with self.assertRaisesRegex(ValueError, "missing sensor.*'P5'"):
            archived_pressure_objective(rows, 'model_raw', through_h=2.0)

    def test_rejects_negative_infinity_model_value_rather_than_silently_clipping_to_zero(self):
        # The genuinely dangerous case, not just nan: max(-inf, 0.0) == 0.0
        # in Python -- an ordinary-looking finite result -- so clipping
        # before validating would launder a -inf value into a normal one.
        rows = _synthetic_history()
        rows[0] = row(0.0, 'pore_pressure', 'P2', 'model_raw', float('-inf'))
        with self.assertRaisesRegex(ValueError, 'must be finite'):
            archived_pressure_objective(rows, 'model_raw', through_h=2.0)

    def test_rejects_malformed_row_elsewhere_in_history_even_though_it_would_be_filtered_out(self):
        # A1's A11 ("use existing history validation before public API
        # filtering"): a row that this module's own filter would exclude
        # (wrong quantity here) must still be caught by the full-history
        # validate() -- not silently skipped just because it falls outside
        # archived_pressure_objective's own (variant, pore_pressure,
        # SENSORS) filter.
        rows = _synthetic_history()
        rows.append(row(0.0, 'factor_of_safety', 'slope', 'model_raw', float('nan')))
        with self.assertRaisesRegex(ValueError, 'must be finite'):
            archived_pressure_objective(rows, 'model_raw', through_h=2.0)

    def test_rejects_nonfinite_raw_value_before_clipping(self):
        # Caught by reference_history's own full-history validate(), run
        # before any clip -- not a value-specific message, but it must
        # still raise before a nan/-inf value could be clipped away.
        rows = _synthetic_history()
        rows[0] = row(0.0, 'pore_pressure', 'P2', 'model_raw', float('nan'))
        with self.assertRaisesRegex(ValueError, 'must be finite'):
            archived_pressure_objective(rows, 'model_raw', through_h=2.0)

    def test_signed_bias_reported_separately_from_unsigned_rmse(self):
        rows = _synthetic_history()
        pooled = archived_pressure_objective(rows, 'model_raw', through_h=2.0)['pooled']['pore_pressure']
        self.assertIn('bias', pooled)
        self.assertIn('rmse', pooled)
        self.assertGreaterEqual(pooled['rmse'], 0.0)  # rmse is a magnitude
        # This fixture's bias happens to be positive; the field itself can be
        # negative for other histories -- it is not clipped like the model
        # values feeding it.


class SignedPressureDiagnosticTests(unittest.TestCase):
    """301's review: a signed-pressure diagnostic was missing (the clipped
    objective's own bias is not it). These use _synthetic_history's
    existing t=0 negative model value (-2.0 vs observation 1.0) so raw and
    clipped cannot be confused -- clipping floors -2.0 to 0.0 first."""

    def test_raw_diagnostic_differs_from_clipped_objective_on_negative_model_value(self):
        rows = _synthetic_history()
        clipped = archived_pressure_objective(rows, 'model_raw', through_h=2.0)['pooled']['pore_pressure']
        raw = signed_pressure_diagnostic(rows, 'model_raw', through_h=2.0)['pooled']['pore_pressure']
        # Clipped: errors (0-1),(3-2),(5-4) = -1,1,1 -> rmse 1.0 (per sensor, x4 pooled).
        self.assertAlmostEqual(clipped['rmse'], 1.0)
        # Raw (unclipped): errors (-2-1),(3-2),(5-4) = -3,1,1 -> rmse sqrt(11/3).
        self.assertAlmostEqual(raw['rmse'], math.sqrt(11 / 3))
        self.assertNotAlmostEqual(clipped['rmse'], raw['rmse'])
        self.assertNotAlmostEqual(clipped['bias'], raw['bias'])

    def test_rejects_nonfinite_or_nonpositive_through_h(self):
        rows = _synthetic_history()
        for bad in (float('nan'), float('inf'), 0.0, -1.0):
            with self.assertRaisesRegex(ValueError, 'through_h_inclusive'):
                signed_pressure_diagnostic(rows, 'model_raw', through_h=bad)

    def test_rejects_nonfinite_raw_value(self):
        rows = _synthetic_history()
        rows[0] = row(0.0, 'pore_pressure', 'P2', 'model_raw', float('nan'))
        with self.assertRaisesRegex(ValueError, 'must be finite'):
            signed_pressure_diagnostic(rows, 'model_raw', through_h=2.0)

    def test_rejects_when_a_tracked_sensor_is_missing_from_both_sides(self):
        rows = [r for r in _synthetic_history() if r['location_id'] != 'P5']
        with self.assertRaisesRegex(ValueError, "missing sensor.*'P5'"):
            signed_pressure_diagnostic(rows, 'model_raw', through_h=2.0)


# The fake run's 'full_raw' variant is bound to decode_parameters([1.0]*8),
# 'split_raw' to decode_parameters([0.0]*8) -- two clearly distinct
# snapshots, so a mismatched-candidate test cannot pass by accident.
FULL_BOUND_U = [1.0] * 8
SPLIT_BOUND_U = [0.0] * 8


def _write_fake_run(output, *, case_id=A1_CASE, spoil_hash=False, state='completed',
                     variant='full_raw', omit_snapshot=False, spoil_snapshot_hash=False):
    output = Path(output)
    output.mkdir()
    write_history(output / 'history.csv', _synthetic_history(variant=variant))
    snapshot_dir = output / 'source_snapshot'
    snapshot_dir.mkdir()
    snapshot_path = snapshot_dir / 'params_A1.json'
    write_json(snapshot_path, dict(full=decode_parameters(FULL_BOUND_U), split=decode_parameters(SPLIT_BOUND_U)))
    manifest = dict(schema='ohq-slope.reference-history.v1', case_id=case_id, backend='external_a1_fem',
                     state=state, history_sha256=sha256(output / 'history.csv'),
                     source_sha256={'params_A1.json': sha256(snapshot_path)})
    if spoil_hash:
        manifest['history_sha256'] = '0' * 64
    if spoil_snapshot_hash:
        manifest['source_sha256']['params_A1.json'] = '0' * 64
    if omit_snapshot:
        snapshot_path.unlink()
    write_json(output / 'manifest.json', manifest)
    return output


class ArchivedHistoryBackendTests(unittest.TestCase):
    def test_accepts_completed_matching_run(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            backend = ArchivedHistoryBackend(run, 'full_raw')
            result = backend.evaluate(decode_parameters(FULL_BOUND_U), through_h=2.0)
            self.assertEqual(result['status'], 'ok')
            self.assertAlmostEqual(result['pooled_rmse_kPa'], 1.0)
            self.assertIn('raw_signed_pressure_diagnostic', result)
            self.assertAlmostEqual(
                result['raw_signed_pressure_diagnostic']['pooled']['pore_pressure']['rmse'],
                math.sqrt(11 / 3))
            self.assertEqual(backend.snapshot_key, 'full')
            self.assertEqual(backend.snapshot_path, run / 'source_snapshot' / 'params_A1.json')
            self.assertEqual(backend.snapshot_hash, sha256(run / 'source_snapshot' / 'params_A1.json'))

    def test_rejects_case_id_mismatch(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            with self.assertRaisesRegex(ValueError, 'Case id mismatch'):
                ArchivedHistoryBackend(run, 'full_raw', case_id='some_other_case')

    def test_rejects_incomplete_run(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run', state='running')
            with self.assertRaisesRegex(ValueError, 'completed normalized history run'):
                ArchivedHistoryBackend(run, 'full_raw')

    def test_rejects_hash_mismatch(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run', spoil_hash=True)
            with self.assertRaisesRegex(ValueError, 'History hash differs from manifest'):
                ArchivedHistoryBackend(run, 'full_raw')

    def test_rejects_unsupported_variant(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            with self.assertRaisesRegex(ValueError, 'Unsupported archived variant'):
                ArchivedHistoryBackend(run, 'fine_raw')

    def test_rejects_missing_parameter_snapshot(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run', omit_snapshot=True)
            with self.assertRaisesRegex(ValueError, 'Missing bound parameter snapshot'):
                ArchivedHistoryBackend(run, 'full_raw')

    def test_rejects_parameter_snapshot_hash_mismatch(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run', spoil_snapshot_hash=True)
            with self.assertRaisesRegex(ValueError, 'snapshot hash differs from manifest'):
                ArchivedHistoryBackend(run, 'full_raw')

    def test_evaluate_rejects_malformed_parameters(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            backend = ArchivedHistoryBackend(run, 'full_raw')
            with self.assertRaisesRegex(ValueError, 'decode_parameters\\(\\)-shaped'):
                backend.evaluate({'Ks': 1.0}, through_h=2.0)

    def test_evaluate_rejects_truncated_layers_list(self):
        # 301's review: a 1-element layers list was silently accepted
        # because zip() truncates the comparison to it instead of raising.
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            backend = ArchivedHistoryBackend(run, 'full_raw')
            truncated = dict(decode_parameters(FULL_BOUND_U), layers=[1.0])
            with self.assertRaisesRegex(ValueError, 'exactly 3 elements'):
                backend.evaluate(truncated, through_h=2.0)

    def test_rejects_candidate_not_matching_bound_snapshot(self):
        # This is the concrete enforcement Codex's 299 review asked for:
        # a candidate whose decode does not match this (run, variant)'s own
        # params_A1.json snapshot must be refused, not silently scored
        # against the old fixed history as if it were freshly computed.
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')  # 'full_raw' bound to FULL_BOUND_U's decode
            backend = ArchivedHistoryBackend(run, 'full_raw')
            matching = backend.evaluate(decode_parameters(FULL_BOUND_U), through_h=2.0)
            self.assertEqual(matching['status'], 'ok')
            with self.assertRaisesRegex(ValueError, 'do not match this archived run'):
                backend.evaluate(decode_parameters(SPLIT_BOUND_U), through_h=2.0)  # a real, different candidate


class ToyParameterDependentBackendTests(unittest.TestCase):
    """Exercises a backend whose result actually depends on the candidate
    (unlike ArchivedHistoryBackend's fixed replay) and the raised-
    SolverFailure path, as distinct from AlwaysFailingBackend's dict path."""

    def test_result_varies_with_candidate_parameters(self):
        backend = ToyParameterDependentBackend()
        a = backend.evaluate(decode_parameters([0.0] * 8), through_h=10.0)
        b = backend.evaluate(decode_parameters([1.0] * 8), through_h=10.0)
        self.assertNotEqual(a['pooled_rmse_kPa'], b['pooled_rmse_kPa'])

    def test_raises_solver_failure_above_threshold(self):
        backend = ToyParameterDependentBackend(fail_above_Ks=0.01)
        with self.assertRaises(SolverFailure):
            backend.evaluate(decode_parameters([1.0] * 8), through_h=10.0)  # Ks=0.3 > 0.01


class EvaluateCandidateTests(unittest.TestCase):
    def test_ok_backend_loss_is_rmse_plus_penalty(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            backend = ArchivedHistoryBackend(run, 'full_raw')
            u = [1.25, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]  # clips to FULL_BOUND_U's decode; penalty 0.5
            report = evaluate_candidate(u, backend, through_h=2.0)
            self.assertEqual(report['status'], 'ok')
            self.assertAlmostEqual(report['pooled_rmse_kPa'], 1.0)
            self.assertAlmostEqual(report['boundary_penalty'], 0.5)
            self.assertAlmostEqual(report['loss'], 1.5)
            self.assertIsNone(report['solver_failure_loss_used'])

    def test_failing_dict_backend_uses_solver_failure_loss_not_success(self):
        u = [0.5] * 8
        report = evaluate_candidate(u, AlwaysFailingBackend(), through_h=20.0)
        self.assertEqual(report['status'], 'failed')
        self.assertIsNone(report['pooled_rmse_kPa'])
        self.assertAlmostEqual(report['solver_failure_loss_used'], SOLVER_FAILURE_LOSS)
        self.assertAlmostEqual(report['loss'], SOLVER_FAILURE_LOSS + boundary_penalty(u))

    def test_raised_solver_failure_also_uses_solver_failure_loss(self):
        u = [1.0] * 8  # Ks=0.3
        report = evaluate_candidate(u, ToyParameterDependentBackend(fail_above_Ks=0.01), through_h=10.0)
        self.assertEqual(report['status'], 'failed')
        self.assertAlmostEqual(report['loss'], SOLVER_FAILURE_LOSS + boundary_penalty(u))

    def test_config_error_from_backend_is_not_converted_to_failed_loss(self):
        # A provenance/contract violation (not "the solver failed to
        # converge") must propagate, not be silently scored as a failure.
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            backend = ArchivedHistoryBackend(run, 'full_raw')
            with self.assertRaisesRegex(ValueError, 'do not match this archived run'):
                evaluate_candidate(SPLIT_BOUND_U, backend, through_h=2.0)

    def test_rejects_backend_reporting_nonfinite_rmse(self):
        class BrokenBackend:
            def evaluate(self, parameters, through_h):
                return dict(status='ok', pooled_rmse_kPa=float('nan'))
        with self.assertRaisesRegex(ValueError, 'non-finite or negative RMSE'):
            evaluate_candidate([0.5] * 8, BrokenBackend(), through_h=10.0)


class DeclaredProvenanceTests(unittest.TestCase):
    """301's review: run_task read a config's optional parameter_provenance/
    candidate_parameters declarations and silently ignored them even when
    contradictory (an all-zero hash + wrong variant, and Ks=99, both passed
    through unexamined). Neither field is required, but a present one is
    now verified against the actual bound snapshot / actual decode."""

    def _config(self, run, **extra):
        return dict(case_id=A1_CASE, run=str(run), model_variant='full_raw',
                     through_h_inclusive=2.0, candidate_u=FULL_BOUND_U, **extra)

    def test_report_always_exports_actual_parameter_snapshot(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            report = run_task(self._config(run))  # no declaration at all
            snap = report['parameter_snapshot']
            self.assertEqual(snap['source_file'], 'params_A1.json')
            self.assertEqual(snap['variant'], 'full')
            self.assertEqual(snap['sha256'], sha256(run / 'source_snapshot' / 'params_A1.json'))
            self.assertEqual(snap['path'], str(run / 'source_snapshot' / 'params_A1.json'))

    def test_accepts_correct_declared_provenance_and_candidate_parameters(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            actual_hash = sha256(run / 'source_snapshot' / 'params_A1.json')
            config = self._config(run,
                parameter_provenance=dict(source_file='params_A1.json', sha256=actual_hash, variant='full'),
                candidate_parameters=decode_parameters(FULL_BOUND_U))
            report = run_task(config)
            self.assertEqual(report['status'], 'ok')

    def test_rejects_declared_provenance_with_wrong_hash_and_variant(self):
        # The exact probe 301 found silently accepted: all-zero hash, wrong variant.
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            config = self._config(run,
                parameter_provenance=dict(source_file='params_A1.json', sha256='0' * 64, variant='split'))
            with self.assertRaisesRegex(ValueError, 'does not match the actual bound snapshot'):
                run_task(config)

    def test_rejects_declared_candidate_parameters_with_wrong_value(self):
        # The exact probe 301 found silently accepted: candidate_parameters.Ks=99.
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            bogus = dict(decode_parameters(FULL_BOUND_U), Ks=99.0)
            config = self._config(run, candidate_parameters=bogus)
            with self.assertRaisesRegex(ValueError, 'does not match what candidate_u actually decodes to'):
                run_task(config)

    def test_rejects_declared_provenance_path_as_unsupported(self):
        # 301/A11: a declared `path` (a machine-specific absolute
        # filesystem path) must be validated/guarded or explicitly
        # unsupported -- this module takes the latter, rather than
        # silently ignoring a key it does not know how to verify.
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            config = self._config(run, parameter_provenance=dict(path='/some/other/machine/params_A1.json'))
            with self.assertRaisesRegex(ValueError, 'unsupported field'):
                run_task(config)

    def test_rejects_declared_candidate_parameters_with_truncated_layers(self):
        with TemporaryDirectory() as tmp:
            run = _write_fake_run(Path(tmp) / 'run')
            truncated = dict(decode_parameters(FULL_BOUND_U), layers=[1.0])
            config = self._config(run, candidate_parameters=truncated)
            with self.assertRaisesRegex(ValueError, 'exactly 3 elements'):
                run_task(config)


@unittest.skipUnless(REAL_RUN.is_dir(), 'Real a1_wrapped archived history not present on this machine.')
class RealArchivedHistoryReproductionTests(unittest.TestCase):
    """Reproduces Codex's own 296 review oracles against the real, delivered
    xu2022_a1_rainfall archived history -- not a new solve, not a new fit."""

    def test_matches_296_full_26h_and_split_20h_loss_oracles(self):
        for fname, variant, tend in [('298_proposed_full_26h_audit.json', 'full_raw', 26),
                                      ('298_proposed_split_20h_audit.json', 'split_raw', 20)]:
            audit = json.loads((REVIEW_296 / fname).read_text())
            backend = ArchivedHistoryBackend(REAL_RUN, variant)
            report = evaluate_candidate(audit['candidate_u'], backend, through_h=tend)
            self.assertAlmostEqual(report['pooled_rmse_kPa'], audit['expected_pooled_rmse'], places=9)
            expected = audit['candidate_parameters']
            for key in ('Ks', 'Ka', 'por', 'psi0', 'hp'):
                self.assertAlmostEqual(report['parameters'][key], expected[key], places=9)
            for computed, want in zip(report['parameters']['layers'], expected['layers']):
                self.assertAlmostEqual(computed, want, places=9)

    def test_rejects_a_real_but_wrong_candidate_against_the_real_run(self):
        # The split snapshot's own candidate_u does not match the full_raw
        # variant's bound ('full') snapshot -- a genuine mismatch, not a
        # contrived one, caught the same way as the synthetic-fixture test.
        split_audit = json.loads((REVIEW_296 / '298_proposed_split_20h_audit.json').read_text())
        backend = ArchivedHistoryBackend(REAL_RUN, 'full_raw')
        with self.assertRaisesRegex(ValueError, 'do not match this archived run'):
            backend.evaluate(decode_parameters(split_audit['candidate_u']), through_h=26)

    def test_rejects_the_1e8_u_perturbation_301_found_silently_accepted(self):
        # Progress/301_Codex_A1_Adapter_Final_Review_2026-12-29's own probe
        # against this exact real run: candidate_u[0] += 1e-8 was accepted
        # by the old rel_tol=1e-6/abs_tol=1e-9 policy and returned the
        # IDENTICAL old loss, as if freshly computed for a different
        # candidate. Must now be refused.
        audit = json.loads((REVIEW_296 / '298_proposed_full_26h_audit.json').read_text())
        u = list(audit['candidate_u'])
        perturbed = [u[0] + 1e-8] + u[1:]
        backend = ArchivedHistoryBackend(REAL_RUN, 'full_raw')
        matching = backend.evaluate(decode_parameters(u), through_h=26)
        self.assertEqual(matching['status'], 'ok')
        with self.assertRaisesRegex(ValueError, 'do not match this archived run'):
            backend.evaluate(decode_parameters(perturbed), through_h=26)

    def test_matches_301_raw_signed_pressure_diagnostic_oracles(self):
        # Progress/301's own independently computed raw/unclipped oracles,
        # against the same real history/windows as the 296 clipped-loss
        # oracles: full_raw/26h 12.91431439684557 kPa, split_raw/20h
        # 13.645757310555293 kPa -- both far above the clipped source RMSE,
        # confirming the clip (not this diagnostic) is what the loss scores.
        rows = read_history(REAL_RUN / 'history.csv')
        full = signed_pressure_diagnostic(rows, 'full_raw', through_h=26)
        self.assertAlmostEqual(full['pooled']['pore_pressure']['rmse'], 12.91431439684557, places=9)
        split = signed_pressure_diagnostic(rows, 'split_raw', through_h=20)
        self.assertAlmostEqual(split['pooled']['pore_pressure']['rmse'], 13.645757310555293, places=9)

    def test_run_task_cli_contract_and_output_overwrite_guard(self):
        audit = json.loads((REVIEW_296 / '298_proposed_full_26h_audit.json').read_text())
        config = dict(case_id=A1_CASE, run=str(REAL_RUN), model_variant='full_raw',
                       through_h_inclusive=26, candidate_u=audit['candidate_u'])
        report = run_task(config)
        self.assertEqual(report['case_id'], A1_CASE)
        self.assertEqual(report['mode'], 'archived_history_audit_not_candidate_simulation')
        self.assertAlmostEqual(report['pooled_rmse_kPa'], audit['expected_pooled_rmse'], places=9)
        self.assertEqual(report['history_sha256'], sha256(REAL_RUN / 'history.csv'))
        self.assertEqual(report['parameter_snapshot']['variant'], 'full')
        self.assertEqual(report['parameter_snapshot']['sha256'],
                          sha256(REAL_RUN / 'source_snapshot' / 'params_A1.json'))
        self.assertIn('raw_signed_pressure_diagnostic', report)
        self.assertAlmostEqual(
            report['raw_signed_pressure_diagnostic']['pooled']['pore_pressure']['rmse'],
            12.91431439684557, places=9)

    def test_cli_writes_report_then_cleanly_refuses_to_overwrite(self):
        audit = json.loads((REVIEW_296 / '298_proposed_split_20h_audit.json').read_text())
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / 'task.json'
            config_path.write_text(json.dumps(dict(
                case_id=A1_CASE, run=str(REAL_RUN), model_variant='split_raw',
                through_h_inclusive=20, candidate_u=audit['candidate_u'])))
            output = Path(tmp) / 'out'
            main(['--config', str(config_path), '--output', str(output)])
            written = json.loads((output / 'report.json').read_text())
            self.assertAlmostEqual(written['pooled_rmse_kPa'], audit['expected_pooled_rmse'], places=9)
            # A second run at the same --output must fail cleanly (a bug caught
            # here: mkdir was previously called outside the try/except, so a
            # pre-existing output directory raised an uncaught traceback
            # instead of parser.exit(1, ...)), and must not touch report.json.
            before = (output / 'report.json').read_bytes()
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(output)])
            self.assertEqual((output / 'report.json').read_bytes(), before)

    def test_cli_rejects_output_inside_run_folder(self):
        audit = json.loads((REVIEW_296 / '298_proposed_full_26h_audit.json').read_text())
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / 'task.json'
            config_path.write_text(json.dumps(dict(
                case_id=A1_CASE, run=str(REAL_RUN), model_variant='full_raw',
                through_h_inclusive=26, candidate_u=audit['candidate_u'])))
            nested_output = REAL_RUN / 'nested_output_for_test'
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(nested_output)])
            self.assertFalse(nested_output.exists())

    def test_cli_rejects_output_equal_to_or_nested_under_the_config_file(self):
        # 301's review: only run_dir was protected; the --config file
        # itself (a declared input) was not. A sibling of --config under a
        # shared directory is fine (the existing tests already rely on
        # that layout); what must be refused is --output colliding with
        # the --config path itself.
        audit = json.loads((REVIEW_296 / '298_proposed_full_26h_audit.json').read_text())
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / 'task.json'
            config_path.write_text(json.dumps(dict(
                case_id=A1_CASE, run=str(REAL_RUN), model_variant='full_raw',
                through_h_inclusive=26, candidate_u=audit['candidate_u'])))
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(config_path)])
            nested_under_config_file = config_path / 'nested_output_for_test'
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(nested_under_config_file)])
            self.assertFalse(nested_under_config_file.exists())

    def test_does_not_mutate_source_history_or_manifest(self):
        before_history = (REAL_RUN / 'history.csv').read_bytes()
        before_manifest = (REAL_RUN / 'manifest.json').read_bytes()
        audit = json.loads((REVIEW_296 / '298_proposed_split_20h_audit.json').read_text())
        backend = ArchivedHistoryBackend(REAL_RUN, 'split_raw')
        evaluate_candidate(audit['candidate_u'], backend, through_h=20)
        self.assertEqual((REAL_RUN / 'history.csv').read_bytes(), before_history)
        self.assertEqual((REAL_RUN / 'manifest.json').read_bytes(), before_manifest)


if __name__ == '__main__':
    unittest.main()
