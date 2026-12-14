import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from hydrology.column import DEFAULT, initial_pressure, interpolate, ready
from hydrology.native_grid import grid_trial
from hydrology.polygon_diagnostic import render_sealed, sample_pressure, sealed_trial, theta_at_pressure
from validation.polygon_mesh import preflight
from validation.polygon_native import main


POLYGON = [(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)]
SPEC = dict(DEFAULT, formulation='cell_centred', depth_m=1.4, cells=7,
            rainfall_mm_h=0., rain_duration_h=0., duration_h=.25,
            output_interval_h=.05, solver_step_h=1/120)


class PolygonNativeAssemblyTests(unittest.TestCase):
    def test_failed_cli_run_is_retained_and_cannot_be_overwritten(self):
        with TemporaryDirectory() as folder:
            geometry, output = Path(folder)/'geometry.json', Path(folder)/'out.json'
            geometry.write_text(json.dumps({'polygon_m':POLYGON}))
            argv = [str(geometry),'--total-head-m','1.5','--output',str(output)]
            with patch('validation.polygon_native.sealed_trial',side_effect=ValueError('native failure')):
                with self.assertRaisesRegex(ValueError,'native failure'): main(argv)
            saved = output.read_bytes()
            self.assertEqual(json.loads(saved)['state'],'failed')
            with self.assertRaises(SystemExit): main(argv)
            self.assertEqual(output.read_bytes(),saved)

    def test_retention_inverse_covers_dry_transition_and_compression(self):
        for pressure in [-50., -2., -.1, -.001, 0., .5, 2.]:
            theta = theta_at_pressure(SPEC, pressure)
            self.assertAlmostEqual(initial_pressure(dict(SPEC, initial_theta=theta)), pressure, places=9)
        for value in [-10000., float('nan'), float('inf')]:
            with self.assertRaises(ValueError): theta_at_pressure(SPEC, value)

    def test_exact_storage_and_centroid_head_do_not_modify_stock_soil_physics(self):
        with TemporaryDirectory() as folder:
            model, mesh, initial, _ = render_sealed(folder, POLYGON, 4, 7, spec=SPEC, total_head_m=1.5)
            definitions = json.loads((Path(folder)/'polygon_sealed_components.json').read_text())
            self.assertEqual(definitions['Polygon Diagnostic Soil']['Storage']['initial_value_expression'], 'area*depth*theta')
            self.assertEqual(definitions['Polygon Diagnostic Soil']['head']['expression'], 'centroid_z+pressure_head')
            self.assertEqual(len(mesh['cells']), 21)
            self.assertEqual(model.read_text().count('create link;'), len(mesh['internal_faces']))
            self.assertTrue(all(abs(v-1.5)<1e-10 for k,v in initial.items() if k.startswith('head_')))
            expected = sum(c['area_m2']*theta_at_pressure(SPEC,1.5-c['centroid_m'][1]) for c in mesh['cells'])
            self.assertAlmostEqual(sum(v for k,v in initial.items() if k.startswith('storage_')),expected)

    def test_unsafe_skew_transients_rain_and_overbudget_geometry_are_blocked(self):
        with TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError,'Skew-face'): render_sealed(folder,POLYGON,4,7,spec=SPEC)
            with self.assertRaisesRegex(ValueError,'zero rainfall'): render_sealed(folder,POLYGON,4,7,spec=dict(SPEC,rainfall_mm_h=1))
            with self.assertRaisesRegex(ValueError,'300-active'): render_sealed(folder,POLYGON,8,56,spec=SPEC,total_head_m=1.5)

    def test_sampler_reproduces_affine_pressure_without_silent_boundary_clamping(self):
        mesh = preflight(POLYGON, 4, 7)
        pressures = [2*c['centroid_m'][0]-3*c['centroid_m'][1]+.7 for c in mesh['cells']]
        for point in [(.3,.4),(.7,.55),(1.3,.17)]:
            result = sample_pressure(mesh,pressures,point)
            self.assertFalse(result['extrapolated'])
            self.assertAlmostEqual(result['pressure_head_m'],2*point[0]-3*point[1]+.7)
            self.assertAlmostEqual(sum(result['weights']),1.)
        with self.assertRaisesRegex(ValueError,'extrapolation'): sample_pressure(mesh,pressures,(0.,0.))
        result = sample_pressure(mesh,pressures,(0.,0.),allow_extrapolation=True)
        self.assertTrue(result['extrapolated'])
        self.assertAlmostEqual(result['pressure_head_m'],.7)
        with self.assertRaisesRegex(ValueError,'outside'): sample_pressure(mesh,pressures,(1.9,1.))
        with self.assertRaisesRegex(ValueError,'finite'): sample_pressure(mesh,[math.nan]*len(pressures),(.3,.4))


@unittest.skipUnless(ready(), 'Build the pinned console for native polygon checks.')
class PolygonNativeEngineTests(unittest.TestCase):
    def test_clipped_cells_preserve_compressive_and_unsaturated_hydrostatic_states(self):
        with TemporaryDirectory() as folder:
            for head in [-1.,1.5]:
                result = sealed_trial(Path(folder)/str(head),POLYGON,4,7,spec=SPEC,total_head_m=head)
                self.assertLess(result['water_balance_max_residual_m3'],1e-10)
                self.assertLess(result['max_head_drift_m'],1e-8)
                self.assertLess(result['max_face_flow_m3_day'],1e-8)

    def test_rectangle_matches_existing_native_grid_without_changing_flow_equations(self):
        spec = dict(SPEC,depth_m=1.,cells=2)
        with TemporaryDirectory() as folder:
            polygon = sealed_trial(Path(folder)/'polygon',[(0,0),(0,1),(1,1),(1,0)],2,2,spec=spec)
            grid = grid_trial(Path(folder)/'grid',spec,[0.,0.],width_m=1.,column_cells=[2,2],lateral_conductivity='arithmetic')
            for cell in polygon['mesh']['cells']:
                i,j = cell['column'],1-cell['layer_from_base']
                for row in grid['histories'][i]:
                    for name,key in [('pressure','pressure_head_m'),('theta','theta')]:
                        actual = interpolate(polygon['raw'][f'{name}_{cell["id"]}'],row['time_h'])
                        self.assertAlmostEqual(actual,row[key][j],delta=1e-7)
            self.assertLess(polygon['water_balance_max_residual_m3'],1e-10)


if __name__ == '__main__': unittest.main()
