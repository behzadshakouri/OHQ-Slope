from pathlib import Path
import tempfile
import unittest

from hydrology.a1_elements import prepare
from hydrology.a1_element_native import components,trial
from hydrology.column import ready

META=dict(yb=[3.9,5.])


def variant():return dict(regions=[dict(native_material=dict(K_sat_original=1.,layer_multiplier=1.,aniso_ratio=1.)) for _ in range(4)])


class ElementTemplateTests(unittest.TestCase):
    def test_triangle_properties_are_unique_and_only_incident(self):
        g=prepare([[0.,0.],[1.,0.],[1.,1.],[0.,1.]],[[0,1,2],[0,2,3]],META);c=components(g)
        self.assertIn('tri_mean_0',c['A1 Element Node 1']);self.assertNotIn('tri_mean_1',c['A1 Element Node 1'])
        self.assertEqual(c['A1 Element Node 0']['tri_mean_1']['expression'],'(2*tri_probe_1.v-conductivity_y)/3')
        self.assertIn('tri_probe_0',c['A1 Element Edge 0']);self.assertNotIn('tri_probe_1',c['A1 Element Edge 0'])
        self.assertEqual(c['A1 Element Edge 0']['flow']['expression'],'0')


@unittest.skipUnless(ready(),'Pinned native OHQ console required.')
class NativeElementTests(unittest.TestCase):
    def test_third_vertex_controls_all_edge_means(self):
        g=prepare([[0.,0.],[1.,0.],[0.,1.]],[[0,1,2]],META)
        with tempfile.TemporaryDirectory() as temp:r=trial(Path(temp)/'third',g,variant(),'horizontal',nodal_conductivity=[1.,1.,4.])
        self.assertTrue(r['passed'])
        for node in range(3):self.assertAlmostEqual(r['raw'][f'mean_0_{node}'][-1][1],2.)
        self.assertAlmostEqual(r['raw']['transmissibility_0'][-1][1],1.)
        self.assertAlmostEqual(r['raw']['algebraic_flux_0'][-1][1],-1.)
        self.assertGreater(r['max_endpoint_only_coefficient_error_m2_day'],.1)

    def test_adjacent_triangles_and_cyclic_orientation_do_not_contaminate(self):
        g=prepare([[0.,0.],[1.,0.],[1.,1.],[0.,1.]],[[1,2,0],[0,2,3]],META)
        with tempfile.TemporaryDirectory() as temp:r=trial(Path(temp)/'adjacent',g,variant(),'mixed',nodal_conductivity=[1.,2.,3.,9.])
        self.assertTrue(r['passed'])
        for node in (0,1,2):self.assertAlmostEqual(r['raw'][f'mean_0_{node}'][-1][1],2.)
        for node in (0,2,3):self.assertAlmostEqual(r['raw'][f'mean_1_{node}'][-1][1],13/3)


if __name__=='__main__':unittest.main()
