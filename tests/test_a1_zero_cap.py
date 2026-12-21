from pathlib import Path
import tempfile
import unittest
from hydrology.a1_zero_cap import head_from_water,specification,W_TOL
from hydrology.a1_node_cap import render
from hydrology.a1_material import DEFAULT,reference
from hydrology.column import ROOT


class ZeroCapConditioningTests(unittest.TestCase):
    def test_saturation_band_exposes_inverse_conditioning(self):
        w=reference(0.,DEFAULT)['water_content'];lo=head_from_water(w-W_TOL,DEFAULT);hi=head_from_water(w+W_TOL,DEFAULT)
        self.assertEqual(head_from_water(w,DEFAULT),0.);self.assertLess(lo,-1e-6);self.assertGreater(hi,0.)
        self.assertGreater(hi-lo,1e-6)

    def test_nonunit_physical_volume_and_no_nonsmooth_jacobian_claim(self):
        s=specification(DEFAULT,.37,'activation')
        self.assertAlmostEqual(s['cap'],.37*reference(0.,DEFAULT)['water_content'])
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);model,_=render(folder,ROOT/'OpenHydroQual','activation',50,custom_spec=s,write_jacobian_reference=False)
            self.assertIn('area='+format(.37,'.17g'),model.read_text())
            self.assertFalse((folder/'expected.txt').exists())

    def test_release_uses_withdrawal_from_the_physical_cap(self):
        s=specification(DEFAULT,.37,'release')
        self.assertEqual(s['initial'],s['cap']);self.assertEqual(s['h0'],0.);self.assertLess(s['rain'],0.)
        with self.assertRaises(ValueError):specification(DEFAULT,0.,'activation')


if __name__=='__main__':unittest.main()
