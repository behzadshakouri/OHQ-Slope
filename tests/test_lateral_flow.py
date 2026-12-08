import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from hydrology.column import DEFAULT,ready
from hydrology.native_grid import grid_trial
from validation.lateral_flow import integrate_lateral

class LateralFlowTests(unittest.TestCase):
    def test_irregular_endpoint_integration_sign_units_and_initial_placeholder(self):
        run=dict(column_cells=[1,1],lateral_flows=dict(unit='m3/day',links=[dict(name='Lateral1_0',source_column=0,target_column=1)],series={'Lateral1_0':[dict(time_h=t,flow_m3_day=q) for t,q in [(0,999),(1,24),(3,-12)]]}))
        result=integrate_lateral(run)
        self.assertEqual(result['column_net_m3'],[[0,-1,0],[0,1,0]])
        self.assertEqual(result['links']['Lateral1_0']['positive_m3'],1)
        self.assertEqual(result['links']['Lateral1_0']['negative_m3'],-1)
        run['lateral_flows']['series']['Lateral1_0'][1]['time_h']=0
        with self.assertRaises(ValueError):integrate_lateral(run)

    def test_render_changes_only_observation_lines(self):
        spec=dict(DEFAULT,cells=2,depth_m=.1,formulation='cell_centred',surface_boundary='reviewed_infiltration')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for flag,name in [(False,'base'),(True,'observed')]:
                with patch('hydrology.native_grid.run_engine',side_effect=RuntimeError('render only')):
                    with self.assertRaises(RuntimeError):grid_trial(root/name,spec,[0,0],width_m=2,column_cells=[2,2],observe_lateral_flows=flag)
            a=(root/'base/section.ohq').read_text().splitlines();b=(root/'observed/section.ohq').read_text().splitlines()
            extra=[v for v in b if 'name=flow_Lateral' in v]
            self.assertEqual(len(extra),2);self.assertEqual(a,[v for v in b if v not in extra])
            with self.assertRaises(ValueError):grid_trial(root/'bad',spec,[0,0],link_columns=False,observe_lateral_flows=True)

    def test_arithmetic_definition_and_saved_state_clone_are_narrow_changes(self):
        import json,copy
        from hydrology.column import ROOT,ENGINE
        vertical=json.loads((ROOT/'components/cell_centred_column.json').read_text())['Column Centre Soil Link']
        lateral=json.loads((ROOT/'components/lateral_diagnostics.json').read_text())['Column Centre Lateral Link']
        self.assertEqual(vertical['K_eff'],lateral['K_eff'])
        self.assertEqual(vertical['flow'],lateral['flow'])
        spec=dict(DEFAULT,cells=2,depth_m=.1,formulation='cell_centred',surface_boundary='reviewed_infiltration')
        cells=[[dict(spec,initial_theta=.401)]*2]*2
        with tempfile.TemporaryDirectory() as folder:
            with patch('hydrology.native_grid.run_engine',side_effect=RuntimeError('render only')):
                with self.assertRaises(RuntimeError):grid_trial(Path(folder),spec,[0,0],cell_specs=cells,saved_state_initialization=True)
            template=json.loads((Path(folder)/'saved_state_soil.json').read_text())['Soil Saved State']
            baseline=copy.deepcopy(json.loads((ENGINE/'resources/unsaturated_soil.json').read_text())['Soil'])
            baseline['theta']['criteria']='theta_res<theta<1'
            self.assertEqual(template,baseline)

    @unittest.skipUnless(ready(),'Build pinned native engine')
    def test_native_rates_close_local_storage_budgets(self):
        spec=dict(DEFAULT,cells=2,depth_m=.1,initial_theta=.2,ksat_m_day=.1,formulation='cell_centred',surface_boundary='reviewed_infiltration',duration_h=.25,rain_duration_h=.125,output_interval_h=.05,solver_step_h=1/600)
        with tempfile.TemporaryDirectory() as folder:
            run=grid_trial(Path(folder),spec,[80,0],width_m=.2,column_cells=[2,2],observe_lateral_flows=True,lateral_conductivity='arithmetic')
        integrated=integrate_lateral(run)
        for i in range(2):
            storage=run['histories'][i][-1]['water_storage_m3']-run['histories'][i][0]['water_storage_m3']
            # Dry column has neither excess nor external rain; its gain is lateral.
            if i==1:self.assertAlmostEqual(storage,integrated['column_net_m3'][i][-1],delta=1e-9)
        self.assertGreater(integrated['column_net_m3'][1][-1],0)
