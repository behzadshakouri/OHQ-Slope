import math
import unittest
from hydrology.a1_material import DEFAULT
from hydrology.a1_crest_cap import specification,continuous,backward_euler


def variant():
    return dict(crest_pressure_cap_m=.4,regions=[dict(native_material=dict(DEFAULT,K_sat_original=.6)) for _ in range(4)])


class CrestCapReferenceTests(unittest.TestCase):
    def test_incompatible_activation_fixture_is_rejected(self):
        bad=variant()
        for region in bad['regions']:region['native_material']['K_sat_original']=.24
        with self.assertRaisesRegex(ValueError,'activation threshold'):specification(bad,'rain_to_cap')

    def test_cap_activation_is_continuous_and_has_rain_slope(self):
        s=specification(variant(),'rain_to_cap');threshold=s['cap']-s['rain']/s['g']
        self.assertAlmostEqual(continuous(s,s['event']),threshold)
        epsilon=1e-10
        self.assertAlmostEqual((continuous(s,s['event']+epsilon)-continuous(s,s['event']-epsilon))/(2*epsilon),s['rain']/s['capacity'],delta=.001)
        self.assertAlmostEqual(continuous(s,0),s['initial'])

    def test_implicit_step_solves_both_complementarity_branches(self):
        s=specification(variant(),'rain_to_cap')
        for dt in (s['event']/2,s['event']*2):
            h=backward_euler(s,s['initial'],dt)
            infiltration=min(s['rain'],s['g']*(s['cap']-h))
            self.assertAlmostEqual(s['capacity']*(h-s['initial']),dt*infiltration,places=14)
            excess=s['rain']-infiltration;face=h+infiltration/s['g']
            self.assertLessEqual(face,s['cap']+1e-14);self.assertAlmostEqual(excess*(s['cap']-face),0.,places=14)

    def test_zero_rain_relief_drains_to_excess_without_rain_input(self):
        s=specification(variant(),'zero_rain_relief')
        self.assertEqual(s['rain'],0.)
        self.assertAlmostEqual(continuous(s,s['duration']),s['cap']+.1*math.exp(-4))
        h=backward_euler(s,s['initial'],s['tau'])
        self.assertLess(h,s['initial']);self.assertGreater(h,s['cap'])

    def test_cell_pressure_and_boundary_cap_have_distinct_elevations(self):
        s=specification(variant(),'rain_to_cap')
        self.assertEqual(s['volume'],.5);self.assertAlmostEqual(s['distance'],.25)
        self.assertAlmostEqual(s['cap']-s['centre'],.65)
        self.assertAlmostEqual(s['cap']-s['crest'],.4)


if __name__=='__main__':unittest.main()
