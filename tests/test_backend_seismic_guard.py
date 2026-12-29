"""Narrow, Codex-312/A17-authorized guard: backend.workflow.validate_request
previously accepted an unrecognised seismic_load key on the shipped
prescribed-pressure example and silently dropped it (no calculation used
it, but nothing told the caller it was ignored). This only tests request
validation -- no solver, job, or server is ever run here, and no route,
security check, or physical behaviour for an already-supported request is
touched."""
import json
import unittest
from pathlib import Path

from backend.workflow import validate_request

ROOT = Path(__file__).resolve().parents[1]


def prescribed_pressure_request():
    return json.loads((ROOT/'models/prescribed_pressure_example.json').read_text())


def seepage_2d_request():
    return json.loads((ROOT/'models/seepage_2d_example.json').read_text())


class SeismicLoadGuardTests(unittest.TestCase):
    def test_seismic_load_is_rejected_on_the_shipped_prescribed_pressure_example(self):
        request = dict(prescribed_pressure_request(), seismic_load=dict(enabled=True, kh=.1))
        with self.assertRaisesRegex(ValueError, 'seismic_load'):
            validate_request(request)

    def test_seismic_load_is_also_rejected_on_a_seepage_2d_request(self):
        request = dict(seepage_2d_request(), seismic_load=dict(enabled=True, kh=.1))
        with self.assertRaisesRegex(ValueError, 'seismic_load'):
            validate_request(request)

    def test_the_shipped_example_without_seismic_load_still_validates_unchanged(self):
        normalized = validate_request(prescribed_pressure_request())
        self.assertNotIn('seismic_load', normalized)
        self.assertEqual(normalized['pressure_source'], 'prescribed_history')


if __name__ == '__main__':
    unittest.main()
