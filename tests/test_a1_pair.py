import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hydrology.a1_pair import series_conductance,trial
from hydrology.column import ready


class SeriesInterfaceTests(unittest.TestCase):
    def test_two_half_resistances_and_area_scaling(self):
        self.assertAlmostEqual(series_conductance(.24,.048,'y'),.08)
        self.assertAlmostEqual(series_conductance(.72,.144,'x'),.24)
        self.assertAlmostEqual(series_conductance(.1,.4,'x',2,(.25,.75)),2/(.25/.1+.75/.4))
        # Arithmetic conductivity would be .144 rather than the series .08.
        self.assertNotAlmostEqual(series_conductance(.24,.048,'y'),(.24+.048)/2)

    def test_invalid_inputs_rejected_before_native_output(self):
        with tempfile.TemporaryDirectory() as temp,patch('hydrology.a1_pair.run_engine') as engine:
            for kwargs in [dict(axis='skew'),dict(steps=True),dict(steps=0),dict(layer_b=0),dict(layer_b=float('nan'))]:
                with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                    trial(Path(temp)/'unused',**kwargs)
            self.assertFalse((Path(temp)/'unused').exists())
            engine.assert_not_called()
        for axis,a,b in [('bad',1,1),('x',0,1),('y',1,float('inf'))]:
            with self.assertRaises(ValueError):
                series_conductance(a,b,axis)


@unittest.skipUnless(ready(),'Pinned OHQ binary required for actual pair dynamics.')
class NativePairTests(unittest.TestCase):
    def test_layer_interface_dynamics_and_endpoint_ledgers(self):
        with tempfile.TemporaryDirectory() as temp:
            r=trial(Path(temp)/'pair',axis='y',layer_b=.2,steps=50)
        self.assertTrue(r['passed'])
        self.assertAlmostEqual(r['conductance_m2_day'],.08)
        self.assertLess(r['maxima']['max_discrete_pressure_error_m'],1e-8)
        self.assertLess(r['maxima']['max_endpoint_cell_ledger_residual_m3'],1e-10)
        self.assertLess(r['max_continuous_head_error_m'],.002)
        self.assertAlmostEqual(r['raw']['head_0'][-1][1]-r['raw']['head_1'][-1][1],(1+1/50)**(-50),places=8)
        # Different pressure heads at equal centroids would omit gravity: z=+/-0.5 is retained.
        self.assertAlmostEqual(r['raw']['head_0'][-1][1]-r['raw']['pressure_head_0'][-1][1],.5,places=10)

    def test_reverse_flow_and_hydrostatic_invariants(self):
        with tempfile.TemporaryDirectory() as temp:
            reverse=trial(Path(temp)/'reverse',axis='x',steps=50,reverse=True)
            hydrostatic=trial(Path(temp)/'hydro',axis='y',steps=50,hydrostatic=True)
        self.assertTrue(reverse['passed'])
        self.assertLess(reverse['raw']['flow'][-1][1],0)
        self.assertTrue(hydrostatic['passed'])
        self.assertLess(hydrostatic['maxima']['max_hydrostatic_head_drift_m'],1e-8)


if __name__=='__main__':unittest.main()
