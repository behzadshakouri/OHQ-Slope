import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from hydrology.column import DEFAULT, ready, interpolate
from hydrology.native_grid import grid_trial
from hydrology.polygon_diagnostic import sealed_trial
from hydrology.polygon_rainfall import boundary_roles, render_rainfall, rainfall_trial
from validation.polygon_mesh import preflight
from validation.polygon_rainfall import main,boundary_capacity_check

POLYGON=[(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)]
SPEC=dict(DEFAULT,formulation='cell_centred',surface_boundary='reviewed_infiltration',
          rainfall_mm_h=1.,rain_duration_h=.25,duration_h=.25,solver_step_h=1/120,output_interval_h=.05)


class PolygonRainGeometryTests(unittest.TestCase):
    def test_convex_partition_preserves_domain_and_fixes_negative_boundary_distance(self):
        original=preflight(POLYGON,4,7)
        with self.assertRaisesRegex(ValueError,'convex cell'):boundary_roles(original)
        for nx,nz,expected in [(4,7,22),(8,14,77),(16,28,294)]:
            mesh=preflight(POLYGON,nx,nz,convex_cells=True)
            roles=boundary_roles(mesh);top=[f for f in roles if f['role']=='reviewed_rainfall']
            self.assertEqual(mesh['active_cells'],expected)
            self.assertAlmostEqual(mesh['polygon_area_m2'],1.755)
            self.assertAlmostEqual(mesh['partition_area_m2'],1.755)
            self.assertAlmostEqual(sum(f['horizontal_area_m2'] for f in top),2.)
            self.assertAlmostEqual(sum(f['face_area'] for f in top),.5+1.1*math.sqrt(2)+.4)
            self.assertTrue(all(f['normal_distance']>0 for f in roles))

    def test_affine_zero_pressure_boundary_has_gravity_capacity_on_projected_area(self):
        mesh=preflight(POLYGON,4,7,convex_cells=True)
        for face in boundary_roles(mesh):
            if face['role']!='reviewed_rainfall':continue
            z=mesh['cells'][face['cell']]['centroid_m'][1]
            capacity=.3*face['face_area']/face['normal_distance']*(face['face_z']-z-face['tangent_z'])
            self.assertAlmostEqual(capacity,.3*face['horizontal_area_m2'],places=12)

    def test_renderer_reuses_rain_collector_templates_and_never_rains_on_storage_area(self):
        with TemporaryDirectory() as folder:
            model,mesh,roles,initial,_=render_rainfall(folder,POLYGON,4,7,spec=SPEC)
            text=model.read_text();n=sum(f['role']=='reviewed_rainfall' for f in roles)
            self.assertEqual(text.count('type=Catchment,'),n)
            self.assertEqual(text.count('type=Polygon Reviewed Excess Link,'),n)
            self.assertEqual(text.count('type=Column Reviewed Rain Link,'),n)
            self.assertIn('reviewed_surface.json',text)
            self.assertEqual(sum(k.startswith('surface_storage_') for k in initial),n)
            with self.assertRaisesRegex(ValueError,'explicitly'):
                render_rainfall(folder,POLYGON,4,7,spec=dict(SPEC,surface_boundary='closed_ponding'))

    def test_cli_preserves_failed_runs_and_refuses_overwrite(self):
        with TemporaryDirectory() as folder:
            source,output=Path(folder)/'input.json',Path(folder)/'result.json'
            source.write_text(json.dumps(dict(polygon_m=POLYGON,spec=SPEC)))
            argv=[str(source),'--output',str(output)]
            with patch('validation.polygon_rainfall.rainfall_trial',side_effect=ValueError('native failed')):
                with self.assertRaisesRegex(ValueError,'native failed'):main(argv)
            original=output.read_bytes();self.assertEqual(json.loads(original)['state'],'failed')
            with self.assertRaises(SystemExit):main(argv)
            self.assertEqual(output.read_bytes(),original)


@unittest.skipUnless(ready(),'Build pinned OHQ for polygon rainfall tests.')
class PolygonRainNativeTests(unittest.TestCase):
    def test_native_sloping_capacity_matches_affine_gravity_and_pressure_offset(self):
        mesh=preflight(POLYGON,4,7,convex_cells=True)
        with TemporaryDirectory() as folder:
            for offset in [0.,.2]:
                result=boundary_capacity_check(Path(folder)/str(offset),mesh,pressure_offset=offset)
                self.assertTrue(result['passed'],result['maximum_capacity_error_m3_day'])

    def test_rain_limited_pulses_have_correct_projected_volume_and_no_double_source(self):
        spec=dict(SPEC,rainfall_mm_h=0.,rain_duration_h=0.,rainfall_schedule=[
            dict(start_h=0.,end_h=.125,intensity_mm_h=1.),
            dict(start_h=.175,end_h=.25,intensity_mm_h=2.)])
        with TemporaryDirectory() as folder:r=rainfall_trial(folder,POLYGON,4,7,spec=spec)
        self.assertTrue(r['passed'],r['errors'])
        self.assertAlmostEqual(r['history'][-1]['rainfall_m3'],.00055,places=12)
        self.assertAlmostEqual(r['history'][-1]['excess_m3'],0.,places=12)

    def test_dry_reviewed_surface_matches_the_same_convex_sealed_mesh(self):
        spec=dict(SPEC,rainfall_mm_h=0.,rain_duration_h=0.)
        sealed=dict(spec);sealed.pop('surface_boundary')
        with TemporaryDirectory() as folder:
            rain=rainfall_trial(Path(folder)/'rain',POLYGON,4,7,spec=spec)
            closed=sealed_trial(Path(folder)/'sealed',POLYGON,4,7,spec=sealed,
                                 flux_formulation='corrected_diagnostic',convex_cells=True)
            self.assertTrue(rain['passed'],rain['errors'])
            self.assertAlmostEqual(rain['history'][-1]['excess_m3'],0.,places=12)
            for k in range(22):
                for t,v in rain['raw'][f'pressure_{k}']:
                    self.assertAlmostEqual(v,interpolate(closed['raw'][f'pressure_{k}'],t),delta=1e-8)

    def test_high_rainfall_rectangle_matches_existing_native_reviewed_grid(self):
        polygon=[(0,0),(0,.1),(.2,.1),(.2,0)]
        spec=dict(SPEC,depth_m=.1,cells=2,initial_theta=.39,ksat_m_day=.1,rainfall_mm_h=100.)
        with TemporaryDirectory() as folder:
            new=rainfall_trial(Path(folder)/'new',polygon,2,2,spec=spec)
            existing=grid_trial(Path(folder)/'existing',spec,[100.,100.],width_m=.2,
                                column_cells=[2,2],lateral_conductivity='arithmetic')
            self.assertTrue(new['passed'],new['errors'])
            self.assertGreater(new['history'][-1]['excess_m3'],.001)
            for c in new['mesh']['cells']:
                for row in existing['histories'][c['column']]:
                    value=interpolate(new['raw'][f'pressure_{c["id"]}'],row['time_h'])
                    self.assertAlmostEqual(value,row['pressure_head_m'][1-c['layer_from_base']],delta=1e-7)

    def test_pressurized_soil_exfiltrates_without_rainfall(self):
        spec=dict(SPEC,rainfall_mm_h=0.,rain_duration_h=0.)
        with TemporaryDirectory() as folder:
            r=rainfall_trial(folder,POLYGON,4,7,spec=spec,total_head_m=1.5)
        self.assertTrue(r['passed'],r['errors'])
        self.assertGreater(r['history'][-1]['excess_m3'],0.)
        self.assertLess(r['history'][-1]['net_boundary_input_m3'],0.)


if __name__=='__main__':unittest.main()
