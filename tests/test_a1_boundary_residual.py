import math
import unittest
from hydrology.a1_boundary_residual import (build_registry, supply, assemble_storage_rate,
    build_interior_registry, supply_interior, assemble_storage_rate_validated,
    boundary_branch, SEALED_ROLES, SEEPAGE_ROLES, CREST_ROLES)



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


def _faces(pairs):
    return [dict(cells=p) for p in pairs]


class InteriorRegistryTests(unittest.TestCase):
    def test_degenerate_face_is_rejected(self):
        with self.assertRaises(ValueError):
            build_interior_registry(_faces([(0, 0)]))

    def test_all_faces_start_unresolved(self):
        reg = build_interior_registry(_faces([(0, 1), (1, 2)]))
        self.assertFalse(any(e['resolved'] for e in reg.values()))

    def test_supply_rejects_unregistered_id(self):
        reg = build_interior_registry(_faces([(0, 1)]))
        with self.assertRaises(ValueError):
            supply_interior(reg, 5, 0.1, 'test')

    def test_supply_rejects_duplicate(self):
        reg = build_interior_registry(_faces([(0, 1)]))
        supply_interior(reg, 0, 0.4, 'first')
        with self.assertRaises(ValueError):
            supply_interior(reg, 0, -0.4, 'second')

    def test_supply_rejects_non_finite(self):
        reg = build_interior_registry(_faces([(0, 1)]))
        with self.assertRaises(ValueError):
            supply_interior(reg, 0, math.nan, 'test')

    def test_reversed_pair_is_the_same_face_not_a_second_entry(self):
        # cells=(1, 0) means q_dif is defined as flux from 1 to 0; supplying
        # the negated value reproduces the same physical flux as a (0, 1)
        # face supplied with the positive value -- checked by assembling
        # both and comparing the resulting per-cell rates, not by assuming
        # the registry treats them as interchangeable (it does not: each
        # face_id is independent, keyed by index, not by its cell pair).
        reg_forward = build_interior_registry(_faces([(0, 1)]))
        supply_interior(reg_forward, 0, 0.4, 'forward')
        reg_reversed = build_interior_registry(_faces([(1, 0)]))
        supply_interior(reg_reversed, 0, -0.4, 'reversed')
        rate_f, _ = assemble_storage_rate_validated(2, {}, reg_forward)
        rate_r, _ = assemble_storage_rate_validated(2, {}, reg_reversed)
        self.assertEqual(rate_f, rate_r)


class ValidatedAssemblyTests(unittest.TestCase):
    def test_unresolved_interior_face_marks_both_touching_cells(self):
        reg = build_interior_registry(_faces([(0, 1), (1, 2)]))
        supply_interior(reg, 0, 0.4, 'test')
        # face 1 (cells 1,2) left unsupplied
        rate, unresolved = assemble_storage_rate_validated(3, {}, reg)
        self.assertEqual(unresolved, {1, 2})
        self.assertIsNone(rate[1])
        self.assertIsNone(rate[2])
        self.assertIsNotNone(rate[0])

    def test_rain_only_control(self):
        reg_b = build_registry(_mesh([(0, 'crest_rain_with_head_cap')]))
        supply(reg_b, 0, -1.0, 'rain inward')
        rate, unresolved = assemble_storage_rate_validated(1, reg_b, {})
        self.assertEqual(rate, [1.0])

    def test_seepage_only_control(self):
        reg_b = build_registry(_mesh([(0, 'slope_seepage')]))
        supply(reg_b, 0, 0.6, 'seepage outward')
        rate, unresolved = assemble_storage_rate_validated(1, reg_b, {})
        self.assertEqual(rate, [-0.6])

    def test_zero_rain_relief_is_resolved_and_zero_not_unresolved(self):
        reg_b = build_registry(_mesh([(0, 'crest_rain_with_head_cap')]))
        supply(reg_b, 0, 0.0, 'no rain, explicitly resolved')
        rate, unresolved = assemble_storage_rate_validated(1, reg_b, {})
        self.assertEqual(unresolved, set())
        self.assertEqual(rate, [0.0])

    def test_source_corner_once(self):
        rate, unresolved = assemble_storage_rate_validated(1, {}, {}, cell_source={0: 0.2})
        self.assertAlmostEqual(rate[0], 0.2)

    def test_two_equal_and_opposite_internal_rows_cancel_globally(self):
        reg = build_interior_registry(_faces([(0, 1), (1, 0)]))
        supply_interior(reg, 0, 0.4, 'row a')
        supply_interior(reg, 1, 0.4, 'row b, same magnitude, reversed pair order')
        rate, unresolved = assemble_storage_rate_validated(2, {}, reg)
        self.assertEqual(unresolved, set())
        self.assertAlmostEqual(sum(rate), 0.0)

    def test_full_fit_real_mesh_232_249_propagate_unresolved(self):
        import json
        from hydrology.a1_tensor_frozen import prepare
        reg_path = '/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ/Progress/13_A1_Case_Registration_2026-12-20/registration.json'
        full_reg = json.loads(open(reg_path).read())
        mesh = next(g['mesh'] for g in full_reg['grids'] if g['id'] == 'x24_bands4')
        basis = prepare(mesh, full_reg['variants']['full'])
        interior = build_interior_registry(basis['faces'])
        boundary = build_registry(mesh)
        for face_id in interior:
            if face_id not in (232, 249):
                supply_interior(interior, face_id, 0.0, 'dummy, mechanics-only check')
        for bid, entry in boundary.items():
            if not entry['resolved']:
                supply(boundary, bid, 0.0, 'dummy, mechanics-only check')
        rate, unresolved = assemble_storage_rate_validated(len(mesh['cells']), boundary, interior)
        self.assertEqual(unresolved, {127, 136, 137})
        for i in (127, 136, 137):
            self.assertIsNone(rate[i])
        self.assertIsNotNone(rate[0])


class BoundaryBranchTests(unittest.TestCase):
    def test_negative_rain_rejected(self):
        with self.assertRaises(ValueError):
            boundary_branch(HP=0.0, HQ=0.0, R=-1.0, a_prime=0.0, b_prime=1.0, AB=1.0, cap=0.0)

    def test_overflow_G_rejected(self):
        with self.assertRaises(ValueError):
            boundary_branch(HP=0.0, HQ=0.0, R=1.0, a_prime=0.0, b_prime=1e200, AB=1e200, cap=0.0)

    def test_overflow_delta_rejected(self):
        with self.assertRaises(ValueError):
            boundary_branch(HP=1e308, HQ=-1e308, R=1.0, a_prime=1.0, b_prime=1.0, AB=1.0, cap=0.0)

    def test_nonpositive_AB_rejected(self):
        with self.assertRaises(ValueError):
            boundary_branch(HP=1.0, HQ=0.9, R=0.1, a_prime=0.1, b_prime=2.0, AB=0.0, cap=1.0)

    def test_valid_input_accepted(self):
        out = boundary_branch(HP=1.0, HQ=0.9, R=0.1, a_prime=0.1, b_prime=2.0, AB=1.0, cap=1.0)
        for v in out.values():
            self.assertTrue(math.isfinite(v))

    def test_inactive_branch_passes_rain_through(self):
        # free head well below cap: all prescribed R infiltrates, qB=-R
        out = boundary_branch(HP=-5.0, HQ=-5.0, R=0.4608, a_prime=1.0, b_prime=2.0, AB=1.0, cap=6.0)
        self.assertFalse(out['E'] > 1e-12)
        self.assertAlmostEqual(out['qB'], -0.4608)
        self.assertAlmostEqual(out['HB'], out['B'] + 0.4608 / out['G'])

    def test_active_branch_clamps_to_cap(self):
        # free head well above cap: HB clamps, excess E drains, qB=E-R
        out = boundary_branch(HP=10.0, HQ=10.0, R=0.0, a_prime=1.0, b_prime=2.0, AB=1.0, cap=1.0)
        self.assertTrue(out['E'] > 1e-12)
        self.assertEqual(out['HB'], 1.0)
        self.assertAlmostEqual(out['qB'], out['E'])

    def test_seepage_vs_crest_free_head_switch_consistent(self):
        # same (HP,HQ,a',b',AB), only R/cap differ by role -- both must
        # agree on the shared B,G intermediate (role-independent).
        kw = dict(HP=2.0, HQ=1.0, a_prime=0.3, b_prime=1.5, AB=2.0)
        seep = boundary_branch(R=0.0, cap=0.5, **kw)
        crest = boundary_branch(R=0.4608, cap=6.0, **kw)
        self.assertAlmostEqual(seep['B'], crest['B'])
        self.assertAlmostEqual(seep['G'], crest['G'])


if __name__ == '__main__':
    unittest.main()
