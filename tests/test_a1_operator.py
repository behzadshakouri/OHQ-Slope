import copy
import unittest

from validation.a1_operator import assemble, audit
from validation.polygon_mesh import area_centroid, face_topology, preflight


def fixture(skew=False):
    polys = ([[(0,1),(2,1),(2,2),(0,2)],[(0,0),(1,0),(1,1),(0,1)],[(1,0),(2,0),(2,1),(1,1)]] if skew else
             [[(x,z),(x+1,z),(x+1,z+1),(x,z+1)] for z in range(2) for x in range(2)])
    cells=[]
    for i,p in enumerate(polys):
        area,centre=area_centroid(p)
        cells.append(dict(id=i,polygon_m=p,area_m2=area,centroid_m=centre,material_region_id=int(centre[1]>=1)))
    internal,boundary=face_topology(cells)
    mesh=dict(cells=cells,internal_faces=internal,boundary_faces=boundary,within_cell_budget=True)
    variant=dict(regions=[dict(id=i,z_bounds_m=[i,i+1],native_material=dict(K_sat_original=1.,aniso_ratio=3.,layer_multiplier=1.,specific_storage=.001)) for i in range(4)])
    return mesh,variant


class OperatorTests(unittest.TestCase):
    def test_orthogonal_exact_diffusion_and_capacity_scaling(self):
        mesh,variant=fixture();r=assemble(mesh,variant)
        self.assertEqual(r['operator_per_day'],[[-4000.,3000.,1000.,0.],[3000.,-4000.,0.,1000.],[1000.,0.,-4000.,3000.],[0.,1000.,3000.,-4000.]])
        variant2=copy.deepcopy(variant)
        for region in variant2['regions']:region['native_material']['specific_storage']*=2
        doubled=assemble(mesh,variant2)
        self.assertEqual(doubled['operator_per_day'],[[v/2 for v in row] for row in r['operator_per_day']])

    def test_layer_jump_series_resistance(self):
        mesh,variant=fixture();variant['regions'][1]['native_material']['layer_multiplier']=.2
        r=assemble(mesh,variant)
        self.assertAlmostEqual(r['operator_per_day'][0][2],1/(.5+.5/.2)/.001)
        self.assertAlmostEqual(r['operator_per_day'][2][3],600.)

    def test_capacity_rejects_invalid(self):
        mesh,variant=fixture();variant['regions'][0]['native_material']['specific_storage']=0
        with self.assertRaisesRegex(ValueError,'capacity'):assemble(mesh,variant)

    def test_monotonicity_positive_control(self):
        mesh,variant=fixture();r=audit(mesh,variant)
        self.assertTrue(r['implementation_identities_passed']);self.assertTrue(r['promotion_gate_passed'])
        self.assertEqual(r['outside_one_hop_entries'],0);self.assertIsNone(r['extremum_witness'])

    def test_skew_operator_has_conservative_nonlocal_counterexample(self):
        _,variant=fixture()
        mesh=preflight([(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)],4,7,convex_cells=True)
        for cell in mesh['cells']:cell['material_region_id']=0
        r=audit(mesh,variant)
        self.assertTrue(r['implementation_identities_passed'])
        self.assertFalse(r['criteria']['monotone_off_diagonals'])
        w=r['extremum_witness'];self.assertLess(w['initial_receiver_derivative_m_day'],0)
        self.assertAlmostEqual(w['initial_receiver_derivative_m_day'],.001*r['operator_per_day'][w['receiver_cell']][w['donor_cell']])


if __name__=='__main__':unittest.main()
