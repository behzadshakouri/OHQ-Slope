import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hydrology.column import DEFAULT, ready, interpolate
from hydrology.polygon_flux import reconstruction, frozen_head_trial
from hydrology.polygon_diagnostic import sealed_trial
from validation.polygon_mesh import preflight


POLYGON=[(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)]
SPEC=dict(DEFAULT,formulation='cell_centred',rainfall_mm_h=0.,rain_duration_h=0.,
          duration_h=.25,solver_step_h=1/120)


class PolygonFluxGeometryTests(unittest.TestCase):
    def test_skew_correction_cancels_affine_cross_face_error_and_preserves_pairing(self):
        mesh=preflight(POLYGON,4,7)
        coefficients=reconstruction(mesh)
        for gx,gz in [(1,0),(0,1),(.7,-.4)]:
            heads=[gx*c['centroid_m'][0]+gz*c['centroid_m'][1]+2 for c in mesh['cells']]
            ledger=[0.]*len(heads)
            for face in coefficients['faces']:
                a,b=face['cells']
                corrected=face['face_area']/face['normal_distance']*(heads[a]-heads[b]+gx*face['tangent_x']+gz*face['tangent_z'])
                exact=-face['face_area']*(gx*face['normal'][0]+gz*face['normal'][1])
                self.assertAlmostEqual(corrected,exact,places=12)
                ledger[a]-=corrected;ledger[b]+=corrected
            self.assertAlmostEqual(math.fsum(ledger),0.,places=12)

    def test_rank_deficiency_is_reported_and_orthogonal_correction_is_zero(self):
        with self.assertRaisesRegex(ValueError,'Rank-deficient'):
            reconstruction(preflight([(0,0),(0,1),(1,0)],4,4))
        coefficients=reconstruction(preflight([(0,0),(0,1),(1,1),(1,0)],2,2))
        self.assertTrue(all(abs(f['tangent_x'])+abs(f['tangent_z'])<1e-12 for f in coefficients['faces']))


@unittest.skipUnless(ready(),'Build the pinned console for native corrected-flux checks.')
class PolygonFluxNativeTests(unittest.TestCase):
    def test_native_gradients_and_fluxes_reproduce_affine_fields_not_supplied_gradients(self):
        mesh=preflight(POLYGON,4,7)
        with TemporaryDirectory() as folder:
            for gx,gz in [(1,0),(0,1),(.7,-.4),(0,0)]:
                heads=[2+gx*c['centroid_m'][0]+gz*c['centroid_m'][1] for c in mesh['cells']]
                result=frozen_head_trial(Path(folder)/f'{gx}_{gz}',mesh,heads,conductivity=.3)
                for k in range(len(heads)):
                    for prefix,target in [('gradient_x',gx),('gradient_z',gz)]:
                        self.assertLess(max(abs(v-target) for _,v in result['raw'][f'{prefix}_{k}'][1:]),1e-10)
                for k,face in enumerate(result['geometry']['faces']):
                    expected=-.3*face['face_area']*(gx*face['normal'][0]+gz*face['normal'][1])
                    self.assertLess(max(abs(v-expected) for _,v in result['raw'][f'darcy_flux_{k}'][1:]),1e-10)

    def test_corrected_soil_preserves_hydrostatics_and_applied_flow_closes_cell_ledgers(self):
        with TemporaryDirectory() as folder:
            equilibrium=sealed_trial(Path(folder)/'equilibrium',POLYGON,4,7,spec=SPEC,total_head_m=1.5,
                                     flux_formulation='corrected_diagnostic')
            self.assertLess(equilibrium['max_head_drift_m'],1e-8)
            self.assertLess(equilibrium['max_face_flow_m3_day'],1e-8)
            dynamic=sealed_trial(Path(folder)/'dynamic',POLYGON,4,7,spec=SPEC,
                                 flux_formulation='corrected_diagnostic')
            self.assertLess(dynamic['water_balance_max_residual_m3'],1e-10)
            self.assertLess(dynamic['per_cell_endpoint_ledger_max_residual_m3'],1e-10)
            self.assertGreater(max(abs(series[-1][1]-series[0][1]) for name,series in dynamic['raw'].items()
                                   if name.startswith('theta_')),1e-5)
            self.assertTrue(all(SPEC['theta_res']<value<1 for name,series in dynamic['raw'].items()
                                if name.startswith('theta_') for _,value in series))

    def test_corrected_and_original_rectangle_have_identical_native_transients(self):
        polygon=[(0,0),(0,1),(1,1),(1,0)]
        with TemporaryDirectory() as folder:
            stock=sealed_trial(Path(folder)/'stock',polygon,2,2,spec=SPEC)
            corrected=sealed_trial(Path(folder)/'corrected',polygon,2,2,spec=SPEC,
                                    flux_formulation='corrected_diagnostic')
            for k in range(4):
                for t,value in stock['raw'][f'pressure_{k}']:
                    self.assertAlmostEqual(value,interpolate(corrected['raw'][f'pressure_{k}'],t),delta=1e-8)


if __name__=='__main__':unittest.main()
