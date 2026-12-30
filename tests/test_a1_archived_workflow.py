import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import openpyxl
from docx import Document

from validation.a1_archived_workflow import (CALIBRATION_STAGE_NAMES, EXPECTED_CRITERIA_COUNT,
    EXPECTED_FS_PERIODS, EXPECTED_HYDROLOGY_SENSORS, _run_stage, _scientific_summary,
    validate_config, build_and_save_report, main, run_workflow)
from validation.external_cases import A1_CASE
from validation.reference_history import SCHEMA, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
CALIBRATION_CONFIG_DIR = DROPBOX_ROOT / 'Progress/300_Worker_297_298_Mesh_Guards_and_A1_Calibration_Adapter_2026-12-29'
ANALYTICAL_CSV_PATH = (DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/A1_validated_code/'
                       'A1_validated_code/Fig15_A1_analytical.csv')


def _make_run(folder, case_id=A1_CASE, rows=(), backend='test'):
    folder = Path(folder)
    folder.mkdir(parents=True)
    write_history(folder/'history.csv', list(rows))
    write_json(folder/'manifest.json', dict(schema=SCHEMA, case_id=case_id, backend=backend,
               state='completed', history_sha256=sha256(folder/'history.csv')))
    return folder


_FIXTURE_ROWS = [row(0, 'pore_pressure', 'P4', 'observations', 1.0), row(1, 'pore_pressure', 'P4', 'observations', 1.0)]


def _workflow_config(run_dir):
    return dict(case_id=A1_CASE, run=str(run_dir),
                calibration_stages=dict(full_26h=dict(model_variant='full_raw', through_h_inclusive=26,
                                                        candidate_u=[0.5]*8),
                                         split_20h=dict(model_variant='split_raw', through_h_inclusive=20,
                                                         candidate_u=[0.5]*8)))


def _fake_report(cfg, run_dir):
    """Minimal fields every branch of _scientific_summary might read, so a
    single fake run_task can stand in for any of the three stage kinds."""
    return dict(case_id=cfg['case_id'], history_sha256=sha256(Path(run_dir)/'history.csv'),
                status='ok', pooled_rmse_kPa=0.1, loss=0.1, protocol=dict(by_sensor={}, by_period={}))


def _ok(stage, report):
    return dict(stage=stage, status='ok', report=report, error=None)


def _failed(stage, error='ValueError: boom'):
    return dict(stage=stage, status='stage_failed', report=None, error=error)


def _full_hydrology_stage(overrides=None):
    """Every expected sensor/tag present and True, unless overridden --
    sparse fixtures (missing sensors) are deliberately NOT "complete"."""
    by_sensor = {s: dict(source_pass_fit=True, source_pass_held_out=True) for s in EXPECTED_HYDROLOGY_SENSORS}
    for sensor, entry in (overrides or {}).items():
        by_sensor[sensor].update(entry)
    return _ok('hydrology_protocol', dict(protocol=dict(by_sensor=by_sensor)))


def _full_fs_stage(overrides=None):
    by_period = {p: dict(passed=True) for p in EXPECTED_FS_PERIODS}
    for period, entry in (overrides or {}).items():
        by_period[period].update(entry)
    return _ok('fs_protocol', dict(protocol=dict(by_period=by_period)))


class RunStageTests(unittest.TestCase):
    def test_ok_call_is_recorded_as_ok(self):
        out = _run_stage('x', lambda cfg: {'value': cfg['n']}, {'n': 3})
        self.assertEqual(out, dict(stage='x', status='ok', report={'value': 3}, error=None))

    def test_domain_error_is_recorded_not_raised(self):
        def boom(cfg):
            raise ValueError('bad input')
        out = _run_stage('x', boom, {})
        self.assertEqual(out['status'], 'stage_failed')
        self.assertIsNone(out['report'])
        self.assertIn('bad input', out['error'])

    def test_key_and_os_errors_are_also_recorded(self):
        for exc in (KeyError('missing'), OSError('no file')):
            def boom(cfg, exc=exc):
                raise exc
            out = _run_stage('x', boom, {})
            self.assertEqual(out['status'], 'stage_failed')

    def test_an_unexpected_bug_is_not_hidden_as_a_stage_failure(self):
        def boom(cfg):
            raise TypeError('a real bug, not a domain failure')
        with self.assertRaises(TypeError):
            _run_stage('x', boom, {})


class ScientificSummaryTests(unittest.TestCase):
    def test_all_pass_gives_a_clean_overall_pass(self):
        """Codex 312: a sparse fixture (one sensor, one period) must NOT
        read as full coverage -- this now needs every expected slot."""
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _full_hydrology_stage(), _full_fs_stage(),
        ]
        summary = _scientific_summary(stages)
        self.assertEqual(summary['known_failing_source_criteria'], [])
        self.assertEqual(summary['undefined_source_criteria'], [])
        self.assertEqual(summary['coverage_gaps'], [])
        self.assertEqual(summary['criteria_evaluated_count'], EXPECTED_CRITERIA_COUNT)
        self.assertIs(summary['all_known_source_criteria_pass'], True)

    def test_a_retained_failure_is_never_hidden_as_an_overall_pass(self):
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _full_hydrology_stage({'P2': dict(source_pass_held_out=False)}),
            _full_fs_stage({'blind_20_26': dict(passed=False)}),
        ]
        summary = _scientific_summary(stages)
        self.assertIn('hydrology_protocol.P2.held_out', summary['known_failing_source_criteria'])
        self.assertIn('fs_protocol.blind_20_26.passed', summary['known_failing_source_criteria'])
        self.assertIs(summary['all_known_source_criteria_pass'], False)

    def test_a_failure_stays_false_even_with_an_unrelated_coverage_gap(self):
        """A known failure must win over "incomplete" -- it is surfaced as
        False, never softened to None just because something ELSE is
        also missing."""
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _full_hydrology_stage({'P2': dict(source_pass_held_out=False)}),
            _ok('fs_protocol', dict(protocol=dict(by_period={}))),  # fs stage ok but nothing evaluated
        ]
        summary = _scientific_summary(stages)
        self.assertIn('fs_protocol: missing period(s)', ' '.join(summary['coverage_gaps']))
        self.assertIs(summary['all_known_source_criteria_pass'], False)

    def test_an_undefined_criterion_is_reported_separately_from_a_failure(self):
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor={}))),
            _ok('fs_protocol', dict(protocol=dict(by_period={'cal_0_20': dict(passed=None)}))),
        ]
        summary = _scientific_summary(stages)
        self.assertEqual(summary['known_failing_source_criteria'], [])
        self.assertEqual(summary['undefined_source_criteria'], ['fs_protocol.cal_0_20.passed'])
        self.assertIsNone(summary['all_known_source_criteria_pass'])

    def test_sparse_coverage_with_nothing_failing_is_incomplete_not_a_pass(self):
        """Codex 312's exact probe: hydrology empty, FS only one (passing)
        period -- criteria_evaluated_count=1>0 must NOT read as a pass."""
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.0, loss=0.0)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.0, loss=0.0)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor={}))),
            _ok('fs_protocol', dict(protocol=dict(by_period={'fit_0_26': dict(passed=True)}))),
        ]
        summary = _scientific_summary(stages)
        self.assertTrue(summary['all_stages_completed'])
        self.assertEqual(summary['criteria_evaluated_count'], 1)
        self.assertEqual(summary['known_failing_source_criteria'], [])
        self.assertIsNone(summary['all_known_source_criteria_pass'])
        self.assertTrue(summary['coverage_gaps'])

    def test_a_missing_tag_on_an_otherwise_present_sensor_is_a_coverage_gap(self):
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor={
                **{s: dict(source_pass_fit=True, source_pass_held_out=True)
                   for s in EXPECTED_HYDROLOGY_SENSORS if s != 'P2'},
                'P2': dict(source_pass_fit=True)}))),  # held_out missing entirely
            _full_fs_stage(),
        ]
        summary = _scientific_summary(stages)
        self.assertIn('hydrology_protocol.P2.source_pass_held_out: missing', summary['coverage_gaps'])
        self.assertIsNone(summary['all_known_source_criteria_pass'])

    def test_a_returned_backend_failure_is_recorded_as_stage_failed_keeping_its_diagnostic(self):
        """Codex 312: a stage that returns NORMALLY (no exception) but with
        its own report['status']!='ok' must still read as stage_failed,
        not ok -- via _run_stage, exercised end to end here."""
        def backend_failed(cfg):
            return dict(status='failed', pooled_rmse_kPa=None, loss=20.0, detail='SolverFailure: did not converge')
        stage = _run_stage('calibration_objective_full_26h', backend_failed, {})
        self.assertEqual(stage['status'], 'stage_failed')
        self.assertIn('SolverFailure', stage['error'])
        stages = [stage, _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
                  _full_hydrology_stage(), _full_fs_stage()]
        summary = _scientific_summary(stages)
        self.assertEqual(summary['calibration_objective']['full_26h'],
                          dict(status='stage_failed', loss=20.0, detail='SolverFailure: did not converge'))
        self.assertFalse(summary['all_stages_completed'])
        self.assertIsNone(summary['all_known_source_criteria_pass'])

    def test_a_failed_calibration_stage_is_recorded_not_given_a_number(self):
        stages = [
            _failed('calibration_objective_full_26h'),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor={}))),
            _ok('fs_protocol', dict(protocol=dict(by_period={}))),
        ]
        summary = _scientific_summary(stages)
        self.assertEqual(summary['calibration_objective']['full_26h'], dict(status='stage_failed'))
        self.assertEqual(summary['calibration_objective']['split_20h']['pooled_rmse_kPa'], 0.2)

    def test_every_stage_failing_is_incomplete_never_a_fabricated_pass(self):
        """Codex 310: previously an empty failing/undefined pair from four
        stage_failed stages (nothing to check) read as all_known_source_
        criteria_pass=True. Must now be None (incomplete/unknown)."""
        stages = [_failed('calibration_objective_full_26h'), _failed('calibration_objective_split_20h'),
                  _failed('hydrology_protocol'), _failed('fs_protocol')]
        summary = _scientific_summary(stages)
        self.assertFalse(summary['all_stages_completed'])
        self.assertEqual(summary['criteria_evaluated_count'], 0)
        self.assertIsNone(summary['all_known_source_criteria_pass'])
        self.assertEqual(summary['known_failing_source_criteria'], [])
        self.assertEqual(summary['undefined_source_criteria'], [])

    def test_one_failed_required_stage_makes_the_overall_pass_unknown_not_true(self):
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _failed('hydrology_protocol'),
            _ok('fs_protocol', dict(protocol=dict(by_period={'fit_0_26': dict(passed=True)}))),
        ]
        summary = _scientific_summary(stages)
        self.assertFalse(summary['all_stages_completed'])
        self.assertIsNone(summary['all_known_source_criteria_pass'])

    def test_all_stages_ok_but_zero_criteria_evaluated_is_also_unknown_not_true(self):
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor={}))),
            _ok('fs_protocol', dict(protocol=dict(by_period={}))),
        ]
        summary = _scientific_summary(stages)
        self.assertTrue(summary['all_stages_completed'])
        self.assertEqual(summary['criteria_evaluated_count'], 0)
        self.assertIsNone(summary['all_known_source_criteria_pass'])

    def test_pooled_fit_residual_normality_is_none_without_that_key_never_a_crash(self):
        # _full_hydrology_stage's own fixture (used by nearly every test in
        # this file) carries no pooled_fit_residual_normality key at all --
        # confirms .get() degrades to None rather than raising KeyError,
        # the same legacy-safety pattern paper_analytical_0_26 itself uses.
        summary = _scientific_summary([
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _full_hydrology_stage(), _full_fs_stage(),
        ])
        self.assertIsNone(summary['pooled_fit_residual_normality'])

    def test_pooled_fit_residual_normality_passes_through_unchanged_when_present(self):
        diagnostic = dict(n=420, mean=-0.142, sd=0.865, shapiro_p=1.79e-22)
        by_sensor = {s: dict(source_pass_fit=True, source_pass_held_out=True) for s in EXPECTED_HYDROLOGY_SENSORS}
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor=by_sensor,
                                                           pooled_fit_residual_normality=diagnostic))),
            _full_fs_stage(),
        ]
        summary = _scientific_summary(stages)
        self.assertEqual(summary['pooled_fit_residual_normality'], diagnostic)
        # Never tracked as a criterion -- a pathologically non-normal value
        # here must not affect the baseline pass/fail in any way.
        self.assertIs(summary['all_known_source_criteria_pass'], True)

    def test_pooled_fit_residual_normality_is_none_when_hydrology_stage_fails(self):
        summary = _scientific_summary([
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _failed('hydrology_protocol'), _full_fs_stage(),
        ])
        self.assertIsNone(summary['pooled_fit_residual_normality'])


class PaperAnalyticalSummaryTests(unittest.TestCase):
    """Codex 342/346: paper_analytical_0_26 must be its own always-visible
    field, and the existing 12-criterion baseline must be completely
    unaffected whether or not it is configured/enabled/failing."""

    def _fs_stage_with(self, paper_analytical_0_26):
        by_period = {p: dict(passed=True) for p in EXPECTED_FS_PERIODS}
        return _ok('fs_protocol', dict(protocol=dict(by_period=by_period,
                                                        paper_analytical_0_26=paper_analytical_0_26)))

    def _base_stages(self, fs_stage):
        return [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _full_hydrology_stage(), fs_stage,
        ]

    def test_disabled_by_default_matches_the_pre_existing_fixture_shape(self):
        # _full_fs_stage's protocol carries no paper_analytical_0_26 key at
        # all (the pre-existing fixture, unchanged) -- confirms .get()
        # degrades to the disabled default rather than raising KeyError.
        summary = _scientific_summary(self._base_stages(_full_fs_stage()))
        self.assertEqual(summary['paper_analytical_0_26'], dict(enabled=False))

    def test_not_configured_leaves_the_12_criterion_baseline_untouched(self):
        summary = _scientific_summary(self._base_stages(self._fs_stage_with(None)))
        self.assertEqual(summary['paper_analytical_0_26'], dict(enabled=False))
        self.assertEqual(summary['criteria_evaluated_count'], EXPECTED_CRITERIA_COUNT)
        self.assertIs(summary['all_known_source_criteria_pass'], True)
        # Codex 358: with nothing enabled, the overall aggregate must exactly
        # mirror the baseline -- never its own independent opinion.
        self.assertIs(summary['overall_pass_including_enabled_supplement'], True)

    def test_configured_and_passing_is_surfaced_without_changing_the_baseline_count(self):
        pa = dict(passed=True, n=91, rmse=0.01, max_rel_pct=1.0, source_sha256='a'*64, source_path='/x/fig15.csv')
        summary = _scientific_summary(self._base_stages(self._fs_stage_with(pa)))
        self.assertEqual(summary['paper_analytical_0_26'],
                          dict(enabled=True, passed=True, n=91, rmse=0.01, max_rel_pct=1.0,
                               source_sha256='a'*64, source_path='/x/fig15.csv'))
        # Still exactly EXPECTED_CRITERIA_COUNT (12), not 13 -- never folded
        # into the aggregate's own denominator.
        self.assertEqual(summary['criteria_evaluated_count'], EXPECTED_CRITERIA_COUNT)
        self.assertIs(summary['all_known_source_criteria_pass'], True)
        self.assertIs(summary['overall_pass_including_enabled_supplement'], True)

    def test_configured_and_failing_is_surfaced_as_its_own_explicit_failure(self):
        pa = dict(passed=False, n=91, rmse=0.487, max_rel_pct=57.71, source_sha256='b'*64,
                  source_path='/x/fig15.csv')
        summary = _scientific_summary(self._base_stages(self._fs_stage_with(pa)))
        self.assertEqual(summary['paper_analytical_0_26']['enabled'], True)
        self.assertIs(summary['paper_analytical_0_26']['passed'], False)
        self.assertAlmostEqual(summary['paper_analytical_0_26']['max_rel_pct'], 57.71)
        # Deliberately NOT in known_failing_source_criteria and does NOT flip
        # all_known_source_criteria_pass -- it is reported as ITS OWN
        # separate, always-visible failure instead of being merged into, or
        # hidden behind, the 12-criterion aggregate (see this module's own
        # docstring for why). A caller must read paper_analytical_0_26
        # itself, never rely on all_known_source_criteria_pass alone, to
        # learn whether a configured supplement failed.
        self.assertNotIn('paper_analytical_0_26', ' '.join(summary['known_failing_source_criteria']))
        self.assertIs(summary['all_known_source_criteria_pass'], True)
        # Codex 358's named scenario: baseline 12/12 True, enabled supplement
        # False -- the baseline figure alone must never be read as the whole
        # story; this separate aggregate is the one bottom-line answer.
        self.assertIs(summary['overall_pass_including_enabled_supplement'], False)

    def test_fs_stage_failure_leaves_paper_analytical_disabled_not_crashed(self):
        summary = _scientific_summary(self._base_stages(_failed('fs_protocol')))
        self.assertEqual(summary['paper_analytical_0_26'], dict(enabled=False))
        self.assertIsNone(summary['overall_pass_including_enabled_supplement'])

    def test_requested_supplement_survives_a_failed_fs_stage(self):
        """Codex 358's other named scenario: analytical_csv was configured,
        but fs_protocol's stage itself failed before it could be scored --
        enabled must stay True (requested-but-unevaluated), never silently
        read the same as "never configured" just because there is no report
        to pull passed/n/rmse back from."""
        summary = _scientific_summary(self._base_stages(_failed('fs_protocol')), analytical_requested=True)
        self.assertEqual(summary['paper_analytical_0_26'],
                          dict(enabled=True, passed=None, n=None, rmse=None, max_rel_pct=None,
                               source_sha256=None, source_path=None))
        # Stage didn't run, so the 12-criterion baseline is also incomplete --
        # both halves are genuinely unknown, so the aggregate must be None,
        # never a fabricated pass or fail on either side.
        self.assertIsNone(summary['all_known_source_criteria_pass'])
        self.assertIsNone(summary['overall_pass_including_enabled_supplement'])


class RunWorkflowTests(unittest.TestCase):
    def test_all_four_stages_share_the_same_run_and_case_id(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            seen = {}

            def spy(name):
                def fn(cfg):
                    seen[name] = cfg
                    return _fake_report(cfg, run_dir)
                return fn

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=spy('calib')), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=spy('hydro')), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=spy('fsprot')):
                run_workflow(_workflow_config(run_dir))
            self.assertEqual(seen['hydro']['run'], str(run_dir.resolve()))
            self.assertEqual(seen['fsprot']['run'], str(run_dir.resolve()))
            self.assertEqual({seen['hydro']['case_id'], seen['fsprot']['case_id'], seen['calib']['case_id']},
                              {A1_CASE})

    def test_a_stage_failure_is_recorded_and_the_other_stages_still_run(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)

            def ok(cfg):
                return _fake_report(cfg, run_dir)

            def boom(cfg):
                raise ValueError('hydrology stage domain failure')

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=boom), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok):
                report = run_workflow(_workflow_config(run_dir))
            self.assertEqual(report['software_stage_status']['hydrology_protocol']['status'], 'stage_failed')
            self.assertIn('domain failure', report['software_stage_status']['hydrology_protocol']['error'])
            self.assertEqual(report['software_stage_status']['fs_protocol']['status'], 'ok')
            self.assertIsNone(report['stage_reports']['hydrology_protocol'])

    def test_a_stage_reporting_a_different_history_hash_is_an_internal_consistency_failure(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)

            def ok(cfg):
                return dict(case_id=cfg['case_id'], history_sha256=sha256(run_dir/'history.csv'))

            def wrong_hash(cfg):
                return dict(case_id=cfg['case_id'], history_sha256='0'*64)

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=wrong_hash), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok):
                with self.assertRaisesRegex(ValueError, 'Internal consistency failure'):
                    run_workflow(_workflow_config(run_dir))

    def test_rejects_a_case_id_mismatch_before_running_any_stage(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', case_id='other_case', rows=_FIXTURE_ROWS)
            with self.assertRaisesRegex(ValueError, 'Case id mismatch'):
                run_workflow(_workflow_config(run_dir))


class ConfigValidationTests(unittest.TestCase):
    """Codex 310: a seismic_load (or any other unsupported) config key must
    be rejected, never silently ignored; a named calibration stage must be
    rejected if it does not carry its own fixed model_variant/window
    binding -- so full_26h cannot be handed the split_20h spec under its
    name (or vice versa)."""

    def test_unsupported_root_key_is_rejected(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = dict(_workflow_config(run_dir), seismic_load=dict(enabled=True, kh=0.1))
            with self.assertRaisesRegex(ValueError, 'seismic_load'):
                validate_config(config)
            with self.assertRaisesRegex(ValueError, 'seismic_load'):
                run_workflow(config)

    def test_unsupported_nested_calibration_key_is_rejected(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)
            config['calibration_stages']['full_26h']['solver_override'] = 'native'
            with self.assertRaisesRegex(ValueError, 'solver_override'):
                run_workflow(config)

    def test_missing_or_extra_calibration_stage_name_is_rejected(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)
            del config['calibration_stages']['split_20h']
            with self.assertRaisesRegex(ValueError, 'calibration_stages must declare exactly'):
                run_workflow(config)

    def test_analytical_csv_is_an_accepted_optional_root_key(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = dict(_workflow_config(run_dir), analytical_csv='/some/fig15.csv')
            validate_config(config)  # must not raise

    def test_analytical_csv_expected_sha256_is_an_accepted_optional_root_key_when_paired_with_analytical_csv(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = dict(_workflow_config(run_dir), analytical_csv='/some/path.csv',
                           analytical_csv_expected_sha256='a'*64)
            validate_config(config)  # must not raise

    def test_analytical_csv_expected_sha256_alone_with_no_analytical_csv_is_rejected(self):
        # Codex's A40/370 review: previously accepted here (and then
        # silently dropped at execution, since nothing had a path to check
        # it against) -- a pin with nothing to pin is now rejected at this
        # same structural, side-effect-free layer, so an invalid config is
        # never reported available/queued or silently treated as disabled.
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = dict(_workflow_config(run_dir), analytical_csv_expected_sha256='a'*64)
            with self.assertRaisesRegex(ValueError, 'requires analytical_csv'):
                validate_config(config)

    def test_full_26h_cannot_be_given_the_split_20h_spec(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)
            config['calibration_stages']['full_26h'] = dict(config['calibration_stages']['split_20h'])
            with self.assertRaisesRegex(ValueError, r"full_26h.*full_raw"):
                run_workflow(config)

    def test_split_20h_cannot_be_given_the_full_26h_spec(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)
            config['calibration_stages']['split_20h'] = dict(config['calibration_stages']['full_26h'])
            with self.assertRaisesRegex(ValueError, r"split_20h.*split_raw"):
                run_workflow(config)

    def test_xlsx_is_an_accepted_optional_root_key(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            validate_config(dict(_workflow_config(run_dir), xlsx=True))  # must not raise
            validate_config(dict(_workflow_config(run_dir), xlsx=False))  # must not raise
            validate_config(_workflow_config(run_dir))  # absent entirely: must not raise

    def test_xlsx_must_be_an_exact_bool_not_merely_truthy_or_falsy(self):
        # Codex's 386 review: a bare `if xlsx` on an unvalidated value
        # would accept the STRING 'false' (truthy!) as a request to
        # export, and an empty list/dict as a silent no-export -- every
        # one of these must be rejected here, before any stage runs.
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            for bad in ('false', 0, 1, [], {}, 'true', None):
                config = dict(_workflow_config(run_dir), xlsx=bad)
                with self.assertRaisesRegex(ValueError, 'xlsx must be a plain boolean', msg=repr(bad)):
                    validate_config(config)
                with self.assertRaisesRegex(ValueError, 'xlsx must be a plain boolean', msg=repr(bad)):
                    run_workflow(config)

    def test_docx_is_an_accepted_optional_root_key(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            validate_config(dict(_workflow_config(run_dir), docx=True))  # must not raise
            validate_config(dict(_workflow_config(run_dir), docx=False))  # must not raise
            validate_config(_workflow_config(run_dir))  # absent entirely: must not raise

    def test_docx_must_be_an_exact_bool_not_merely_truthy_or_falsy(self):
        # Same bool-strictness bug class as xlsx (Codex's 386 review), closed here
        # for docx before it was ever given its own opt-in.
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            for bad in ('false', 0, 1, [], {}, 'true', None):
                config = dict(_workflow_config(run_dir), docx=bad)
                with self.assertRaisesRegex(ValueError, 'docx must be a plain boolean', msg=repr(bad)):
                    validate_config(config)
                with self.assertRaisesRegex(ValueError, 'docx must be a plain boolean', msg=repr(bad)):
                    run_workflow(config)


class SeedAndExportConsistencyTests(unittest.TestCase):
    """Codex 310: with a non-default bootstrap_seed, the consolidated
    report's hydrology stage and that stage's own exported subfolder
    report must use the IDENTICAL resolved config (previously the
    subfolder export silently reran with the module's default seed)."""

    def test_hydrology_subfolder_export_sees_the_same_resolved_seed_as_the_consolidated_report(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = dict(_workflow_config(run_dir), bootstrap_seed=7)
            seen_seeds = []

            def spy_hydro(cfg):
                seen_seeds.append(cfg.get('bootstrap_seed'))
                return _fake_report(cfg, run_dir)

            def ok(cfg):
                return _fake_report(cfg, run_dir)

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=spy_hydro), \
                 mock.patch('validation.a1_archived_workflow.hydro.build_and_save_report',
                             side_effect=lambda cfg, out: (spy_hydro(cfg), Path(out))), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.fsprot.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))):
                build_and_save_report(config, Path(tmp)/'wf')
            self.assertEqual(seen_seeds, [7, 7])

    def test_a_drifted_subfolder_export_is_caught_as_an_internal_consistency_failure(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)

            def ok(cfg):
                return _fake_report(cfg, run_dir)

            def drifted(cfg, out):
                report = dict(_fake_report(cfg, run_dir), pooled_rmse_kPa=999.0)
                return report, Path(out)

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.build_and_save_report', side_effect=drifted), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.fsprot.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))):
                with self.assertRaisesRegex(ValueError, 'Internal consistency failure.*hydrology_protocol'):
                    build_and_save_report(config, Path(tmp)/'wf')

    def test_no_manifest_is_left_behind_when_a_subfolder_export_raises(self):
        """If export writing fails partway through, workflow_report.json
        (the top-level manifest) must not exist claiming a status that was
        never actually finished producing."""
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)
            output = Path(tmp)/'wf'

            def ok(cfg):
                return _fake_report(cfg, run_dir)

            def export_fails(cfg, out):
                raise OSError('disk full (simulated)')

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.build_and_save_report',
                             side_effect=export_fails), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok):
                with self.assertRaises(OSError):
                    build_and_save_report(config, output)
            self.assertFalse((output/'workflow_report.json').exists())

    def test_no_manifest_is_left_behind_when_the_root_summary_exporter_raises(self):
        """Codex 312: workflow_report.json was previously written BEFORE
        write_markdown_summary, so a failure in that exporter could still
        leave a manifest claiming success. Must now be written last."""
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)
            output = Path(tmp)/'wf'

            def ok(cfg):
                return _fake_report(cfg, run_dir)

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.fsprot.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))), \
                 mock.patch('validation.a1_archived_workflow.write_markdown_summary',
                             side_effect=OSError('disk full writing workflow_summary.md (simulated)')):
                with self.assertRaises(OSError):
                    build_and_save_report(config, output)
            self.assertFalse((output/'workflow_report.json').exists())
            # the per-stage subfolders written before the root summary are still on disk
            self.assertTrue((output/'calibration_objective_full_26h'/'report.json').is_file())

    def test_default_bootstrap_seed_is_recorded_explicitly_not_left_implicit(self):
        """Codex 312: the resolved hydrology stage config must always
        carry bootstrap_seed, even when the caller did not set one."""
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            report = run_workflow(dict(_workflow_config(run_dir)))  # no bootstrap_seed in the input config
        import validation.a1_hydrology_protocol as hydro_module
        self.assertEqual(report['stage_configs']['hydrology_protocol']['bootstrap_seed'], hydro_module.BOOTSTRAP_SEED)

    def test_a_backend_failed_calibration_stage_is_not_exported(self):
        """Codex 312: export must gate on software_stage_status, never on
        "is the report object None" -- a backend-reported failure still
        carries a report but must not be exported as if it succeeded."""
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config = _workflow_config(run_dir)

            def ok(cfg):
                return _fake_report(cfg, run_dir)

            def backend_failed(cfg):
                return dict(status='failed', pooled_rmse_kPa=None, loss=20.0, detail='SolverFailure')

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=backend_failed), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.fsprot.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))):
                report, output = build_and_save_report(config, Path(tmp)/'wf')
            self.assertEqual(report['software_stage_status']['calibration_objective_full_26h']['status'],
                              'stage_failed')
            self.assertEqual(report['export_status']['calibration_objective_full_26h'],
                              'not_exported_stage_failed')
            self.assertFalse((output/'calibration_objective_full_26h').exists())


class CliExitStatusTests(unittest.TestCase):
    def test_cli_exits_nonzero_when_a_stage_fails_to_execute(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config_path = Path(tmp)/'config.json'
            write_json(config_path, _workflow_config(run_dir))

            def ok(cfg):
                return _fake_report(cfg, run_dir)

            def boom(cfg):
                raise ValueError('hydrology stage domain failure')

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=boom), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.fsprot.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))):
                with self.assertRaises(SystemExit) as ctx:
                    main(['--config', str(config_path), '--output', str(Path(tmp)/'wf')])
            self.assertEqual(ctx.exception.code, 1)

    def test_cli_exits_zero_when_every_stage_executes_even_if_a_criterion_fails(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config_path = Path(tmp)/'config.json'
            write_json(config_path, _workflow_config(run_dir))

            def ok(cfg):
                return dict(_fake_report(cfg, run_dir), protocol=dict(
                    by_sensor={}, by_period={'blind_20_26': dict(passed=False)}))

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.fsprot.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    main(['--config', str(config_path), '--output', str(Path(tmp)/'wf')])  # must not raise
            printed = json.loads(buf.getvalue())
            self.assertTrue(printed['all_stages_completed'])
            self.assertFalse(printed['all_known_source_criteria_pass'])


class BuildAndSaveReportTests(unittest.TestCase):
    def test_writes_workflow_report_and_per_stage_subfolders(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)

            def ok(cfg):
                return dict(case_id=cfg['case_id'], history_sha256=sha256(run_dir/'history.csv'),
                            status='ok', pooled_rmse_kPa=0.1, loss=0.1,
                            protocol=dict(by_sensor={}, by_period={}))

            with mock.patch('validation.a1_archived_workflow.calib.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.hydro.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))), \
                 mock.patch('validation.a1_archived_workflow.fsprot.run_task', side_effect=ok), \
                 mock.patch('validation.a1_archived_workflow.fsprot.build_and_save_report',
                             side_effect=lambda cfg, out: (ok(cfg), Path(out))):
                report, output = build_and_save_report(_workflow_config(run_dir), Path(tmp)/'wf')
            self.assertTrue((output/'workflow_report.json').is_file())
            self.assertTrue((output/'workflow_summary.md').is_file())
            self.assertTrue((output/'calibration_objective_full_26h'/'report.json').is_file())
            self.assertTrue((output/'calibration_objective_split_20h'/'report.json').is_file())
            json.loads((output/'workflow_report.json').read_text())  # re-parses cleanly

    def test_no_output_directory_is_created_when_the_config_is_rejected(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', case_id='other_case', rows=_FIXTURE_ROWS)
            output = Path(tmp)/'wf'
            with self.assertRaises(ValueError):
                build_and_save_report(_workflow_config(run_dir), output)
            self.assertFalse(output.exists())

    def test_cli_rejects_output_inside_the_run_folder(self):
        with TemporaryDirectory() as tmp:
            run_dir = _make_run(Path(tmp)/'run', rows=_FIXTURE_ROWS)
            config_path = Path(tmp)/'config.json'
            write_json(config_path, _workflow_config(run_dir))
            with self.assertRaises(SystemExit):
                main(['--config', str(config_path), '--output', str(run_dir/'nested_output')])


@unittest.skipUnless(REAL_RUN.is_dir() and (CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').is_file(),
                      'Real archived A1 run or its calibration-objective configs are not available.')
class RealArchivedWorkflowTests(unittest.TestCase):
    def test_composes_all_three_accepted_modules_over_the_real_archive(self):
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        split_cfg = json.loads((CALIBRATION_CONFIG_DIR/'split_20h_audit_config.json').read_text())
        config = dict(case_id=A1_CASE, run=full_cfg['run'],
                      calibration_stages=dict(
                          full_26h=dict(model_variant=full_cfg['model_variant'],
                                        through_h_inclusive=full_cfg['through_h_inclusive'],
                                        candidate_u=full_cfg['candidate_u']),
                          split_20h=dict(model_variant=split_cfg['model_variant'],
                                         through_h_inclusive=split_cfg['through_h_inclusive'],
                                         candidate_u=split_cfg['candidate_u'])))
        report = run_workflow(config)
        for stage in report['software_stage_status'].values():
            self.assertEqual(stage['status'], 'ok')
        summary = report['scientific_summary']
        self.assertAlmostEqual(summary['calibration_objective']['full_26h']['pooled_rmse_kPa'],
                                0.8766106696114786, places=9)
        self.assertAlmostEqual(summary['calibration_objective']['split_20h']['pooled_rmse_kPa'],
                                0.43195924587526585, places=9)
        self.assertFalse(summary['hydrology_protocol']['P2']['source_pass_fit'])
        self.assertFalse(summary['hydrology_protocol']['P2']['source_pass_held_out'])
        self.assertTrue(summary['hydrology_protocol']['P5']['source_pass_fit'])
        self.assertTrue(summary['hydrology_protocol']['P5']['source_pass_held_out'])
        self.assertFalse(summary['fs_protocol']['blind_20_26']['passed'])
        self.assertTrue(summary['fs_protocol']['fit_0_26']['passed'])
        self.assertFalse(summary['all_known_source_criteria_pass'])
        json.dumps(report, allow_nan=False)  # the whole workflow report is JSON-safe

    @unittest.skipUnless(ANALYTICAL_CSV_PATH.is_file(), 'Fig15_A1_analytical.csv is not available.')
    def test_analytical_csv_is_surfaced_without_changing_the_baseline_summary(self):
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        split_cfg = json.loads((CALIBRATION_CONFIG_DIR/'split_20h_audit_config.json').read_text())
        base_config = dict(case_id=A1_CASE, run=full_cfg['run'],
                      calibration_stages=dict(
                          full_26h=dict(model_variant=full_cfg['model_variant'],
                                        through_h_inclusive=full_cfg['through_h_inclusive'],
                                        candidate_u=full_cfg['candidate_u']),
                          split_20h=dict(model_variant=split_cfg['model_variant'],
                                         through_h_inclusive=split_cfg['through_h_inclusive'],
                                         candidate_u=split_cfg['candidate_u'])))
        baseline = run_workflow(base_config)
        with_analytical = run_workflow(dict(base_config, analytical_csv=str(ANALYTICAL_CSV_PATH)))

        pa = with_analytical['scientific_summary']['paper_analytical_0_26']
        self.assertTrue(pa['enabled'])
        self.assertIs(pa['passed'], False)  # the real, known failure -- never fabricated as a pass
        self.assertEqual(pa['n'], 91)
        self.assertAlmostEqual(pa['max_rel_pct'], 57.709283786893515, places=6)
        self.assertEqual(pa['source_sha256'],
                          'e4b0520a2beee7c0a026a3bf90ac21d30019b5cebeb4716cd2f2d9452d61fc8c')

        # Everything else -- the existing 12-criterion baseline included --
        # must be byte-for-byte identical to the config without analytical_csv.
        baseline_summary = dict(baseline['scientific_summary'], paper_analytical_0_26=None)
        with_analytical_summary = dict(with_analytical['scientific_summary'], paper_analytical_0_26=None)
        self.assertEqual(baseline_summary, with_analytical_summary)
        json.dumps(with_analytical, allow_nan=False)

    def test_pinned_analytical_sha256_matching_the_real_source_succeeds(self):
        """Codex 350 finding 2's defense-in-depth half: run_workflow itself
        (not only a catalog caller) refuses to silently score against a
        file whose actual hash disagrees with what the config pinned."""
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        split_cfg = json.loads((CALIBRATION_CONFIG_DIR/'split_20h_audit_config.json').read_text())
        base_config = dict(case_id=A1_CASE, run=full_cfg['run'],
                      calibration_stages=dict(
                          full_26h=dict(model_variant=full_cfg['model_variant'],
                                        through_h_inclusive=full_cfg['through_h_inclusive'],
                                        candidate_u=full_cfg['candidate_u']),
                          split_20h=dict(model_variant=split_cfg['model_variant'],
                                         through_h_inclusive=split_cfg['through_h_inclusive'],
                                         candidate_u=split_cfg['candidate_u'])))
        real_sha256 = 'e4b0520a2beee7c0a026a3bf90ac21d30019b5cebeb4716cd2f2d9452d61fc8c'
        report = run_workflow(dict(base_config, analytical_csv=str(ANALYTICAL_CSV_PATH),
                                    analytical_csv_expected_sha256=real_sha256))
        self.assertTrue(report['scientific_summary']['paper_analytical_0_26']['enabled'])

    def test_pinned_analytical_sha256_disagreeing_with_the_actual_file_is_refused(self):
        # Codex's A37/362 review: a1_fs_protocol.run_task previously never
        # read analytical_csv_expected_sha256 back out of its own config at
        # all, so a wrong pin was silently ignored and scored anyway -- this
        # is the exact reproduction, now at the workflow layer. Fixed at the
        # source (a1_fs_protocol.py verifies BEFORE scoring), which is caught
        # by _run_stage's existing exception handling as a graceful
        # fs_protocol stage_failed -- NOT a run_workflow-level crash, and
        # critically NOT silently ignored either: other stages still
        # complete normally, but fs_protocol's own report is None and its
        # status is never 'ok'. This is a strictly earlier, more fundamental
        # catch than the still-present cross-check below (now redundant in
        # the normal case, since the stage itself already refuses the
        # mismatch, but kept as defense in depth).
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        split_cfg = json.loads((CALIBRATION_CONFIG_DIR/'split_20h_audit_config.json').read_text())
        base_config = dict(case_id=A1_CASE, run=full_cfg['run'],
                      calibration_stages=dict(
                          full_26h=dict(model_variant=full_cfg['model_variant'],
                                        through_h_inclusive=full_cfg['through_h_inclusive'],
                                        candidate_u=full_cfg['candidate_u']),
                          split_20h=dict(model_variant=split_cfg['model_variant'],
                                         through_h_inclusive=split_cfg['through_h_inclusive'],
                                         candidate_u=split_cfg['candidate_u'])))
        result = run_workflow(dict(base_config, analytical_csv=str(ANALYTICAL_CSV_PATH),
                                    analytical_csv_expected_sha256='0'*64))
        fs_status = result['software_stage_status']['fs_protocol']
        self.assertEqual(fs_status['status'], 'stage_failed')
        self.assertIn('hash mismatch', fs_status['error'])
        self.assertIsNone(result['stage_reports']['fs_protocol'])
        # Never silently ignored elsewhere either: other stages still ran.
        self.assertEqual(result['software_stage_status']['hydrology_protocol']['status'], 'ok')

    def test_fs_protocol_itself_rejects_a_wrong_analytical_pin_before_scoring(self):
        # The same reproduction, directly against a1_fs_protocol.run_task,
        # bypassing the workflow layer entirely -- this is Codex's own exact
        # reproduction (run_task given a real CSV and a deliberately wrong
        # analytical_csv_expected_sha256='0'*64 silently returned a normal,
        # fully-scored report against the real hash). Now raises before any
        # report is produced.
        from validation.a1_fs_protocol import run_task as fs_run_task
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            fs_run_task(dict(run=full_cfg['run'], case_id=A1_CASE, analytical_csv=str(ANALYTICAL_CSV_PATH),
                              analytical_csv_expected_sha256='0'*64))

    def test_build_and_save_report_writes_every_stage_artifact(self):
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        split_cfg = json.loads((CALIBRATION_CONFIG_DIR/'split_20h_audit_config.json').read_text())
        config = dict(case_id=A1_CASE, run=full_cfg['run'],
                      calibration_stages=dict(
                          full_26h=dict(model_variant=full_cfg['model_variant'],
                                        through_h_inclusive=full_cfg['through_h_inclusive'],
                                        candidate_u=full_cfg['candidate_u']),
                          split_20h=dict(model_variant=split_cfg['model_variant'],
                                         through_h_inclusive=split_cfg['through_h_inclusive'],
                                         candidate_u=split_cfg['candidate_u'])))
        with TemporaryDirectory() as tmp:
            report, output = build_and_save_report(config, Path(tmp)/'wf')
            self.assertTrue((output/'fs_protocol'/'fs_period_view.png').is_file())
            self.assertTrue((output/'hydrology_protocol'/'pressure_period_view.png').is_file())
            self.assertEqual(report['export_status'],
                              {k: 'exported' for k in report['software_stage_status']})
            self.assertEqual(report['artifact_locations']['hydrology_protocol'], 'hydrology_protocol/')

    def test_nondefault_seed_consolidated_report_matches_the_exported_hydrology_subreport(self):
        """Real reproduction of Codex 310's exact probe: bootstrap_seed=7
        must reach BOTH the consolidated report and the hydrology
        subfolder's own saved report.json identically."""
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        split_cfg = json.loads((CALIBRATION_CONFIG_DIR/'split_20h_audit_config.json').read_text())
        config = dict(case_id=A1_CASE, run=full_cfg['run'], bootstrap_seed=7,
                      calibration_stages=dict(
                          full_26h=dict(model_variant=full_cfg['model_variant'],
                                        through_h_inclusive=full_cfg['through_h_inclusive'],
                                        candidate_u=full_cfg['candidate_u']),
                          split_20h=dict(model_variant=split_cfg['model_variant'],
                                         through_h_inclusive=split_cfg['through_h_inclusive'],
                                         candidate_u=split_cfg['candidate_u'])))
        with TemporaryDirectory() as tmp:
            report, output = build_and_save_report(config, Path(tmp)/'wf')
            exported = json.loads((output/'hydrology_protocol'/'report.json').read_text())
            self.assertEqual(exported['protocol']['bootstrap_seed'], 7)
            self.assertEqual(exported, report['stage_reports']['hydrology_protocol'])

    def _real_workflow_config(self, **extra):
        full_cfg = json.loads((CALIBRATION_CONFIG_DIR/'full_26h_audit_config.json').read_text())
        split_cfg = json.loads((CALIBRATION_CONFIG_DIR/'split_20h_audit_config.json').read_text())
        return dict(case_id=A1_CASE, run=full_cfg['run'],
                    calibration_stages=dict(
                        full_26h=dict(model_variant=full_cfg['model_variant'],
                                      through_h_inclusive=full_cfg['through_h_inclusive'],
                                      candidate_u=full_cfg['candidate_u']),
                        split_20h=dict(model_variant=split_cfg['model_variant'],
                                       through_h_inclusive=split_cfg['through_h_inclusive'],
                                       candidate_u=split_cfg['candidate_u'])), **extra)

    def test_xlsx_is_opt_in_and_adds_the_one_nine_sheet_workbook(self):
        with TemporaryDirectory() as tmp:
            _, without = build_and_save_report(self._real_workflow_config(), Path(tmp)/'without')
            self.assertFalse((without/'validation_data.xlsx').exists())
            self.assertNotIn('workbook', json.loads((without/'workflow_report.json').read_text())['export_status'])

            report, with_xlsx = build_and_save_report(self._real_workflow_config(xlsx=True), Path(tmp)/'with')
            workbook_path = with_xlsx/'validation_data.xlsx'
            self.assertTrue(workbook_path.is_file())
            self.assertEqual(report['artifact_locations']['workbook'], 'validation_data.xlsx')
            self.assertEqual(report['export_status']['workbook'], 'exported')
            wb = openpyxl.load_workbook(workbook_path)
            self.assertEqual(set(wb.sheetnames),
                              {'Info', 'Parameters', 'Pressure_timeseries', 'Pressure_statistics',
                               'Criterion_15pct', 'Onset_peak_final', 'FS_timeseries', 'FS_statistics', 'Charts'})
            self.assertEqual(len(wb['Charts']._charts), 5)

    def test_missing_openpyxl_blocks_only_the_requested_workbook_before_output_created(self):
        with TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {'openpyxl': None}):
                default_out = Path(tmp)/'out_default'
                _, output = build_and_save_report(self._real_workflow_config(), default_out)  # xlsx not requested
                self.assertTrue((output/'workflow_report.json').is_file())
                self.assertFalse((output/'validation_data.xlsx').exists())

                xlsx_out = Path(tmp)/'out_xlsx'
                with self.assertRaisesRegex(ValueError, 'openpyxl'):
                    build_and_save_report(self._real_workflow_config(xlsx=True), xlsx_out)
                self.assertFalse(xlsx_out.exists())  # nothing created on the readiness failure

    def test_docx_is_opt_in_and_adds_the_narrative_word_report(self):
        with TemporaryDirectory() as tmp:
            _, without = build_and_save_report(self._real_workflow_config(), Path(tmp)/'without')
            self.assertFalse((without/'docx').exists())
            self.assertNotIn('docx', json.loads((without/'workflow_report.json').read_text())['export_status'])

            report, with_docx = build_and_save_report(self._real_workflow_config(docx=True), Path(tmp)/'with')
            docx_path = with_docx/'docx'/'a1_narrative_report.docx'
            self.assertTrue(docx_path.is_file())
            self.assertEqual(report['artifact_locations']['docx'], 'docx/a1_narrative_report.docx')
            self.assertEqual(report['export_status']['docx'], 'exported')
            document = Document(str(docx_path))
            self.assertEqual([p.text for p in document.paragraphs if p.style.name.startswith('Heading 1')][:2],
                              ['1. Introduction and objective', '2. Reference experiment and data'])
            self.assertEqual(len(document.tables), 8)
            self.assertEqual(len(document.inline_shapes), 6)

    def test_missing_python_docx_blocks_only_the_requested_report_before_output_created(self):
        # _DOCX_IMPORT_ERROR is cached once at a1_report_lib's own import (see that
        # module's docstring) -- already-successful by the time this test runs, so
        # (unlike openpyxl's per-call _load_openpyxl probe above) simulating "docx
        # was missing" means patching that cached sentinel directly, not sys.modules.
        with TemporaryDirectory() as tmp:
            with mock.patch('validation.a1_report_lib._DOCX_IMPORT_ERROR', ImportError('no module named docx')):
                default_out = Path(tmp)/'out_default'
                _, output = build_and_save_report(self._real_workflow_config(), default_out)  # docx not requested
                self.assertTrue((output/'workflow_report.json').is_file())
                self.assertFalse((output/'docx').exists())

                docx_out = Path(tmp)/'out_docx'
                with self.assertRaisesRegex(ValueError, 'python-docx'):
                    build_and_save_report(self._real_workflow_config(docx=True), docx_out)
                self.assertFalse(docx_out.exists())  # nothing created on the readiness failure


if __name__ == '__main__':
    unittest.main()
