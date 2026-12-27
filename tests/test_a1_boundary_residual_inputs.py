"""Regression controls for silently invalid storage-rate inputs."""
import math
import unittest

from hydrology.a1_boundary_residual import (
    assemble_storage_rate, assemble_storage_rate_validated,
    build_interior_registry, supply_interior,
)


class StorageRateInputTests(unittest.TestCase):
    def test_negative_index_cannot_wrap_to_last_cell(self):
        with self.assertRaises(ValueError):
            build_interior_registry([{'cells': [-1, 0]}])
        with self.assertRaises(ValueError):
            assemble_storage_rate(2, {}, [(-1, 0, 1.)])

    def test_noninteger_and_boolean_endpoints_rejected(self):
        for endpoint in (True, 0.5, '0'):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                build_interior_registry([{'cells': [endpoint, 1]}])

    def test_upper_endpoint_checked_against_actual_cell_count(self):
        interior = build_interior_registry([{'cells': [0, 2]}])
        supply_interior(interior, 0, 1., 'fixture')
        with self.assertRaises(ValueError):
            assemble_storage_rate_validated(2, {}, interior)

    def test_unknown_source_cells_are_not_silently_discarded(self):
        for cell in (-1, 2, True, 0.5):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                assemble_storage_rate_validated(2, {}, {}, {cell: 1.})

    def test_nonfinite_sources_rejected_by_both_assemblers(self):
        for value in (math.inf, -math.inf, math.nan):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    assemble_storage_rate(2, {}, [], {0: value})
                with self.assertRaises(ValueError):
                    assemble_storage_rate_validated(2, {}, {}, {0: value})

    def test_invalid_cell_counts_rejected(self):
        for count in (0, -1, True, 1.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                assemble_storage_rate_validated(count, {}, {})

    def test_bad_boundary_owner_rejected_before_accumulation(self):
        boundary = {0: {'owner': -1, 'resolved': True, 'qB': 0.}}
        with self.assertRaises(ValueError):
            assemble_storage_rate_validated(2, boundary, {})

    def test_nonfinite_tampered_registry_flux_rejected(self):
        interior = build_interior_registry([{'cells': [0, 1]}])
        supply_interior(interior, 0, 1., 'fixture')
        interior[0]['q_dif'] = math.inf
        with self.assertRaises(ValueError):
            assemble_storage_rate_validated(2, {}, interior)

    def test_deleted_face_is_distinct_from_explicitly_unresolved_face(self):
        interior = build_interior_registry([{'cells': [0, 1]}, {'cells': [1, 2]}])
        supply_interior(interior, 0, 1., 'fixture')
        rate, missing = assemble_storage_rate_validated(
            3, {}, interior, expected_interior_ids=range(2))
        self.assertEqual(missing, {1, 2})
        self.assertEqual(rate, [-1., None, None])
        del interior[1]
        with self.assertRaises(ValueError):
            assemble_storage_rate_validated(
                3, {}, interior, expected_interior_ids=range(2))

    def test_finite_inputs_that_overflow_rate_are_rejected(self):
        boundary = {0: {'owner': 0, 'resolved': True, 'qB': -1e308}}
        with self.assertRaises(ValueError):
            assemble_storage_rate_validated(1, boundary, {}, {0: 1e308})


if __name__ == '__main__':
    unittest.main()
