import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

from validation.reference_history import (row, validate, compare, compare_runs,
    write_history, write_json, sha256, SCHEMA)
from validation.external_cases import (inventory, geostudio_readiness, run_a1,
    import_geostudio, new_output, A1_INPUTS)


class HistoryTests(unittest.TestCase):
    def test_preserves_suction_and_exact_error_sign(self):
        rows = [row(0,'pore_pressure','P1','raw',-4),
                row(1,'pore_pressure','P1','raw',-2),
                row(0,'pore_pressure','P1','reference',-3),
                row(1,'pore_pressure','P1','reference',-3)]
        result = compare(rows,rows,'raw','reference')
        self.assertEqual(result['pooled']['pore_pressure']['rmse'],1)
        self.assertEqual(result['pooled']['pore_pressure']['bias'],0)
        result = compare(rows,rows,'raw','reference',after_h=0)
        self.assertEqual(result['pooled']['pore_pressure']['bias'],1)

    def test_rejects_bad_units_nonfinite_duplicates_and_time_reversal(self):
        good = row(0,'pore_pressure','P1','raw',-4)
        for bad in [dict(good,unit='Pa'),dict(good,value=float('nan')),
                    dict(good,time_h=-1),dict(good,variant='')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate([bad])
        for rows in [[good,good], [dict(good,time_h=1),good]]:
            with self.assertRaises(ValueError):
                validate(rows)

    def test_no_implicit_interpolation_or_quantity_pooling(self):
        a = [row(0,'pore_pressure','P1','a',2)]
        b = [row(.1,'pore_pressure','P1','b',2)]
        with self.assertRaises(ValueError):
            compare(a,b,'a','b')
        b = [row(0,'factor_of_safety','slope','b',2)]
        with self.assertRaises(ValueError):
            compare(a,b,'a','b')
        with self.assertRaises(ValueError):
            compare(a,a,'a','a',after_h=1,through_h=0)

    def test_roundtrip_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as temp:
            a,b=Path(temp)/'a',Path(temp)/'b'
            for p in (a,b):
                p.mkdir()
                write_history(p/'history.csv',[row(0,'pore_pressure','P1','full',-2)])
                write_json(p/'manifest.json',dict(schema=SCHEMA,case_id='case',backend='test',
                    state='completed',history_sha256=sha256(p/'history.csv')))
            self.assertEqual(compare_runs(a,b,'full','full')['pooled']['pore_pressure']['rmse'],0)
            manifest=json.loads((b/'manifest.json').read_text())
            manifest['case_id']='another'
            write_json(b/'manifest.json',manifest)
            with self.assertRaisesRegex(ValueError,'identity'):
                compare_runs(a,b,'full','full')
            manifest['case_id']='case'
            write_json(b/'manifest.json',manifest)
            (b/'history.csv').write_text((b/'history.csv').read_text().replace('-2.0','-3.0'))
            with self.assertRaisesRegex(ValueError,'hash'):
                compare_runs(a,b,'full','full')


class BackendTests(unittest.TestCase):
    def test_missing_dependencies_are_explicit_and_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)
            script=source/'cal12.py'
            script.write_text("raise RuntimeError('must not execute')\nPATH='/home/claude/w3/input.npz'\n")
            before=sha256(script)
            result=geostudio_readiness(source)
            self.assertFalse(result['final_solver_replay_ready'])
            self.assertEqual(set(result['missing_core_modules']),{'gs_mesh','gsm','richards_general','bishop'})
            self.assertIn('/home/claude/w3/input.npz',result['absolute_author_paths'])
            self.assertEqual(sha256(script),before)
            (source/'surprise.py').write_text('')
            self.assertFalse(inventory(source)['all_classified'])

    def test_prevents_source_overwrite_and_output_reuse(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source'; source.mkdir()
            with self.assertRaises(ValueError):
                new_output(source/'results',source)
            with self.assertRaises(FileExistsError):
                new_output(source)
            with self.assertRaisesRegex(ValueError,'Missing A1'):
                run_a1(source,Path(temp)/'output')
            self.assertFalse((Path(temp)/'output').exists())

    def test_timeout_retains_failed_run_and_preserves_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source'; source.mkdir()
            for name in A1_INPUTS:
                (source/name).write_text('supplied bytes')
            output=Path(temp)/'timed_out'
            with patch('validation.external_cases.subprocess.run',
                       side_effect=subprocess.TimeoutExpired('worker',.01)):
                with self.assertRaises(subprocess.TimeoutExpired):
                    run_a1(source,output,timeout=.01)
            manifest=json.loads((output/'manifest.json').read_text())
            self.assertEqual(manifest['state'],'failed')
            self.assertTrue(manifest['source_unchanged'])
            self.assertIn('TimeoutExpired',manifest['error'])
            self.assertTrue((output/'worker.log').exists())
            self.assertFalse((output/'history.csv').exists())

    def test_geostudio_import_preserves_earlier_run_and_initial_state(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'source';source.mkdir()
            path=source/'pressure_12points_solver_vs_geostudio.csv'
            fields=['time_h']+[prefix+f'P{i}' for prefix in ('code_','gs_') for i in range(1,13)]
            with path.open('w',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
                for t in range(217):
                    r={'time_h':t}
                    for i in range(1,13):
                        r[f'gs_P{i}']=-10+t/10
                        r[f'code_P{i}']=r[f'gs_P{i}']+(i if t else 0)
                    writer.writerow(r)
            write_json(source/'cal12_best.json',{'best':dict(THS=.55,KS=1.4,MW=.001,rmse_pt=list(range(1,13)))})
            result=import_geostudio(source,Path(temp)/'out')
            self.assertFalse(result['selected_final_run'])
            self.assertEqual(result['matched_earlier_configuration']['THS'],.55)
            with (Path(temp)/'out/history.csv').open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))),217*12*2)
            write_json(source/'cal12_best.json',{'best':dict(THS=1,KS=1.3,MW=.001,rmse_pt=[0]*12)})
            with self.assertRaisesRegex(ValueError,'does not match'):
                import_geostudio(source,Path(temp)/'bad')
            self.assertFalse((Path(temp)/'bad').exists())


if __name__ == '__main__':
    unittest.main()
