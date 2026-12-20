from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hydrology.a1_steady_space import Kirchhoff,steady_shoot,trial
from hydrology.column import ready


class SteadyReferenceTests(unittest.TestCase):
    def test_constant_conductivity_continuum_interface_limit(self):
        with patch('hydrology.a1_steady_space.conductivity',return_value=1.):
            reference=Kirchhoff(.2,256)
        self.assertAlmostEqual(reference.flow,-.2/3,places=13)
        for x in (0,.1,.5,.75,1):
            resistance=min(x,.5)+max(x-.5,0)/.2
            self.assertAlmostEqual(reference.pressure(x),-.4+.2*resistance/3,places=12)

    def test_independent_discrete_shooting_constant_series_layers(self):
        nodes=[i/9 for i in range(10)]
        heads,q=steady_shoot(-.4,-.2,nodes,lambda j,h:1. if nodes[j]<.5 else .2,-.2/3)
        self.assertAlmostEqual(q,-.2/3,places=12)
        for x,h in zip(nodes,heads):
            resistance=min(x,.5)+max(x-.5,0)/.2
            self.assertAlmostEqual(h,-.4+.2*resistance/3,places=12)

    def test_transform_monotonicity_and_input_guards(self):
        reference=Kirchhoff(1,128)
        heads=[reference.pressure(x/10) for x in range(11)]
        self.assertTrue(all(a<b for a,b in zip(heads,heads[1:])))
        with self.assertRaises(ValueError):reference.pressure(1.1)
        with tempfile.TemporaryDirectory() as temp:
            for kwargs in [dict(cells=7),dict(axis='skew'),dict(contrast=0)]:
                with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):trial(Path(temp)/'unused',**kwargs)
            self.assertFalse((Path(temp)/'unused').exists())


@unittest.skipUnless(ready(),'Pinned OHQ binary required.')
class NativeSteadyTests(unittest.TestCase):
    def test_unsaturated_steady_interface_throughflow_and_ledgers(self):
        with tempfile.TemporaryDirectory() as temp:
            result=trial(Path(temp)/'steady',axis='x',contrast=.2,cells=8)
        self.assertTrue(result['passed'])
        self.assertLess(result['discrete_flow_m3_day'],0)
        self.assertLess(result['maxima']['max_native_discrete_head_error_m'],1e-8)
        self.assertLess(result['maxima']['max_cell_endpoint_ledger_residual_m3'],1e-9)
        raw=result['raw']
        self.assertGreater(raw['Storage_0'][-1][1],raw['Storage_0'][0][1])
        self.assertLess(raw['Storage_9'][-1][1],raw['Storage_9'][0][1])
        for j in range(9):self.assertAlmostEqual(raw[f'flow_{j}'][-1][1],result['discrete_flow_m3_day'],places=10)

    def test_vertical_hydrostatic_with_unsaturated_material_interface(self):
        with tempfile.TemporaryDirectory() as temp:
            result=trial(Path(temp)/'hydrostatic',axis='y',contrast=.2,cells=8)
        self.assertTrue(result['passed'])
        self.assertLess(result['maxima']['max_vertical_head_drift_m'],1e-8)
        self.assertLess(max(abs(v) for key,a in result['raw'].items() if key.startswith('flow_') for t,v in a),1e-9)


if __name__=='__main__':unittest.main()
