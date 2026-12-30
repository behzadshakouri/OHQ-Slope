"""Regression probes for the actual malformed inputs found in Codex432.
Only temporary copies of delivered records are changed; no solver is loaded.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from validation.calibration_trace import (TraceError, REQUIRED_FILES,
    load_trace_file, lowest_recorded, load_calibration_trace_package)
from validation.reference_history import sha256

SOURCE = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ/'
              'Milad_delivery_2026-12-20/code_packages/Calibration_package_final')

class TraceSchemaRegressionTests(unittest.TestCase):
    def _row(self, name='cal12_log.json'):
        return json.loads((SOURCE / name).read_text())[0]

    def _load_copy(self, row, name='cal12_log.json'):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / name
            p.write_text(json.dumps([row]))
            return load_trace_file(p, sha256(p))[0][0]

    def test_known_scalar_fields_reject_strings_null_bool_nonfinite_and_overflow(self):
        for name in REQUIRED_FILES:
            raw = self._row(name)
            for field, original in raw.items():
                if field == 'rmse_pt':
                    continue
                for bad in ('bad', None, True, float('nan'), float('inf'), 10**400):
                    with self.subTest(name=name, field=field, bad_type=type(bad).__name__):
                        row = dict(raw)
                        row[field] = bad
                        with self.assertRaises(TraceError):
                            self._load_copy(row, name)

    def test_missing_delivered_scalar_fields_rejected_per_trace_schema(self):
        for name in REQUIRED_FILES:
            raw = self._row(name)
            for field in raw:
                if field == 'rmse_pt':
                    continue
                with self.subTest(name=name, field=field):
                    row = dict(raw)
                    del row[field]
                    with self.assertRaises(TraceError):
                        self._load_copy(row, name)

    def test_missing_or_malformed_twelve_sensor_vector_rejected(self):
        for value in (None, [], [1.0]*11, [1.0]*13, 'bad', [1.0]*11+[True],
                      [1.0]*11+['1'], [1.0]*11+[float('inf')]):
            row = self._row()
            row['rmse_pt'] = value
            with self.subTest(value=value), self.assertRaises(TraceError):
                self._load_copy(row)
        row = self._row()
        del row['rmse_pt']
        with self.assertRaises(TraceError):
            self._load_copy(row)

    def test_missing_Jfs_only_allowed_in_files_that_never_recorded_it(self):
        for name in ('cal12_log.json', 'calfs3_log.json', 'calfs4_log.json'):
            row = self._row(name)
            self.assertNotIn('Jfs', self._load_copy(row, name))
            row['Jfs'] = 'bad'
            with self.assertRaises(TraceError):
                self._load_copy(row, name)

    def test_original_values_and_unknown_metadata_preserved(self):
        row = self._row()
        row['extra_metadata'] = {'note': 'retained without reinterpretation'}
        self.assertEqual(self._load_copy(row), row)

    def test_different_finite_J_preserved_as_discrepancy(self):
        from validation.calibration_trace import check_J_formula
        row = self._row()
        row['J'] = 999.0
        loaded = self._load_copy(row)
        self.assertEqual(loaded['J'], 999.0)
        self.assertGreater(check_J_formula(loaded), 0.0)

    def test_mixed_source_minimum_refused_even_if_metric_missing(self):
        rows = [dict(source_file='a.json',trial_index=0,J=2.0),
                dict(source_file='b.json',trial_index=0,J=1.0)]
        for metric in ('J', 'absent'):
            with self.subTest(metric=metric), self.assertRaises(TraceError):
                lowest_recorded(rows, metric)
        self.assertIsNone(lowest_recorded([], 'J'))

if __name__ == '__main__':
    unittest.main()
