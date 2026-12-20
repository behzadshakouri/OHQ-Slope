import math
from pathlib import Path
import tempfile
import unittest

from hydrology.a1_spatial import eigenmode,mode_average,backward_euler,rk4,trial
from hydrology.column import ready


class SpatialReferenceTests(unittest.TestCase):
    def test_uniform_cosine_cell_average(self):
        mode=eigenmode(1.)
        self.assertEqual(mode['left_wave'],math.pi)
        for a,b in [(0,.1),(.45,.55),(.75,1)]:
            expected=(math.sin(math.pi*b)-math.sin(math.pi*a))/(math.pi*(b-a))
            self.assertAlmostEqual(mode_average(a,b,mode),expected,places=13)

    def test_layer_mode_head_flux_and_zero_mean(self):
        mode=eigenmode(.2);a,b=mode['left_amplitude'],mode['right_amplitude']
        k1,k2=mode['left_wave'],mode['right_wave']
        self.assertAlmostEqual(a*math.cos(k1/2),b*math.cos(k2/2),places=13)
        self.assertAlmostEqual(-a*k1*math.sin(k1/2),.2*b*k2*math.sin(k2/2),places=13)
        self.assertAlmostEqual(mode_average(0,1,mode),0,places=13)
        self.assertAlmostEqual(k1*k1,.2*k2*k2,places=13)

    def test_independent_linear_references_against_two_storage_solution(self):
        initial=[2.5,1.5];capacity=[1.,2.];g=[3.];dt=.1
        mean=sum(c*h for c,h in zip(capacity,initial))/sum(capacity)
        difference=1/(1+4.5*dt)
        expected=[mean+2/3*difference,mean-1/3*difference]
        implicit=backward_euler(initial,capacity,g,dt)
        for a,b in zip(implicit,expected):self.assertAlmostEqual(a,b,places=13)
        explicit=rk4([0,.1,.2],initial,capacity,g,.0005)
        exact=[mean+2/3*math.exp(-.9),mean-1/3*math.exp(-.9)]
        for a,b in zip(explicit[-1],exact):self.assertAlmostEqual(a,b,places=12)
        self.assertAlmostEqual(sum(c*h for c,h in zip(capacity,explicit[-1])),5.5,places=12)

    def test_invalid_geometry_before_output_creation(self):
        with tempfile.TemporaryDirectory() as temp:
            for kwargs in [dict(cells=7),dict(axis='skew'),dict(contrast=0),dict(contrast=float('nan'))]:
                with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                    trial(Path(temp)/'unused',**kwargs)
            self.assertFalse((Path(temp)/'unused').exists())


@unittest.skipUnless(ready(),'Pinned OHQ console required.')
class NativeSpatialTests(unittest.TestCase):
    def test_layered_grid_native_implementation_mass_and_spatial_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            r=trial(Path(temp)/'grid',axis='y',contrast=.2,cells=8)
        self.assertTrue(r['passed'])
        self.assertLess(r['maxima']['max_native_BE_head_error_m'],1e-8)
        self.assertLess(r['maxima']['max_endpoint_cell_ledger_residual_m3'],1e-9)
        self.assertLess(r['max_spatial_head_error_m'],.001)
        self.assertGreater(r['max_native_time_head_error_m'],0)
        self.assertAlmostEqual(r['raw']['head_0'][-1][1]-r['raw']['pressure_head_0'][-1][1],1/16,places=10)


if __name__=='__main__':unittest.main()
