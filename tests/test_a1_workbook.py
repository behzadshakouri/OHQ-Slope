import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

from validation.a1_fs_protocol import source_fs_protocol
from validation.a1_hydrology_protocol import source_hydrology_protocol
from validation.a1_workbook import FILENAME, SHEETS, write_validation_workbook
from validation.external_cases import A1_CASE, SCHEMA
from validation.reference_history import row, sha256, write_history, write_json


class WorkbookImportTests(unittest.TestCase):
    def test_module_import_does_not_require_openpyxl(self):
        script = "import sys; sys.modules['openpyxl'] = None; import validation.a1_workbook"
        result = subprocess.run([sys.executable, '-c', script],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipUnless(importlib.util.find_spec('openpyxl'), 'Optional XLSX dependency required for workbook tests.')
class UnifiedWorkbookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.folder = Path(cls.temp.name)
        run = cls.folder/'run'
        run.mkdir()
        rows = []
        for i in range(105):
            time = i/4
            for number in range(2, 6):
                measured = number+time
                full = -1.0 if number == 2 else measured+1
                values = {'observations': measured, 'full_raw': full, 'full': max(full, 0),
                          'fine_raw': full+0.5, 'fine': max(full+0.5, 0),
                          'split_raw': measured+2, 'split': measured+2}
                rows += [row(time, 'pore_pressure', f'P{number}', variant, value) for variant, value in values.items()]
            observed_fs = 1.5-time/100
            rows += [row(time, 'factor_of_safety', 'slope', variant, observed_fs+delta)
                     for variant, delta in [('observations', 0), ('full', 0.1), ('split', 0.2), ('fine', 0.05)]]
        write_history(run/'history.csv', rows)
        digest = sha256(run/'history.csv')
        write_json(run/'manifest.json', dict(schema=SCHEMA, case_id=A1_CASE, backend='synthetic-test',
                                            state='completed', history_sha256=digest))
        with patch('validation.a1_hydrology_protocol._scipy_stats', return_value=None):
            hydro = source_hydrology_protocol(rows, seed=7)
        fs = source_fs_protocol(rows)
        calibration = dict(parameters=dict(Ks=0.01, layers=[1.0, 2.0, 3.0]),
                           parameter_snapshot=dict(source_file='synthetic.json', sha256='a'*64))
        cls.report = dict(case_id=A1_CASE, run=str(run), run_backend='synthetic-test', history_sha256=digest,
                          mode='synthetic-test-fixture-not-observations', stage_configs={},
                          scientific_summary={'fixture': 'Not research data'},
                          software_stage_status={name: dict(status='ok') for name in
                                ('calibration_objective_full_26h', 'calibration_objective_split_20h',
                                 'hydrology_protocol', 'fs_protocol')},
                          stage_reports=dict(calibration_objective_full_26h=copy.deepcopy(calibration),
                              calibration_objective_split_20h=copy.deepcopy(calibration),
                              hydrology_protocol=dict(protocol=hydro), fs_protocol=dict(protocol=fs)))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_nine_sheets_numeric_values_null_reasons_and_five_real_chart_ranges(self):
        import openpyxl
        with TemporaryDirectory() as folder:
            path = write_validation_workbook(folder, self.report)
            wb = openpyxl.load_workbook(path)
            try:
                self.assertEqual(tuple(wb.sheetnames), SHEETS)
                pressure = wb['Pressure_timeseries']
                self.assertEqual(pressure.max_row, 106)
                headers = [c.value for c in pressure[1]]
                self.assertEqual(pressure.cell(2, headers.index('P2_measured_kPa')+1).value, 2)
                self.assertEqual(pressure.cell(2, headers.index('P2_resid_fit_kPa')+1).value, -2)
                self.assertEqual(pressure.cell(106, 1).value, 26)
                stats = wb['Pressure_statistics']
                names = [c.value for c in stats[1]]
                self.assertIsNone(stats.cell(2, names.index('R2')+1).value)
                self.assertIn('zero variance', stats.cell(2, names.index('r2_undefined_reason')+1).value)
                criterion = wb['Criterion_15pct']
                self.assertIs(criterion.cell(2, 4).value, False)
                info = dict(wb['Info'].values)
                self.assertIsInstance(info['pooled_pressure_RMSE_fit_kPa'], (float, int))
                self.assertEqual(info['history_sha256'], self.report['history_sha256'])
                self.assertEqual(wb['Parameters'].cell(2, 2).data_type, 'n')
                self.assertEqual(wb['Parameters'].cell(2, 4).value, 'm/h')
            finally:
                wb.close()
            ns = {'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart'}
            with zipfile.ZipFile(path) as package:
                charts = sorted(n for n in package.namelist() if n.startswith('xl/charts/chart') and n.endswith('.xml'))
                self.assertEqual(len(charts), 5)
                for index, name in enumerate(charts):
                    root = ET.fromstring(package.read(name))
                    series = root.findall('.//c:scatterChart/c:ser', ns)
                    self.assertEqual(len(series), 3)
                    expected_sheet = 'Pressure_timeseries' if index < 4 else 'FS_timeseries'
                    for entry in series:
                        x = entry.find('c:xVal/c:numRef/c:f', ns).text
                        y = entry.find('c:yVal/c:numRef/c:f', ns).text
                        self.assertIn(expected_sheet, x)
                        self.assertIn('$A$2:$A$106', x)
                        self.assertIn(expected_sheet, y)
                        self.assertTrue(y.endswith('$106'))
                    if index < 4:
                        self.assertIn(['$B$2:$B$106', '$G$2:$G$106', '$L$2:$L$106', '$Q$2:$Q$106'][index],
                                      series[0].find('c:yVal/c:numRef/c:f', ns).text)

    def test_refuses_stale_identity_overwrite_source_output_and_non_a1_case(self):
        with TemporaryDirectory() as folder:
            bad = dict(self.report, history_sha256='0'*64)
            with self.assertRaisesRegex(ValueError, 'identities differ'):
                write_validation_workbook(folder, bad)
            with self.assertRaisesRegex(ValueError, 'only.*A1'):
                write_validation_workbook(folder, dict(self.report, case_id='A2'))
            with self.assertRaisesRegex(ValueError, 'disjoint'):
                write_validation_workbook(self.report['run'], self.report)
            write_validation_workbook(folder, self.report)
            with self.assertRaisesRegex(ValueError, 'overwrite'):
                write_validation_workbook(folder, self.report)

    def test_dependency_failure_writes_nothing_and_formula_like_metadata_stays_text(self):
        with TemporaryDirectory() as folder:
            with patch('validation.a1_workbook._load_openpyxl', side_effect=ValueError('optional package unavailable')):
                with self.assertRaisesRegex(ValueError, 'optional package'):
                    write_validation_workbook(folder, self.report)
            self.assertEqual(list(Path(folder).iterdir()), [])
            import openpyxl
            report = dict(self.report, run_backend='=1+1')
            path = write_validation_workbook(folder, report)
            wb = openpyxl.load_workbook(path)
            try:
                entry = next(r for r in wb['Info'] if r[0].value == 'backend')[1]
                self.assertEqual(entry.data_type, 's')
                self.assertEqual(entry.value, "'=1+1")
            finally:
                wb.close()
