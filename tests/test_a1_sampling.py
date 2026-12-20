import copy
from pathlib import Path
import tempfile
import unittest

from hydrology.a1_sampling import sensor_expressions,trial
from hydrology.column import ready
from validation.polygon_mesh import preflight


def fixture():
    mesh=preflight([(0,0),(2,0),(2,2),(0,2)],2,2,{'dry':[.4,1.6],'wet':[.3,.2]},convex_cells=True)
    for cell in mesh['cells']:cell['material_region_id']=int(cell['centroid_m'][1]>=1)
    variant=dict(regions=[dict(id=i,z_bounds_m=[i,i+1],native_material=dict(K_sat_original=1.,aniso_ratio=2.,layer_multiplier=[.5,2.,1.,1.][i])) for i in range(4)])
    return mesh,variant


class SamplingGeometryTests(unittest.TestCase):
    def test_native_coordinate_expression_depends_on_shared_materials(self):
        mesh,variant=fixture();r=sensor_expressions(mesh,variant)
        self.assertEqual(r['dry']['region_lengths_m'],[1.,.6000000000000001,0.,0.])
        self.assertIn('/material_1',r['dry']['head_expression'])
        self.assertIn('gradient_r',r['dry']['raw_pressure_expression'])
        self.assertTrue(r['dry']['clipped_pressure_expression'].startswith('_pos('))

    def test_ambiguous_and_false_owners_are_rejected(self):
        mesh,variant=fixture();bad=copy.deepcopy(mesh);bad['probes']['dry']['containing_cells']=[0,1]
        with self.assertRaisesRegex(ValueError,'unique'):sensor_expressions(bad,variant)
        bad=copy.deepcopy(mesh);bad['probes']['dry']['containing_cells']=[0]
        with self.assertRaisesRegex(ValueError,'outside'):sensor_expressions(bad,variant)


@unittest.skipUnless(ready(),'Pinned native OHQ console required.')
class NativeSamplingTests(unittest.TestCase):
    def test_layer_coordinate_point_reconstruction(self):
        mesh,variant=fixture()
        with tempfile.TemporaryDirectory() as temp:r=trial(Path(temp)/'mixed',mesh,variant,'mixed')
        self.assertTrue(r['passed']);self.assertLess(r['errors']['raw_pressure_kpa'],1e-9)
        self.assertGreater(max(v['cell_only_absolute_bias_kpa'] for v in r['sensors'].values()),.1)


if __name__=='__main__':unittest.main()
