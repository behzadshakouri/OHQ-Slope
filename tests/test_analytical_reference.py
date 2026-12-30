import copy
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from validation.analytical_reference import SCHEMA, PURPOSE, UNITS, load_reference, read_analytical_curve


class AnalyticalReferenceTests(unittest.TestCase):
    def test_descriptor_is_detached_and_replacing_source_does_not_change_queued_pin(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)/'curve.csv'
            source.write_bytes(b'time_h,FS\n3.4,2.4\n26,0.72\n')
            descriptor = dict(schema=SCHEMA, purpose=PURPOSE, case_id='scientific_a1',
                              source_path=str(source), expected_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                              units=dict(UNITS), label='Published analytical reference')
            queued, curve = load_reference(descriptor, 'scientific_a1')
            self.assertEqual(curve.times_h, (3.4, 26.0))
            self.assertEqual(curve.fs, (2.4, 0.72))
            self.assertIsNot(queued['units'], descriptor['units'])
            source.write_bytes(b'time_h,FS\n3.4,2.5\n26,0.8\n')
            descriptor['expected_sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                load_reference(queued, 'scientific_a1')
            refreshed, _ = load_reference(descriptor, 'scientific_a1')
            self.assertNotEqual(queued, refreshed)

    def test_hash_and_values_come_from_one_captured_read(self):
        original = b'time_h,FS\n1,2\n2,1\n'
        changed = b'time_h,FS\n1,99\n2,99\n'
        with patch.object(Path, 'read_bytes', side_effect=[original, changed]) as read:
            curve = read_analytical_curve('/tmp/synthetic-reference.csv', hashlib.sha256(original).hexdigest())
        self.assertEqual(read.call_count, 1)
        self.assertEqual(curve.fs, (2.0, 1.0))
        self.assertEqual(curve.source_sha256, hashlib.sha256(original).hexdigest())

    def test_invalid_data_is_rejected_even_when_the_expected_hash_matches(self):
        invalid = [b'', b'time_h,FS\n1,2\n', b'time_h,FS\n1,nan\n2,1\n',
                   b'time_h,FS\n1,2\n1,1\n', b'time_h,FS\n2,2\n1,1\n',
                   b'time_h,FS\n1,2,3\n2,1\n', b'time_h,FS\n1,2\n2,inf\n']
        with TemporaryDirectory() as folder:
            source = Path(folder)/'curve.csv'
            for payload in invalid:
                with self.subTest(payload=payload):
                    source.write_bytes(payload)
                    with self.assertRaises(ValueError):
                        read_analytical_curve(source, hashlib.sha256(payload).hexdigest())

    def test_descriptor_rejects_wrong_scientific_identity_units_schema_and_unknown_keys(self):
        base = dict(schema=SCHEMA, purpose=PURPOSE, case_id='scientific_a1', source_path='/tmp/missing.csv',
                    expected_sha256='a'*64, units=dict(UNITS), label='Published analytical reference')
        for change in [dict(case_id='operator_selector'), dict(units={'time': 'seconds', 'value': 'FS'}),
                       dict(schema='unknown'), dict(purpose='observations'), dict(unexpected=True),
                       dict(expected_sha256='a'*64+'\n'), dict(label='')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                load_reference(dict(copy.deepcopy(base), **change), 'scientific_a1')
        with self.assertRaises(FileNotFoundError):
            load_reference(base, 'scientific_a1')
