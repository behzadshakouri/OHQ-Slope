"""Provenance binding checks, using a tiny explicitly synthetic archived run."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from validation.a1_calibration_objective import decode_parameters
from validation.a1_report_context import load_report_context, WORKFLOW_SCHEMA, WORKFLOW_MODE
from validation.external_cases import A1_CASE
from validation.reference_history import SCHEMA, row, write_history, write_json, sha256


def fixture(root):
    run=Path(root)/'run';run.mkdir()
    write_history(run/'history.csv',[row(0,'pore_pressure','P2','observations',1.)])
    snap=run/'source_snapshot'/'params_A1.json';snap.parent.mkdir()
    u=[.5]*8;params=decode_parameters(u)
    write_json(snap,{'full':params,'split':params})
    history_hash=sha256(run/'history.csv');snapshot_hash=sha256(snap)
    write_json(run/'manifest.json',dict(schema=SCHEMA,state='completed',case_id=A1_CASE,
               backend='synthetic_report_context_fixture',history_sha256=history_hash,
               source_sha256={'params_A1.json':snapshot_hash}))
    common=dict(case_id=A1_CASE,run=str(run),history_sha256=history_hash)
    stages={};configs={}
    for label,variant,through,key in [('full_26h','full_raw',26,'full'),('split_20h','split_raw',20,'split')]:
        name='calibration_objective_'+label
        configs[name]=dict(case_id=A1_CASE,run=str(run),candidate_u=u,model_variant=variant,through_h_inclusive=through)
        stages[name]=dict(common,candidate_u=u,model_variant=variant,through_h_inclusive=through,
                          parameters=params,parameter_snapshot=dict(path=str(snap),sha256=snapshot_hash,
                          variant=key,source_file='params_A1.json'))
    configs['hydrology_protocol']=dict(case_id=A1_CASE,run=str(run),bootstrap_seed=7)
    configs['fs_protocol']=dict(case_id=A1_CASE,run=str(run),analytical_csv=None,
                              analytical_csv_expected_sha256=None,supplemental_reference=None)
    stages['hydrology_protocol']=dict(common,run_backend='synthetic_report_context_fixture',
                                     protocol={'bootstrap_seed':7,'by_sensor':{'synthetic':'not scientific results'}})
    stages['fs_protocol']=dict(common,run_backend='synthetic_report_context_fixture',
                              protocol={'paper_analytical_0_26':None,'fs0':1.5})
    return dict(schema=WORKFLOW_SCHEMA,mode=WORKFLOW_MODE,**common,
                run_backend='synthetic_report_context_fixture',stage_reports=stages,stage_configs=configs,
                software_stage_status={n:{'status':'ok'} for n in stages},
                scientific_summary={'overall_pass_including_enabled_supplement':False})


class ReportContextTests(TestCase):
    def test_context_is_detached_and_calls_no_evaluator_or_scorer(self):
        with TemporaryDirectory() as tmp:
            report=fixture(tmp)
            with mock.patch('validation.a1_calibration_objective.ArchivedHistoryBackend.evaluate',side_effect=AssertionError('No solve or score')), \
                 mock.patch('validation.a1_hydrology_protocol.source_hydrology_protocol',side_effect=AssertionError('No bootstrap')), \
                 mock.patch('validation.a1_fs_protocol.source_fs_protocol',side_effect=AssertionError('No FS rescore')):
                context=load_report_context(report)
            self.assertEqual(context['bootstrap_seed'],7)
            self.assertEqual(context['parameters']['full'],decode_parameters([.5]*8))
            self.assertFalse(context['scientific_summary']['overall_pass_including_enabled_supplement'])
            report['stage_reports']['hydrology_protocol']['protocol']['bootstrap_seed']=99
            self.assertEqual(context['hydrology_protocol']['bootstrap_seed'],7)

    def test_root_stage_config_snapshot_mismatches_are_rejected(self):
        with TemporaryDirectory() as tmp:
            report=fixture(tmp)
            paths=[('history_sha256',),('run_backend',),
                   ('stage_reports','hydrology_protocol','history_sha256'),
                   ('stage_reports','fs_protocol','run_backend'),
                   ('stage_configs','hydrology_protocol','run'),
                   ('stage_reports','calibration_objective_full_26h','parameter_snapshot','sha256'),
                   ('stage_reports','calibration_objective_full_26h','parameter_snapshot','variant')]
            for keys in paths:
                with self.subTest(keys=keys):
                    bad=deepcopy(report);target=bad
                    for key in keys[:-1]:target=target[key]
                    target[keys[-1]]='wrong'
                    with self.assertRaises(ValueError):load_report_context(bad)

    def test_configured_seed_and_parameters_must_match_stage_and_snapshot(self):
        with TemporaryDirectory() as tmp:
            report=fixture(tmp)
            for kind in ('seed','candidate','parameters'):
                bad=deepcopy(report)
                if kind=='seed':bad['stage_configs']['hydrology_protocol']['bootstrap_seed']=8
                elif kind=='candidate':bad['stage_configs']['calibration_objective_full_26h']['candidate_u'][0]=.9
                else:bad['stage_reports']['calibration_objective_full_26h']['parameters']['Ks']*=2
                with self.subTest(kind=kind),self.assertRaises(ValueError):load_report_context(bad)

    def test_changed_history_or_snapshot_is_rejected_without_output(self):
        for name in ('history.csv','source_snapshot/params_A1.json'):
            with self.subTest(name=name),TemporaryDirectory() as tmp:
                report=fixture(tmp);source=Path(report['run'])/name
                source.write_bytes(source.read_bytes()+b' ')
                with self.assertRaises(ValueError):load_report_context(report)
                self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()),['run'])

    def test_requested_analytical_comparison_and_pin_cannot_disappear(self):
        with TemporaryDirectory() as tmp:
            report=fixture(tmp);config=report['stage_configs']['fs_protocol']
            config['analytical_csv']='registered_reference.csv';config['analytical_csv_expected_sha256']='a'*64
            with self.assertRaisesRegex(ValueError,'missing'):load_report_context(report)
            report['stage_reports']['fs_protocol']['protocol']['paper_analytical_0_26']={'source_sha256':'b'*64,'passed':False}
            with self.assertRaisesRegex(ValueError,'analytical source hash'):load_report_context(report)
            report['stage_reports']['fs_protocol']['protocol']['paper_analytical_0_26']['source_sha256']='a'*64
            self.assertFalse(load_report_context(report)['fs_protocol']['paper_analytical_0_26']['passed'])
