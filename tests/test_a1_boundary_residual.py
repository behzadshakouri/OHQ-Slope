import math
import unittest
from hydrology.a1_boundary_residual import build_registry, supply, assemble_storage_rate, SEALED_ROLES, SEEPAGE_ROLES, CREST_ROLES


def _mesh(roles_by_owner):
    return dict(boundary_faces=[dict(cell=owner, role=role, length_m=1.0, endpoints_m=[[0., 0.], [1., 0.]])
                                 for owner, role in roles_by_owner])


class BoundaryRegistryTests(unittest.TestCase):
    def test_sealed_segments_resolve_immediately_to_zero(self):
        reg = build_registry(_mesh([(0, 'inclined_base_sealed'), (1, 'right_sealed')]))
        self.assertTrue(all(e['resolved'] and e['qB'] == 0.0 for e in reg.values()))

    def test_non_sealed_segments_start_unresolved(self):
        reg = build_registry(_mesh([(0, 'slope_seepage'), (1, 'crest_rain_with_head_cap')]))
        self.assertFalse(any(e['resolved'] for e in reg.values()))

    def test_unrecognized_role_is_rejected(self):
        with self.assertRaises(ValueError):
            build_registry(_mesh([(0, 'not_a_real_role')]))

    def test_supply_rejects_unregistered_id(self):
        reg = build_registry(_mesh([(0, 'slope_seepage')]))
        with self.assertRaises(ValueError):
            supply(reg, 99, 0.5, 'test')

    def test_supply_rejects_sealed_id(self):
        reg = build_registry(_mesh([(0, 'inclined_base_sealed')]))
        with self.assertRaises(ValueError):
            supply(reg, 0, 0.0, 'test')

    def test_supply_rejects_duplicate(self):
        reg = build_registry(_mesh([(0, 'slope_seepage')]))
        supply(reg, 0, 0.5, 'first')
        with self.assertRaises(ValueError):
            supply(reg, 0, 0.6, 'second')

    def test_supply_rejects_non_finite(self):
        reg = build_registry(_mesh([(0, 'slope_seepage')]))
        with self.assertRaises(ValueError):
            supply(reg, 0, math.inf, 'test')


class StorageRateSignTests(unittest.TestCase):
    """Regression for the sign bug Codex's Progress/235 review found: the
    first draft (Progress/234) added boundary qB while subtracting
    interior outward flux -- opposite signs under the same convention,
    making rain remove water and seepage add it. Fixture and expected
    values reproduced exactly from that review."""

    def test_rain_seepage_and_interior_flux_toy_fixture(self):
        mesh = _mesh([(0, 'crest_rain_with_head_cap'), (2, 'slope_seepage')])
        reg = build_registry(mesh)
        supply(reg, 0, -1.0, 'rain inward')
        supply(reg, 1, 0.6, 'seepage outward')
        rate, unresolved = assemble_storage_rate(3, reg, [(0, 1, 0.4)])
        self.assertEqual(unresolved, set())
        self.assertEqual(rate, [0.6, 0.4, -0.6])
        self.assertAlmostEqual(sum(rate), 0.4)

    def test_rain_only_control(self):
        mesh = _mesh([(0, 'crest_rain_with_head_cap')])
        reg = build_registry(mesh)
        supply(reg, 0, -1.0, 'rain inward')
        rate, unresolved = assemble_storage_rate(1, reg, [])
        self.assertEqual(rate, [1.0])

    def test_seepage_only_control(self):
        mesh = _mesh([(0, 'slope_seepage')])
        reg = build_registry(mesh)
        supply(reg, 0, 0.6, 'seepage outward')
        rate, unresolved = assemble_storage_rate(1, reg, [])
        self.assertEqual(rate, [-0.6])

    def test_interior_flux_alone_cancels_globally_for_any_q(self):
        for q in (0.0, 1.0, -3.7, 100.0):
            rate, unresolved = assemble_storage_rate(2, {}, [(0, 1, q)])
            self.assertEqual(unresolved, set())
            self.assertAlmostEqual(sum(rate), 0.0)

    def test_source_corner_adds_independently(self):
        mesh = _mesh([(0, 'crest_rain_with_head_cap')])
        reg = build_registry(mesh)
        supply(reg, 0, -1.0, 'rain inward')
        rate, unresolved = assemble_storage_rate(1, reg, [], cell_source={0: 0.2})
        self.assertAlmostEqual(rate[0], 1.2)

    def test_unresolved_boundary_propagates_as_none_not_zero(self):
        mesh = _mesh([(0, 'slope_seepage')])
        reg = build_registry(mesh)
        rate, unresolved = assemble_storage_rate(1, reg, [])
        self.assertEqual(unresolved, {0})
        self.assertIsNone(rate[0])


class RealMeshCensusTests(unittest.TestCase):
    def test_role_counts_match_both_fits(self):
        import json
        reg_path = '/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ/Progress/13_A1_Case_Registration_2026-12-20/registration.json'
        reg = json.loads(open(reg_path).read())
        mesh = next(g['mesh'] for g in reg['grids'] if g['id'] == 'x24_bands4')
        registry = build_registry(mesh)
        counts = {}
        for entry in registry.values():
            counts[entry['role']] = counts.get(entry['role'], 0) + 1
        self.assertEqual(len(registry), 80)
        self.assertEqual(counts.get('inclined_base_sealed', 0) + counts.get('right_sealed', 0), 40)
        self.assertEqual(counts.get('slope_seepage', 0) + counts.get('left_truncated_seepage', 0), 25)
        self.assertEqual(counts.get('crest_rain_with_head_cap', 0), 15)
        self.assertEqual(sum(1 for e in registry.values() if e['resolved']), 40)


if __name__ == '__main__':
    unittest.main()
