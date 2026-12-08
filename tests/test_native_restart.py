import copy,tempfile,unittest
from pathlib import Path
from hydrology.column import DEFAULT,ready
from hydrology.native_grid import grid_trial
from validation.native_restart import continuation_inputs

@unittest.skipUnless(ready(),'Build pinned engine')
class RestartTests(unittest.TestCase):
    def test_segmented_native_run_replays_uninterrupted_state_and_collectors(self):
        spec=dict(DEFAULT,cells=4,depth_m=.4,initial_theta=.2,formulation='cell_centred',surface_boundary='reviewed_infiltration',duration_h=.5,rain_duration_h=0,rainfall_mm_h=0,rainfall_schedule=[dict(start_h=0,end_h=.375,intensity_mm_h=30)],output_interval_h=.05,solver_step_h=1/600)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            def solve(name,spec,**kw):return grid_trial(root/name,spec,[0,0],width_m=2,column_cells=[4,2],exposed_step_outlets=True,right_outlet_rows=range(2),engine_seconds=900,**kw)
            full=solve('full',spec)
            prefix_spec=dict(spec,duration_h=.25,rainfall_schedule=[dict(start_h=0,end_h=.25,intensity_mm_h=30)])
            prefix=solve('prefix',prefix_spec)
            source=dict(state='completed',balance_and_ledger_passed=True,spec=prefix_spec,native=prefix,columns=2)
            warm,cells,meta=continuation_inputs(source,.5)
            warm['rainfall_schedule']=[dict(start_h=0,end_h=.125,intensity_mm_h=30)]
            tail=solve('tail',warm,cell_specs=cells,saved_state_initialization=True)
            for i in range(2):
                for field in ('theta','pressure_head_m'):
                    for x,y in zip(full['histories'][i][-1][field],tail['histories'][i][-1][field]):self.assertAlmostEqual(x,y,delta=1e-8)
            for key in ('cumulative_surface_excess_m3','cumulative_discharge_m3'):
                self.assertAlmostEqual(full['outlet_history'][-1][key],prefix['outlet_history'][-1][key]+tail['outlet_history'][-1][key],delta=1e-9)
            for mutation in ('surface','head'):
                bad=copy.deepcopy(source)
                if mutation=='surface':bad['native']['histories'][0][-1]['surface_storage_m3']=.01
                else:bad['native']['histories'][0][-1]['pressure_head_m'][0]+=.1
                with self.assertRaises(ValueError):continuation_inputs(bad,.5)

class ContinuationScheduleTests(unittest.TestCase):
    def test_shift_preserves_event_history_and_rejects_changed_prefix(self):
        from validation.native_restart import continuation_schedule
        full=dict(duration_h=4.5,rainfall_schedule=[dict(start_h=.5,end_h=3.5,intensity_mm_h=67.5)])
        prefix=dict(duration_h=2.5,rainfall_schedule=[dict(start_h=.5,end_h=2.5,intensity_mm_h=67.5)])
        self.assertEqual(continuation_schedule(prefix,full,4.5),[dict(start_h=0,end_h=1.,intensity_mm_h=67.5)])
        prefix['rainfall_schedule'][0]['intensity_mm_h']=68
        with self.assertRaisesRegex(ValueError,'before the seam'):continuation_schedule(prefix,full,4.5)
