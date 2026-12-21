import math
import unittest
from hydrology.a1_nodal_registration import register,observe


def case():
    return dict(schema='ohq-slope.a1-registration.v1',source_metadata=dict(H=5.7,XS=7.,XR=16.9,x_min=.4,x_max=16.6,yb=[3.9,5.],SENS=dict(P1=[2.38,1.13],P4=[8.35,4.65]),gw=9.81),unit_width_m=1.,rainfall=dict(intensity_m_day=.72),variants=dict(full=dict(crest_pressure_cap_m=.413,initial_pressure_head_m=-1.827)),observations=dict(available_source_pressure_sensors=['P4']))


class NodalRegistrationTests(unittest.TestCase):
    def test_source_corner_load_and_disjoint_caps(self):
        r=register(case(),8,4,'full')
        self.assertAlmostEqual(math.fsum(r['rain_total_m3_day'])/24,.2925)
        self.assertEqual([i for i,q in enumerate(r['rain_corner_m3_day']) if q],[r['corner_node']])
        self.assertFalse(set(r['crest_nodes'])&set(r['seepage_nodes']))
        self.assertEqual(r['pressure_caps'][str(r['corner_node'])]['head_cap_m'],.413)
        self.assertIn(0,r['sealed_edges']['base_nodes']);self.assertIn(0,r['seepage_nodes'])

    def test_source_tensor_product_interpolates_x_times_terrain_sigma(self):
        r=register(case(),8,4,'full');heads=[x*((y-x*5.7/16.9)/(min(x*5.7/7,5.7)-x*5.7/16.9)) for x,y in r['geometry']['nodes_m']]
        result=observe(r,heads)
        for name,s in r['sensors'].items():self.assertAlmostEqual(result[name],9.81*s['position_m'][0]*s['terrain_sigma'],places=12)
        self.assertFalse(r['sensors']['P1']['observation_available']);self.assertTrue(r['sensors']['P4']['observation_available'])
        self.assertFalse(r['ready_for_native_forward'])

    def test_invalid_observation_vector_and_outside_sensor_fail(self):
        r=register(case(),8,4,'full')
        with self.assertRaises(ValueError):observe(r,[0.])
        with self.assertRaises(ValueError):observe(r,[float('nan')]*len(r['geometry']['nodes_m']))
        c=case();c['source_metadata']['SENS']['P1']=[2.,20.]
        with self.assertRaises(ValueError):register(c,8,4,'full')


if __name__=='__main__':unittest.main()
