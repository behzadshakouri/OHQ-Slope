import copy
import json
from pathlib import Path
import tempfile
import unittest

from hydrology.a1_elements import prepare
from hydrology.a1_element_applied import render
from hydrology.a1_material import DEFAULT,TEMPLATE
from hydrology.column import ROOT


def fixture():
    g=prepare([[0.,0.],[1.,0.],[0.,1.]],[[0,1,2]],dict(yb=[3.9,5.]))
    v=dict(regions=[dict(area_m2=.5 if i==0 else 0.,native_material=dict(DEFAULT,layer_multiplier=.5 if i==0 else 1.)) for i in range(4)])
    return g,v


class AppliedElementTests(unittest.TestCase):
    def test_physical_soil_laws_and_single_triangle_multiplier(self):
        g,v=fixture()
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);model=render(folder,ROOT/'OpenHydroQual',g,v);c=json.loads((folder/'element_soil_components.json').read_text());initial=json.loads((folder/'initial.json').read_text())
            original=json.loads(TEMPLATE.read_text())['A1 Reference Soil']
            for key in ('Storage','pressure_head','head','conductivity_y'):self.assertEqual(c['A1 Element Node 0'][key],original[key])
            self.assertIn('tri_mean_0',c['A1 Element Node 0']);self.assertEqual(c['A1 Element Edge 0']['flow']['expression'],'algebraic_flux')
            text=model.read_text();self.assertNotIn('head=10',text)
            nodes=[line for line in text.splitlines() if line.startswith('create block;')]
            self.assertTrue(all('layer_multiplier=1,' in line for line in nodes))
            self.assertIn('layer_multiplier=0.5',text)
            self.assertEqual(initial['capacity_m2'],[.001/6]*3)
            self.assertAlmostEqual(initial['stiffness_m2_day'][0][0],.12)

    def test_custom_heads_and_pinned_branch_preserve_physical_initial_state(self):
        g,v=fixture()
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);model=render(folder,ROOT/'OpenHydroQual',g,v,heads=[10.,10.001,10.],candidate=False)
            self.assertNotIn('water_jacobian_assembly',model.read_text())
            self.assertEqual(json.loads((folder/'initial.json').read_text())['head_m'],[10.,10.001,10.])
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,'positive pressure'):render(Path(temp),ROOT/'OpenHydroQual',g,v,heads=[1.,1.,1.])

    def test_inconsistent_nodal_material_is_rejected(self):
        g,v=fixture();v['regions'][1]['native_material']['porosity']=.5
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,'common'):render(Path(temp),ROOT/'OpenHydroQual',g,v)


if __name__=='__main__':unittest.main()
