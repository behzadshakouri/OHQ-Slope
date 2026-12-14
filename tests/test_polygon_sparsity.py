import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from hydrology.polygon_sparsity import two_hop_support,color_columns,write_polygon_pattern

class PatternTests(unittest.TestCase):
    def test_two_hop_support_captures_gradient_neighbors(self):
        rows=two_hop_support(['a','b','c','d'],[('a','b'),('b','c'),('c','d')])
        self.assertEqual(rows,[[0,1,2],[0,1,2,3],[0,1,2,3],[1,2,3]])
    def test_coloring_groups_only_disjoint_rows(self):
        rows=two_hop_support(list(range(30)),[(i,i+1) for i in range(29)])
        groups=color_columns(rows)
        self.assertEqual(sorted(c for group in groups for c in group),list(range(30)))
        self.assertLess(len(groups),len(rows))
        for group in groups:
            used=set()
            for col in group:
                self.assertFalse(used&set(rows[col]));used.update(rows[col])
    def test_unsupported_templates_and_types_rejected(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'bad.ohq'
            p.write_text('create block;type=Unknown,name=X\n')
            with self.assertRaisesRegex(ValueError,'Unaudited block'):write_polygon_pattern(p,Path(d)/'pattern.txt')
            p.write_text('create block;type=Polygon Diagnostic Soil,name=X\n')
            with self.assertRaisesRegex(ValueError,'template set'):write_polygon_pattern(p,Path(d)/'pattern.txt')
    def test_renderer_pattern_is_locked_to_loaded_template_bytes(self):
        from hydrology.column import DEFAULT
        from hydrology.polygon_rainfall import render_rainfall
        polygon=[(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)]
        spec=dict(DEFAULT,formulation='cell_centred',base='sealed',surface_boundary='reviewed_infiltration')
        with TemporaryDirectory() as d:
            model,*_=render_rainfall(Path(d),polygon,4,7,spec=spec)
            pattern=write_polygon_pattern(model,Path(d)/'pattern.txt')
            self.assertEqual(len(pattern['rows']),40)
            self.assertEqual(len(pattern['groups']),17)
            original=model.read_text()
            model.write_text(original+'setvalue;object=Cell0,quantity=head,value=Cell9.head\n')
            with self.assertRaisesRegex(ValueError,'quantity override'):write_polygon_pattern(model,Path(d)/'override.txt')
            model.write_text(original.replace('centroid_z=','head=Cell9.head,centroid_z=',1))
            with self.assertRaisesRegex(ValueError,'nonnumeric'):write_polygon_pattern(model,Path(d)/'expression.txt')
            model.write_text(original)
            template=Path(d)/'polygon_sealed_components.json'
            template.write_text(template.read_text()+' ')
            with self.assertRaisesRegex(ValueError,'Template changed'):write_polygon_pattern(model,Path(d)/'changed.txt')
    def test_duplicate_blocks_and_bad_endpoints_rejected(self):
        with self.assertRaises(ValueError):two_hop_support(['a','a'],[])
        with self.assertRaises(ValueError):two_hop_support(['a'],[('a','b')])
