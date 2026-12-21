from pathlib import Path
import tempfile
import unittest

from hydrology.a1_elements import prepare
from hydrology.a1_material import DEFAULT
from hydrology.a1_element_unsaturated import state,five_point,residual_from_storage
from hydrology.a1_element_applied import render
from hydrology.column import ROOT


def fixture():
    g=prepare([[0.,0.],[1.,0.],[0.,1.]],[[0,1,2]],dict(yb=[3.9,5.]))
    v=dict(regions=[dict(area_m2=.5 if i==0 else 0.,native_material=dict(DEFAULT,aniso_ratio=3.)) for i in range(4)])
    return g,v


class UnsaturatedElementDerivativeTests(unittest.TestCase):
    def test_analytical_three_node_derivative_matches_independent_storage_probes(self):
        g,v=fixture();r=state(g,v,[-.5,-.4,-.2]);finite=five_point(g,v,r['storage_m3']);j=r['spatial_water_jacobian_per_day']
        error=max(abs(a-b) for row,ref in zip(j,finite) for a,b in zip(row,ref));scale=max(abs(x) for row in j for x in row)
        self.assertLess(error/scale,2e-6)
        for column in range(3):self.assertAlmostEqual(sum(row[column] for row in j),0.,places=12)
        reconstructed=residual_from_storage(g,v,r['storage_m3'])
        for a,b in zip(reconstructed,r['spatial_residual_m3_day']):self.assertAlmostEqual(a,b,places=12)

    def test_total_head_includes_gravity_and_constant_head_residual_is_zero(self):
        g,v=fixture();gravity=state(g,v,[-.5]*3)
        self.assertLess(gravity['spatial_residual_m3_day'][0],0.)
        self.assertGreater(gravity['spatial_residual_m3_day'][2],0.)
        hydrostatic=state(g,v,[-2.,-2.,-3.])
        self.assertLess(max(abs(x) for x in hydrostatic['spatial_residual_m3_day']),1e-14)

    def test_unsaturated_renderer_requires_candidate_and_matching_reference(self):
        g,v=fixture();r=state(g,v,[-.5]*3)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError,'candidate Full'):render(Path(temp),ROOT/'OpenHydroQual',g,v,heads=r['head_m'],candidate=False,pressure_domain='unsaturated',derivative_reference=r)
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);render(folder,ROOT/'OpenHydroQual',g,v,heads=r['head_m'],pressure_domain='unsaturated',derivative_reference=r)
            rows=(folder/'expected.txt').read_text().splitlines();self.assertEqual(len(rows),6)
            self.assertEqual(list(map(float,rows[-1].split())),r['head_m'])
        with self.assertRaises(ValueError):state(g,v,[-.01]*3)


if __name__=='__main__':unittest.main()
