import unittest
from hydrology.a1_elements import mesh,prepare,operator

META=dict(H=5.7,XS=7.,XR=16.9,x_min=.4,x_max=16.6,yb=[3.9,5.])


def variant(ka=3.):
    return dict(regions=[dict(area_m2=.5 if i==0 else 0.,native_material=dict(K_sat_original=1.,layer_multiplier=1.,aniso_ratio=ka,specific_storage=.001)) for i in range(4)])


class ElementGeometryTests(unittest.TestCase):
    def test_right_triangle_exact_anisotropic_stiffness(self):
        g=prepare([[0.,0.],[1.,0.],[0.,1.]],[[0,1,2]],META);r=operator(g,variant())
        self.assertEqual(r['stiffness_m2_day'],[[2.,-1.5,-.5],[-1.5,1.5,0.],[-.5,0.,.5]])
        self.assertEqual(g['lumped_volume_m3'],[1/6]*3)
        self.assertEqual(g['elements'][0]['gradient_x'],[-1.,1.,0.])
        self.assertEqual(g['elements'][0]['gradient_z'],[-1.,0.,1.])

    def test_source_effective_grid_count_and_physical_area(self):
        for nx,nz,count in ((8,4,40),(16,8,144),(24,10,264)):
            g=mesh(nx,nz,META);self.assertEqual(len(g['nodes_m']),count)
            self.assertEqual(g['grid']['effective_x_intervals'],nx-1)
            self.assertAlmostEqual(sum(g['lumped_volume_m3']),28.16166187658495,places=11)

    def test_energy_positive_does_not_imply_monotonicity(self):
        g=prepare([[0.,0.],[2.,0.],[.5,.1]],[[0,1,2]],META);r=operator(g,variant(1.))
        self.assertGreater(r['stiffness_m2_day'][0][1],0.)
        self.assertLess(r['head_operator_per_day'][0][1],0.)
        self.assertGreater(r['stiffness_m2_day'][1][1],0.)
        for row in r['stiffness_m2_day']:self.assertAlmostEqual(sum(row),0.,places=12)

    def test_invalid_elements_and_node_budget_fail(self):
        with self.assertRaises(ValueError):prepare([[0.,0.],[1.,0.],[2.,0.]],[[0,1,2]],META)
        with self.assertRaises(ValueError):mesh(64,14,META)
        with self.assertRaises(ValueError):prepare([[0.,0.],[1.,0.],[0.,1.]],[[0,0,2]],META)


if __name__=='__main__':unittest.main()
