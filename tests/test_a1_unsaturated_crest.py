import copy
import unittest
from hydrology.a1_material import DEFAULT,reference
from hydrology.a1_unsaturated_crest import specification,infiltration,TravelReference,implicit_step


def fixture():return specification(dict(crest_pressure_cap_m=.4,regions=[dict(native_material=dict(DEFAULT,K_sat_original=.6)) for _ in range(4)]))


class DryCapReferenceTests(unittest.TestCase):
    def test_travel_inverse_and_nested_resolution(self):
        s=fixture();coarse=TravelReference(s,128);fine=TravelReference(s,256)
        self.assertAlmostEqual(fine.head(0),-1.,places=12);self.assertAlmostEqual(fine.head(fine.duration),-.8)
        for fraction in (.1,.5,.9):self.assertLess(abs(coarse.head(fine.duration*fraction)-fine.head(fine.duration*fraction)),1e-8)
        self.assertLess(fine.head(fine.duration*.5),-.8);self.assertGreater(fine.head(fine.duration*.5),-1.)

    def test_implicit_reference_matches_conserved_water_equation(self):
        s=fixture();dt=TravelReference(s,64).duration/100;h=implicit_step(-1.,dt,s)
        change=s['volume']*(reference(h,s['material'])['water_content']-reference(-1.,s['material'])['water_content'])
        self.assertAlmostEqual(change,dt*infiltration(h,s),places=14)
        self.assertGreater(h,-1.);self.assertLess(h,-.95)

    def test_reference_rejects_wrong_domain_or_inactive_cap(self):
        s=fixture();bad=copy.deepcopy(s);bad['target_pressure']=.1
        with self.assertRaisesRegex(ValueError,'negative'):TravelReference(bad,64)
        bad=copy.deepcopy(s);bad['material']['K_sat_original']=1e6
        with self.assertRaisesRegex(ValueError,'cap-limited'):TravelReference(bad,64)
        with self.assertRaisesRegex(ValueError,'bracket'):implicit_step(-1.,100.,s)


if __name__=='__main__':unittest.main()
