import copy
import unittest

from hydrology.a1_mesh_quality import convex_union,agglomerate_cells
from validation.polygon_mesh import area_centroid,contains,face_topology


def cell(number,polygon,material=0):
    area,centre=area_centroid(polygon);xs,zs=zip(*polygon);box=(max(xs)-min(xs))*(max(zs)-min(zs))
    return dict(id=number,polygon_m=polygon,area_m2=area,centroid_m=centre,box_fraction=area/box,
                material_region_id=material,source_cell_ids=[number],source_box_area_m2=box)


class AgglomerationTests(unittest.TestCase):
    def test_convex_union_preserves_area_and_centroid_moment(self):
        a=cell(0,[(0,0),(1,0),(1,1),(0,1)])
        b=cell(1,[(1,0),(2,0),(2,1),(1,1)])
        result=convex_union(a,b)
        self.assertEqual(result['area_m2'],2)
        self.assertEqual(result['centroid_m'],[1,.5])
        self.assertEqual(result['source_cell_ids'],[0,1])

    def test_concave_gap_is_not_filled_to_make_a_merge(self):
        a=cell(0,[(0,0),(1,0),(1,2),(0,2)])
        b=cell(1,[(1,0),(2,0),(2,1),(1,1)])
        self.assertIsNone(convex_union(a,b))
        b['material_region_id']=1
        self.assertIsNone(convex_union(a,b))

    def test_tiny_triangle_merges_without_loss_or_input_mutation(self):
        a=cell(0,[(0,0),(.01,0),(.01,.01)])
        b=cell(1,[(.01,0),(.11,0),(.11,.11),(.01,.01)])
        original=[a,b];before=copy.deepcopy(original)
        result,record=agglomerate_cells(original,.1)
        self.assertTrue(record['passed'])
        self.assertEqual(len(result),1)
        self.assertEqual(original,before)
        self.assertAlmostEqual(result[0]['area_m2'],sum(c['area_m2'] for c in original),places=14)
        self.assertEqual(result[0]['source_cell_ids'],[0,1])
        self.assertTrue(contains(result[0]['polygon_m'],(.005,.002)))
        internal,boundary=face_topology(result)
        self.assertFalse(internal)
        self.assertEqual(len(boundary),3)

    def test_material_boundary_prevents_tiny_cell_merge(self):
        a=cell(0,[(0,0),(.01,0),(.01,.01)],0)
        b=cell(1,[(.01,0),(.11,0),(.11,.11),(.01,.01)],1)
        result,record=agglomerate_cells([a,b],.1)
        self.assertFalse(record['passed'])
        self.assertEqual(len(result),2)
        self.assertEqual(record['merges'],[])
        self.assertEqual(record['unresolved_small_cells'],[[0]])

    def test_fraction_guards(self):
        for value in (0,1,True,float('nan')):
            with self.assertRaises(ValueError):agglomerate_cells([cell(0,[(0,0),(1,0),(0,1)])],value)


if __name__=='__main__':unittest.main()
