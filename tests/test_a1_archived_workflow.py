import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from validation.a1_archived_workflow import (CALIBRATION_STAGE_NAMES, _run_stage, _scientific_summary,
    build_and_save_report, main, run_workflow)
from validation.external_cases import A1_CASE
from validation.reference_history import SCHEMA, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
CALIBRATION_CONFIG_DIR = DROPBOX_ROOT / 'Progress/300_Worker_297_298_Mesh_Guards_and_A1_Calibration_Adapter_2026-12-29'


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
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor={
                'P2': dict(source_pass_fit=True, source_pass_held_out=True)}))),
            _ok('fs_protocol', dict(protocol=dict(by_period={'fit_0_26': dict(passed=True)}))),
        ]
        summary = _scientific_summary(stages)
        self.assertEqual(summary['known_failing_source_criteria'], [])
        self.assertEqual(summary['undefined_source_criteria'], [])
        self.assertTrue(summary['all_known_source_criteria_pass'])

    def test_a_retained_failure_is_never_hidden_as_an_overall_pass(self):
        stages = [
            _ok('calibration_objective_full_26h', dict(status='ok', pooled_rmse_kPa=0.1, loss=0.1)),
            _ok('calibration_objective_split_20h', dict(status='ok', pooled_rmse_kPa=0.2, loss=0.2)),
            _ok('hydrology_protocol', dict(protocol=dict(by_sensor={
                'P2': dict(source_pass_fit=True, source_pass_held_out=False)}))),
            _ok('fs_protocol', dict(protocol=dict(by_period={'blind_20_26': dict(passed=False)}))),
        ]
        summary = _scientific_summary(stages)
        self.assertIn('hydrology_protocol.P2.held_out', summary['known_failing_source_criteria'])
        self.assertIn('fs_protocol.blind_20_26.passed', summary['known_failing_source_criteria'])
        self.assertFalse(summary['all_known_source_criteria_pass'])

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
        self.assertFalse(summary['all_known_source_criteria_pass'])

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


if __name__ == '__main__':
    unittest.main()
