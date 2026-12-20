import math
from pathlib import Path
import tempfile
import unittest

from hydrology.a1_material import DEFAULT,reference
from hydrology.a1_unsaturated import inverse,capacity,initial_case,rk4_reference,trial
from hydrology.column import ready


class UnsaturatedReferenceTests(unittest.TestCase):
    def test_inverse_round_trip_and_independent_capacity_difference(self):
        for h in (-3.,-1.,-.1,-.01):
            w=reference(h,DEFAULT)['water_content']
            self.assertAlmostEqual(inverse(w,DEFAULT),h,places=10)
            eps=abs(h)*1e-5
            finite_difference=(reference(h+eps,DEFAULT)['water_content']-reference(h-eps,DEFAULT)['water_content'])/(2*eps)
            self.assertAlmostEqual(capacity(h,DEFAULT)/finite_difference,1,places=6)

    def test_reference_preserves_zero_gradient_and_total_water(self):
        materials=[dict(DEFAULT),dict(DEFAULT)]
        initial=[reference(-.5,p)['water_content'] for p in materials]
        heads=rk4_reference([0,.1,.2],materials,[0,0],initial,'x',.01)
        for pair in heads:
            for value in pair:self.assertAlmostEqual(value,-.5,places=12)
        materials,z,h,initial,duration=initial_case('x',.2)
        heads=rk4_reference([0,duration/2,duration],materials,z,initial,'x',duration/64)
        for pair in heads:
            mass=sum(reference(H-elev,p)['water_content'] for H,elev,p in zip(pair,z,materials))
            self.assertAlmostEqual(mass,sum(initial),places=13)
        self.assertGreater(heads[-1][0],h[0])
        self.assertLess(heads[-1][1],h[1])

    def test_domain_and_reference_time_guard(self):
        for w in (0,1,float('nan'),float('inf')):
            with self.assertRaises(ValueError):inverse(w,DEFAULT)
        for h in (0,1,float('nan')):
            with self.assertRaises(ValueError):capacity(h,DEFAULT)
        p,z,h,w,duration=initial_case('x',1)
        for times in ([1,2],[0,0],[0,float('nan')]):
            with self.assertRaises(ValueError):rk4_reference(times,p,z,w,'x',.01)


@unittest.skipUnless(ready(),'Pinned native console required.')
class NativeUnsaturatedTests(unittest.TestCase):
    def test_active_nonlinear_gravity_interface_against_refined_rk4(self):
        with tempfile.TemporaryDirectory() as temp:
            result=trial(Path(temp)/'pair',axis='y',layer_b=.2,steps=50)
        self.assertTrue(result['passed'])
        self.assertGreater(result['max_state_change_m'],.01)
        self.assertLess(result['max_continuous_head_error_m'],.001)
        self.assertLess(result['maxima']['reference_step_halving_max_head_difference_m'],1e-8)
        self.assertLess(result['maxima']['max_endpoint_cell_ledger_residual_m3'],1e-10)
        raw=result['raw']
        self.assertGreater(raw['Storage_0'][-1][1],raw['Storage_0'][0][1])
        self.assertLess(raw['flow'][-1][1],0)
        self.assertGreater(abs(raw['conductivity_y_0'][-1][1]-raw['conductivity_y_0'][0][1]),1e-8)
        self.assertTrue(all(v<-.0001 for t,v in raw['pressure_head_0']))


if __name__=='__main__':unittest.main()
