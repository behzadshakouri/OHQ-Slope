import copy
import unittest
from hydrology.a1_rainfall_map import assign
from validation.polygon_mesh import preflight


def fixture():
    mesh=preflight([(0,0),(2,0),(2,1),(0,1)],2,1)
    for face in mesh['boundary_faces']:face['role']='crest_rain_with_head_cap' if all(p[1]==1 for p in face['endpoints_m']) else 'sealed'
    rain=dict(intensity_m_day=.72,intensity_m_h=.03,corner_position_m=[2,1],source_lumped_corner_m3_h=.0045,source_reference_m3_h=.0645,geometric_crest_only_m3_h=.06,duration_h=1)
    return mesh,rain


class RainMappingTests(unittest.TestCase):
    def test_geometric_and_source_corner_have_distinct_support(self):
        mesh,rain=fixture();geo=assign(mesh,rain,1.,'geometric_crest_only');src=assign(mesh,rain,1.,'source_reference')
        self.assertAlmostEqual(geo['total_rate_m3_day'],1.44);self.assertAlmostEqual(src['total_rate_m3_day'],1.548)
        self.assertEqual(geo['cell_rates_m3_day'],[.72,.72]);self.assertAlmostEqual(src['cell_rates_m3_day'][0],.72);self.assertAlmostEqual(src['cell_rates_m3_day'][1],.828)
        self.assertEqual(src['items'][-1]['kind'],'source_corner');self.assertEqual(src['items'][-1]['support_position_m'],[2,1])
        self.assertAlmostEqual(src['support_first_moment_m4_day'][0],1.656)

    def test_ambiguous_corner_and_unreviewed_convention_fail(self):
        mesh,rain=fixture();bad=copy.deepcopy(rain);bad['corner_position_m']=[1,1]
        with self.assertRaisesRegex(ValueError,'unique'):assign(mesh,bad,1.,'source_reference')
        with self.assertRaisesRegex(ValueError,'convention'):assign(mesh,rain,1.,'uniform_total')
        with self.assertRaisesRegex(ValueError,'unit width'):assign(mesh,rain,2.,'source_reference')

    def test_bad_rain_units_and_nonflat_or_false_owner_fail(self):
        mesh,rain=fixture();bad=copy.deepcopy(rain);bad['intensity_m_day']=.03
        with self.assertRaisesRegex(ValueError,'units'):assign(mesh,bad,1.,'source_reference')
        badmesh=copy.deepcopy(mesh);face=next(x for x in badmesh['boundary_faces'] if x['role']=='crest_rain_with_head_cap');face['cell']=1-face['cell']
        with self.assertRaisesRegex(ValueError,'outside'):assign(badmesh,rain,1.,'source_reference')
        badmesh=copy.deepcopy(mesh);next(x for x in badmesh['boundary_faces'] if x['role']=='sealed')['role']='crest_rain_with_head_cap'
        with self.assertRaises(ValueError):assign(badmesh,rain,1.,'source_reference')


if __name__=='__main__':unittest.main()
