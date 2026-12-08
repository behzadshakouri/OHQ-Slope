import math
import unittest

from validation.polygon_mesh import area_centroid, contains, preflight, staircase_difference


class PolygonMeshTests(unittest.TestCase):
    def test_triangle_partition_matches_exact_area_centroid_and_boundary(self):
        polygon=[(0,0),(0,1),(1,0)]
        area,centre=area_centroid(polygon)
        self.assertAlmostEqual(area,.5)
        self.assertEqual(centre,[1/3,1/3])
        mesh=preflight(polygon,4,4,{'interior':(.2,.3),'edge':(.5,.5)})
        self.assertAlmostEqual(mesh['partition_area_m2'],.5)
        self.assertAlmostEqual(sum(f['length_m'] for f in mesh['boundary_faces']),2+math.sqrt(2))
        for axis in (0,1):
            centroid=sum(c['area_m2']*c['centroid_m'][axis] for c in mesh['cells'])/.5
            self.assertAlmostEqual(centroid,1/3)
        self.assertGreater(mesh['maximum_nonorthogonality_deg'],0)
        self.assertGreater(mesh['maximum_two_point_affine_flux_error_per_unit_face'],0)
        self.assertFalse(mesh['native_renderer_supported'])

    def test_rectangle_internal_faces_are_orthogonal_and_shared_once(self):
        mesh=preflight([(0,0),(0,1),(2,1),(2,0)],4,2)
        self.assertEqual(mesh['active_cells'],8)
        self.assertEqual(len(mesh['internal_faces']),10)
        self.assertAlmostEqual(mesh['maximum_nonorthogonality_deg'],0)
        self.assertAlmostEqual(mesh['maximum_two_point_affine_flux_error_per_unit_face'],0)
        self.assertTrue(all(abs(c['box_fraction']-1)<1e-12 for c in mesh['cells']))

    def test_shape_error_does_not_cancel_with_equal_signed_area(self):
        polygon=[(0,0),(0,1),(1,0)]
        result=staircase_difference(polygon,[0,1],[.5])
        self.assertAlmostEqual(result['signed_area_error_m2'],0)
        self.assertAlmostEqual(result['symmetric_difference_area_m2'],.25)
        self.assertTrue(contains(polygon,(.25,.25)))
        self.assertFalse(contains(polygon,(.8,.8)))

    def test_concave_monotone_polygon_closes_and_budget_is_not_silently_enlarged(self):
        polygon=[(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)]
        for nx,nz in [(4,7),(8,14),(16,28),(8,56),(32,56)]:
            mesh=preflight(polygon,nx,nz)
            self.assertAlmostEqual(mesh['partition_area_m2'],1.755)
            self.assertEqual(mesh['within_cell_budget'],mesh['active_cells']<=300)
        self.assertFalse(mesh['within_cell_budget'])
        with self.assertRaises(ValueError):preflight(polygon,True,14)
        with self.assertRaises(ValueError):preflight(polygon,8,14,{'outside':(1,2)})


if __name__=='__main__':
    unittest.main()
