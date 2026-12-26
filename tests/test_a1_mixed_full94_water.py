from pathlib import Path
import tempfile
import unittest

from hydrology.a1_mixed_full94_water import render
from hydrology.a1_mixed_full94_element import render as element_render

MATERIAL_FIELDS=('porosity','alpha','n','m','L','residual_saturation','maximum_saturation',
                  'specific_storage','K_sat_original','aniso_ratio')
# Deliberately distinct from both a1_material.DEFAULT and the A1 Mixed Head type's own
# hardcoded schema defaults (both equal DEFAULT), so a renderer that silently falls back
# to type defaults for Head cannot accidentally pass this test.
MATERIAL=dict(porosity=.4425,alpha=3.1,n=2.1,m=.55,L=.4,residual_saturation=.2,
              maximum_saturation=.88,specific_storage=.0015,K_sat_original=.3,aniso_ratio=1.2,
              layer_multiplier=1.)


def tiny_nodal():
    geometry=dict(nodes_m=[(0.,0.),(1.,0.),(0.,1.)],
                  elements=[dict(nodes=[0,1,2],area_m2=.5,gradient_x=[-1.,1.,0.],gradient_z=[-1.,0.,1.],material_region_id=0)],
                  lumped_volume_m3=[1.,1.,1.])
    return dict(geometry=geometry,rain_total_m3_day=[0.,0.,0.],pressure_caps={})


def tiny_variant():return dict(regions=[dict(native_material=MATERIAL)])


def block_fields(ohq_text,name):
    line=next(l for l in ohq_text.splitlines() if l.startswith('create block;') and f',name={name},' in l)
    return dict(v.split('=',1) for v in line.split(';',1)[1].split(','))


class Full94WaterEdgeScaleTests(unittest.TestCase):
    def test_edge_flow_uses_scaled_coordinate_not_bare_physical_flux(self):
        with tempfile.TemporaryDirectory() as temp:
            model,storage,caps=render(Path(temp),'dummy_source',tiny_nodal(),tiny_variant(),-.1)
            import json
            templates=json.loads((Path(temp)/'full94_water_components.json').read_text())
        flow=templates['A1 Element Edge 0']['flow']
        self.assertEqual(flow['expression'],'algebraic_flux/water_scale.s')
        self.assertEqual(flow['unit'],'1/day')
        self.assertNotEqual(flow['expression'],'algebraic_flux')


class Full94WaterHeadMaterialTests(unittest.TestCase):
    def test_head_material_mirrors_its_water_partner(self):
        with tempfile.TemporaryDirectory() as temp:
            model,storage,caps=render(Path(temp),'dummy_source',tiny_nodal(),tiny_variant(),-.1)
            text=model.read_text()
        for i in range(3):
            water=block_fields(text,f'Water{i}');head=block_fields(text,f'Head{i}')
            for key in MATERIAL_FIELDS:
                self.assertIn(key,head,f'Head{i} missing material field {key}')
                self.assertEqual(float(head[key]),float(water[key]),f'Head{i}.{key} does not match Water{i}.{key}')
                self.assertEqual(float(head[key]),MATERIAL[key],f'Head{i}.{key} does not match the declared case material')


class Full94ElementHeadMaterialTests(unittest.TestCase):
    def test_head_material_mirrors_the_case_material(self):
        with tempfile.TemporaryDirectory() as temp:
            model,payload,storage=element_render(Path(temp),'dummy_source',tiny_nodal(),tiny_variant(),-.1)
            text=model.read_text()
        for i in range(3):
            head=block_fields(text,f'Head{i}')
            for key in MATERIAL_FIELDS:
                self.assertIn(key,head,f'Head{i} missing material field {key}')
                self.assertEqual(float(head[key]),MATERIAL[key],f'Head{i}.{key} does not match the declared case material')


if __name__=='__main__':unittest.main()
