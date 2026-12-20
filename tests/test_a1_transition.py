import math
from pathlib import Path
import tempfile
import unittest

from hydrology.a1_material import reference
from hydrology.a1_transition import P,W_TOL,inverse_total,TravelReference,event_time,run
from hydrology.column import ready


class TransitionReferenceTests(unittest.TestCase):
    def test_total_storage_inverse_and_singular_conditioning(self):
        for h in (-.1,-.01,.01,.1,1.):
            self.assertAlmostEqual(inverse_total(reference(h,P)['water_content']),h,places=10)
        sat=P['porosity']*P['maximum_saturation']
        negative=abs(inverse_total(sat-W_TOL));positive=inverse_total(sat+W_TOL)
        self.assertGreater(negative,100*positive)
        self.assertAlmostEqual(positive,W_TOL/P['specific_storage'],places=12)

    def test_travel_endpoints_saturated_branch_and_axis_scaling(self):
        for direction in ('wet','dry'):
            y=TravelReference(direction,'y',256);x=TravelReference(direction,'x',256)
            self.assertAlmostEqual(x.duration*3,y.duration,places=11)
            self.assertAlmostEqual(inverse_total(y.water_at(0)),y.initial,places=11)
            self.assertAlmostEqual(inverse_total(y.water_at(y.duration)),y.target,places=10)
            self.assertAlmostEqual(y.water_at(y.event_time),y.sat,places=13)
            t=y.event_time+y.tpos/2 if direction=='wet' else y.tpos/2
            elapsed=t-y.event_time if direction=='wet' else t
            start=0 if direction=='wet' else y.initial
            expected=y.boundary+(start-y.boundary)*math.exp(-y.gsat*elapsed/P['specific_storage'])
            self.assertAlmostEqual(inverse_total(y.water_at(t)),expected,places=11)

    def test_event_interpolation_and_guards(self):
        self.assertAlmostEqual(event_time([0,1],[.3,.5],.4),.5,places=14)
        self.assertAlmostEqual(event_time([0,1],[.5,.3],.4),.5)
        with self.assertRaises(ValueError):event_time([0,1],[.1,.2],.4)
        with tempfile.TemporaryDirectory() as temp:
            for kwargs in [dict(axis='skew'),dict(steps=1),dict(direction='unknown')]:
                with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):run(Path(temp)/'unused',**kwargs)
            self.assertFalse((Path(temp)/'unused').exists())


@unittest.skipUnless(ready(),'Pinned OHQ console required.')
class NativeTransitionTests(unittest.TestCase):
    def test_forced_crossing_retains_conditioning_band_and_water_ledger(self):
        with tempfile.TemporaryDirectory() as temp:
            r=run(Path(temp)/'forced',direction='wet',steps=50,coupled=False)
        self.assertTrue(r['passed'])
        self.assertLess(r['maxima']['water_error'],W_TOL)
        self.assertTrue(r['criteria']['conditioning_band'])
        self.assertLess(r['event_error_fraction'],1e-10)
        self.assertLess(min(v for t,v in r['raw']['pressure']),0)
        self.assertGreater(max(v for t,v in r['raw']['pressure']),0)

    def test_coupled_drying_reference_event_and_refined_water_error(self):
        with tempfile.TemporaryDirectory() as temp:
            r=run(Path(temp)/'dry',direction='dry',axis='y',steps=200,coupled=True)
        self.assertTrue(r['passed'])
        self.assertLess(r['maxima']['water_error'],1e-5)
        self.assertLess(r['event_error_fraction'],.01)
        self.assertLess(r['maxima']['reference_resolution_water_difference'],1e-9)
        self.assertTrue(all(v<0 for t,v in r['raw']['flow']))
        self.assertAlmostEqual(r['raw']['bath_head'][-1][1],-.2,places=12)


if __name__=='__main__':unittest.main()
