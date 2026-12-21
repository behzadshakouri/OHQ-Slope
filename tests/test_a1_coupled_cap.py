from pathlib import Path
import tempfile
import unittest
from hydrology.a1_coupled_cap import control,render,BASE,GAP
from hydrology.a1_elements import mesh
from hydrology.a1_material import DEFAULT
from hydrology.column import ROOT


class CoupledCapRenderTests(unittest.TestCase):
    def test_synthetic_caps_are_explicit_and_separate_from_source_caps(self):
        g=mesh(8,4,dict(H=5.7,XR=16.9,XS=7.,x_min=.4,x_max=16.6,yb=[3.9,5.]));q=[0.]*len(g['nodes_m']);q[-1]=7.02;r=dict(geometry=g,rain_total_m3_day=q,pressure_caps={str(len(q)-1):dict(role='crest',head_cap_m=.4)})
        v=dict(regions=[dict(native_material=dict(DEFAULT),area_m2=0.) for _ in range(4)]);a,d,caps=control(r,v)
        self.assertEqual(caps,{len(q)-1:GAP});self.assertAlmostEqual(d,.003/(q[-1]/a['capacity_m2'][-1]))
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);model,declared,_,_,_=render(folder,ROOT/'OpenHydroQual',r,v,50)
            self.assertEqual(declared['head_0'],BASE);self.assertTrue((folder/'synthetic_cap_scope.json').exists());self.assertTrue((folder/'uncoupled_spatial_expected.txt').exists());self.assertFalse((folder/'expected.txt').exists())
            self.assertIn('source_cap_values_replaced', (folder/'synthetic_cap_scope.json').read_text())


if __name__=='__main__':unittest.main()
