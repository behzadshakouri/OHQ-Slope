import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from validation.a1_calibration_objective import (SOLVER_FAILURE_LOSS, AlwaysFailingBackend,
    ArchivedHistoryBackend, SolverFailure, ToyParameterDependentBackend, archived_pressure_objective,
    boundary_penalty, decode_parameters, evaluate_candidate, main, parameters_match, run_task)
from validation.external_cases import A1_CASE
from validation.reference_history import row, sha256, write_history, write_json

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
        a = decode_parameters([0.5] * 8)
        b = dict(a, Ks=a['Ks'] * (1 + 1e-12))  # last-bit-scale rounding
        self.assertTrue(parameters_match(a, b))
        c = decode_parameters([0.6] * 8)  # a genuinely different candidate
        self.assertFalse(parameters_match(a, c))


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

    def test_rejects_nonfinite_raw_value_before_clipping(self):
        rows = _synthetic_history()
        rows[0] = row(0.0, 'pore_pressure', 'P2', 'model_raw', float('nan'))
        with self.assertRaisesRegex(ValueError, 'Non-finite archived pressure value'):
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

    def test_run_task_cli_contract_and_output_overwrite_guard(self):
        audit = json.loads((REVIEW_296 / '298_proposed_full_26h_audit.json').read_text())
        config = dict(case_id=A1_CASE, run=str(REAL_RUN), model_variant='full_raw',
                       through_h_inclusive=26, candidate_u=audit['candidate_u'])
        report = run_task(config)
        self.assertEqual(report['case_id'], A1_CASE)
        self.assertEqual(report['mode'], 'archived_history_audit_not_candidate_simulation')
        self.assertAlmostEqual(report['pooled_rmse_kPa'], audit['expected_pooled_rmse'], places=9)
        self.assertEqual(report['history_sha256'], sha256(REAL_RUN / 'history.csv'))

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
