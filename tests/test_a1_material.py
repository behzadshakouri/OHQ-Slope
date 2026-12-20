import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hydrology.a1_material import DEFAULT,reference,from_a1_parameters,evaluate
from hydrology.column import ready


class MaterialTests(unittest.TestCase):
    def test_saturated_limits_and_compressible_storage(self):
        material=dict(DEFAULT,porosity=.4,specific_storage=.002,
                      K_sat_original=.3,layer_multiplier=2,aniso_ratio=4)
        a,b=reference(0,material),reference(2,material)
        self.assertAlmostEqual(a['theta'],.4*.92)
        self.assertEqual(a['theta'],b['theta'])
        self.assertAlmostEqual(b['water_content']-a['water_content'],.004)
        self.assertAlmostEqual(b['conductivity_y'],.6)
        self.assertAlmostEqual(b['conductivity_x'],2.4)

    def test_explicit_units_and_independent_exponents(self):
        material=from_a1_parameters(dict(Ks=.02,por=.4,Ka=3),.7)
        self.assertEqual(material['K_sat_original'],.48)
        self.assertAlmostEqual(material['alpha'],.24*9.81)
        self.assertEqual(material['m'],.63)
        self.assertNotEqual(material['m'],1-1/material['n'])
        wet=reference(-.01,material);dry=reference(-10,material)
        self.assertLess(dry['theta'],wet['theta'])
        self.assertLess(dry['conductivity_y'],wet['conductivity_y'])
        self.assertAlmostEqual(dry['conductivity_x']/dry['conductivity_y'],3)
        self.assertEqual(dry['water_content'],dry['theta'])

    def test_invalid_domain_rejected_before_native_launch(self):
        with tempfile.TemporaryDirectory() as temp,patch('hydrology.a1_material.run_engine') as engine:
            for head in (float('nan'),float('inf'),True):
                with self.assertRaises(ValueError):
                    evaluate(Path(temp)/'unused',[dict(head_m=head,material=DEFAULT)])
            for key,value in [('m',1),('porosity',1),('specific_storage',0),('aniso_ratio',-1)]:
                with self.assertRaises(ValueError):
                    reference(0,dict(DEFAULT,**{key:value}))
            engine.assert_not_called()
            self.assertFalse((Path(temp)/'unused').exists())

    def test_existing_runs_are_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(FileExistsError):
                evaluate(Path(temp),[dict(head_m=0,material=DEFAULT)])


@unittest.skipUnless(ready(),'Pinned OHQ console is required for material JSON parity.')
class NativeMaterialTests(unittest.TestCase):
    def test_suction_zero_pressure_and_positive_storage_in_native_json(self):
        states=[]
        for m in (.45,.63):
            for head in (-100.,-2.,-.001,0.,.001,2.):
                states.append(dict(head_m=head,material=dict(DEFAULT,m=m,aniso_ratio=3,layer_multiplier=.4)))
        with tempfile.TemporaryDirectory() as temp:
            result=evaluate(Path(temp)/'points',states)
        self.assertTrue(result['passed'])
        self.assertLess(result['maximum_absolute_error']['pressure_head'],1e-8)
        self.assertEqual(result['maximum_absolute_error']['Storage'],0)
        for state in result['states']:
            if state['input']['head_m']>=0:
                self.assertAlmostEqual(state['native']['conductivity_y'],.24*.4,places=10)


if __name__=='__main__':unittest.main()
