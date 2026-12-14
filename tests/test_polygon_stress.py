import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hydrology.column import DEFAULT,ready
from hydrology.polygon_rainfall import rainfall_trial
from validation.polygon_mesh import preflight
from validation.polygon_stress import operator_audit,native_extremum_check,stress_summary

POLYGON=[(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)]


class PolygonStressAlgebraTests(unittest.TestCase):
    def test_rectangle_is_positive_and_conservative_but_skew_operator_has_witness(self):
        rectangle=operator_audit(preflight([(0,0),(0,1),(1,1),(1,0)],2,2))
        self.assertTrue(rectangle['nonnegative_off_diagonals'])
        self.assertEqual(rectangle['outside_one_hop_entries'],0)
        skew=operator_audit(preflight(POLYGON,4,7,convex_cells=True))
        self.assertFalse(skew['nonnegative_off_diagonals'])
        self.assertLess(skew['witness']['initial_receiver_head_derivative_per_day'],0.)
        self.assertGreater(skew['outside_one_hop_entries'],0)
        self.assertLess(skew['constant_head_residual_per_day'],1e-10)
        self.assertLess(skew['volume_weighted_conservation_residual'],1e-10)
        # At a nonnegative unit pulse, the receiver is initially zero but falls.
        i,j=skew['witness']['receiver_cell'],skew['witness']['donor_cell']
        self.assertLess(skew['operator_per_day'][i][j],0.)

    def test_failed_native_run_is_not_summarized_as_a_successful_stress_case(self):
        result=stress_summary(dict(state='failed',passed=False,error='time limit'))
        self.assertEqual(result['state'],'failed')
        self.assertFalse(result['accounting_passed'])

    def test_nonfinite_or_misaligned_saved_histories_are_rejected_before_scoring(self):
        for raw in [dict(storage_0=[(0.,0.),(1.,float('nan'))]),
                    dict(storage_0=[(0.,0.),(1.,1.)],head_0=[(0.,0.),(.5,1.)]),
                    dict(storage_0=[(0.,0.),(.5,1.)])]:
            result=stress_summary(dict(state='completed',passed=True,spec=dict(DEFAULT,duration_h=1.),mesh={},raw=raw))
            self.assertEqual(result['state'],'failed')
            self.assertFalse(result['accounting_passed'])


@unittest.skipUnless(ready(),'Build pinned OHQ for native polygon stress checks.')
class PolygonStressNativeTests(unittest.TestCase):
    def test_native_orthogonal_positive_control_preserves_the_lower_bound(self):
        mesh=preflight([(0,0),(0,1),(1,1),(1,0)],2,2)
        with TemporaryDirectory() as folder:r=native_extremum_check(folder,mesh)
        self.assertFalse(r['lower_bound_violated'])
        self.assertLess(r['water_balance_residual_m3'],1e-10)

    def test_native_linear_undershoot_is_conservative_and_survives_step_refinement(self):
        mesh=preflight(POLYGON,4,7,convex_cells=True)
        with TemporaryDirectory() as folder:
            for step in [30,15]:
                r=native_extremum_check(Path(folder)/str(step),mesh,step_seconds=step)
                self.assertTrue(r['lower_bound_violated'])
                self.assertGreater(r['undershoot_m'],1e-7)
                self.assertLess(r['water_balance_residual_m3'],1e-10)
                self.assertLess(r['maximum_limiter_rate_change_m3_day'],1e-12)
                self.assertLess(r['maximum_independent_BE_head_residual_m'],1e-9)

    def test_constitutive_audit_detects_perturbed_head_without_mutating_input(self):
        spec=dict(DEFAULT,formulation='cell_centred',surface_boundary='reviewed_infiltration',
                  rainfall_mm_h=1.,rain_duration_h=.25,duration_h=.25,solver_step_h=1/120)
        with TemporaryDirectory() as folder:r=rainfall_trial(folder,POLYGON,4,7,spec=spec)
        before=copy.deepcopy(r);summary=stress_summary(r)
        self.assertTrue(summary['constitutive_checks_passed'])
        self.assertTrue(summary['accounting_passed'])
        self.assertIn('changed_samples',summary['limiter'])
        self.assertEqual(r,before)
        t,v=r['raw']['head_0'][-1];r['raw']['head_0'][-1]=(t,v+.01)
        self.assertFalse(stress_summary(r)['constitutive_checks_passed'])


if __name__=='__main__':unittest.main()
