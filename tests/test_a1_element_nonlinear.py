import math
import unittest
from hydrology.a1_elements import prepare
from hydrology.a1_material import DEFAULT
from hydrology.a1_element_nonlinear import rk_step,WaterReference,control


class ConservedWaterReferenceTests(unittest.TestCase):
    def test_rk4_conserves_exchange_and_has_fourth_order_on_exact_decay(self):
        rate=lambda x:[-x[0],x[0]]
        one=rk_step([1.,0.],.5,rate);half=rk_step(rk_step([1.,0.],.25,rate),.25,rate)
        self.assertAlmostEqual(sum(one),1.,places=14);self.assertAlmostEqual(sum(half),1.,places=14)
        self.assertGreater(abs(one[0]-math.exp(-.5))/abs(half[0]-math.exp(-.5)),15.)

    def test_partial_time_evaluation_and_water_invariant(self):
        g=prepare([[0.,0.],[1.,0.],[0.,1.]],[[0,1,2]],dict(yb=[3.9,5.]))
        v=dict(regions=[dict(native_material=dict(DEFAULT)) for _ in range(4)])
        initial,duration=control(g,v);coarse=WaterReference(g,v,duration,64);fine=WaterReference(g,v,duration,128)
        water,h=coarse.at(duration*.3767);_,hf=fine.at(duration*.3767)
        self.assertLess(abs(sum(water)-sum(initial['storage_m3'])),1e-12)
        self.assertLess(max(abs(a-b) for a,b in zip(h,hf)),1e-8)
        self.assertLess(coarse.max_mass_error,1e-12)
        with self.assertRaises(ValueError):fine.at(-1.)


if __name__=='__main__':unittest.main()
