import copy
import math
import unittest
from hydrology.a1_boundary_flux import geometry,gradient
from validation.polygon_mesh import preflight


def fixture():
    mesh=preflight([(0,0),(2,.5),(2,2),(0,1)],4,4,convex_cells=True)
    for face in mesh['boundary_faces']:face['role']='slope_seepage'
    return mesh


class BoundaryGeometryTests(unittest.TestCase):
    def test_outward_normal_half_distance_and_tangent(self):
        r=geometry(fixture());self.assertTrue(any(abs(x['normal'][0]*x['normal'][1])>.1 for x in r))
        for face in r:
            n=face['normal'];self.assertAlmostEqual(sum(x*x for x in n),1.)
            self.assertGreater(face['half_distance'],0.)
            self.assertAlmostEqual(sum(x*y for x,y in zip(n,face['tangent'])),0.)
            self.assertAlmostEqual(sum(x*y for x,y in zip(n,face['delta'])),face['half_distance'])

    def test_face_endpoint_reversal_preserves_physical_geometry(self):
        mesh=fixture();reverse=copy.deepcopy(mesh)
        for face in reverse['boundary_faces']:face['endpoints_m'].reverse()
        a,b=geometry(mesh),geometry(reverse)
        for x,y in zip(a,b):
            self.assertEqual(x['normal'],y['normal']);self.assertEqual(x['tangent'],y['tangent'])

    def test_control_gradient_orientation_and_unknown_inputs(self):
        n=[-.6,.8];self.assertEqual(gradient(n,'outward'),[.6,-.8]);self.assertEqual(gradient(n,'inward'),n)
        t=gradient(n,'tangent');self.assertAlmostEqual(sum(x*y for x,y in zip(t,n)),0.)
        with self.assertRaises(ValueError):gradient(n,'other')
        bad=fixture();bad['boundary_faces'][0]['role']='rain_everywhere'
        with self.assertRaisesRegex(ValueError,'role'):geometry(bad)


if __name__=='__main__':unittest.main()
