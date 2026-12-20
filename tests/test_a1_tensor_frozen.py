import copy
from pathlib import Path
import tempfile
import unittest

from hydrology.a1_tensor_frozen import region_lengths,prepare,trial
from validation.polygon_mesh import area_centroid,face_topology
from hydrology.column import ready


def mesh_fixture():
    # Number the upper cell first: both signed coordinate differences become
    # negative on its link to the lower-left cell. Another star has negative Mxr.
    polygons=[[(0,1),(2,1),(2,2),(0,2)],[(0,0),(1,0),(1,1),(0,1)],[(1,0),(2,0),(2,1),(1,1)]]
    cells=[]
    for i,p in enumerate(polygons):
        area,centre=area_centroid(p)
        cells.append(dict(id=i,polygon_m=p,centroid_m=centre,area_m2=area,material_region_id=int(i==0)))
    internal,boundary=face_topology(cells)
    return dict(cells=cells,internal_faces=internal,boundary_faces=boundary,within_cell_budget=True)


def variant_fixture(multipliers=(1.,1.,1.,1.)):
    return dict(regions=[dict(id=i,z_bounds_m=[i,i+1],native_material=dict(K_sat_original=1.,aniso_ratio=3.,layer_multiplier=m)) for i,m in enumerate(multipliers)])


class TensorGeometryTests(unittest.TestCase):
    def test_resistance_lengths_and_material_warp(self):
        variant=variant_fixture((2.,.5,1.,1.));basis=prepare(mesh_fixture(),variant)
        self.assertEqual(region_lengths(1.5,variant['regions']),[1.,.5,0.,0.])
        self.assertEqual(basis['coordinates'][0],[1.,1.5])
        self.assertEqual(basis['coordinates'][1],[.5,.25])
        self.assertTrue(all(f['distance_s']>0 and f['distance_e']>0 for f in basis['faces']))

    def test_unsupported_profiles_and_face_normals_fail_before_render(self):
        mesh=mesh_fixture();variant=variant_fixture()
        variant['regions'][1]['native_material']['K_sat_original']=2.
        with self.assertRaisesRegex(ValueError,'Unsupported'):prepare(mesh,variant)
        bad=copy.deepcopy(mesh);bad['internal_faces'][0]['endpoints_m']=[(.3,.3),(1.3,1.3)]
        with self.assertRaises(ValueError):prepare(bad,variant_fixture())
        with self.assertRaises(ValueError):region_lengths(5,variant_fixture()['regions'])


@unittest.skipUnless(ready(),'Pinned native OHQ console required.')
class NativeTensorTests(unittest.TestCase):
    def test_signed_differences_and_negative_cross_moment_regression(self):
        with tempfile.TemporaryDirectory() as temp:
            r=trial(Path(temp)/'mixed',mesh_fixture(),variant_fixture(),'mixed')
        self.assertTrue(r['passed'])
        self.assertLess(r['errors']['max_gradient_error'],1e-9)
        self.assertLess(r['errors']['max_flux_error_m3_day'],1e-8)
        for i in range(3):
            self.assertAlmostEqual(r['raw'][f'gradient_x_{i}'][-1][1],.3,places=11)
            self.assertAlmostEqual(r['raw'][f'gradient_z_{i}'][-1][1],-.2,places=11)

    def test_layer_jump_normal_flux_continuity(self):
        mesh=mesh_fixture()
        with tempfile.TemporaryDirectory() as temp:
            r=trial(Path(temp)/'layers',mesh,variant_fixture((2.,.5,1.,1.)),'layer_vertical')
        self.assertTrue(r['passed'])
        self.assertAlmostEqual(r['raw']['gradient_z_0'][-1][1],2,places=11)
        self.assertAlmostEqual(r['raw']['gradient_z_1'][-1][1],.5,places=11)
        for i,face in enumerate(r['basis']['faces']):
            if face['direction_x']==0:self.assertAlmostEqual(r['raw'][f'darcy_flux_{i}'][-1][1],1.,places=10)
        self.assertEqual(r['errors']['max_anchor_storage_drift_m3'],0.)


if __name__=='__main__':unittest.main()
