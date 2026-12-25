"""Counterfactual controls must remove exactly the interior lateral links."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from hydrology.column import DEFAULT
from hydrology.native_grid import grid_trial
from validation.geostudio_native_case import run_case
from validation.geostudio_fixed_mesh import main

class ConnectivityControlTests(unittest.TestCase):
    def test_renderer_removes_only_lateral_links_and_keeps_rain_and_outlets(self):
        spec=dict(DEFAULT,cells=4,depth_m=.4,formulation='cell_centred',surface_boundary='reviewed_infiltration')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for connected,name in ((True,'connected'),(False,'isolated')):
                with patch('hydrology.native_grid.run_engine',side_effect=RuntimeError('render only')):
                    with self.assertRaisesRegex(RuntimeError,'render only'):
                        grid_trial(root/name,spec,[20]*3,width_m=2,column_cells=[4,3,2],
                                   exposed_step_outlets=True,right_outlet_rows=range(2),link_columns=connected)
            a=(root/'connected/section.ohq').read_text().splitlines()
            b=(root/'isolated/section.ohq').read_text().splitlines()
            removed=[line for line in a if 'name=Lateral' in line]
            self.assertEqual(len(removed),5)
            self.assertEqual([line for line in a if line not in removed],b)
            self.assertEqual(sum('name=Seepage' in line for line in a),4)
            for i in range(3):
                self.assertEqual((root/f'connected/rain_{i}.csv').read_bytes(),(root/f'isolated/rain_{i}.csv').read_bytes())

    def test_case_runner_forwards_boolean_and_rejects_ambiguous_values(self):
        spec=dict(DEFAULT,cells=4,depth_m=.4,formulation='cell_centred')
        for connected in (True,False):
            with patch('validation.geostudio_native_case.grid_trial',side_effect=RuntimeError('captured')) as solve:
                with self.assertRaisesRegex(RuntimeError,'captured'):
                    run_case(Path('/unused'),{'spec':spec},2,4,30,900,column_cells=[4,2],link_columns=connected)
                self.assertIs(solve.call_args.kwargs['link_columns'],connected)
        for bad in (0,1,None,'false'):
            with self.assertRaisesRegex(ValueError,'boolean'):
                run_case(Path('/unused'),{'spec':spec},2,4,30,900,link_columns=bad)

    def test_cli_isolation_is_single_factor_and_labeled_without_source_mutation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source.json';output=root/'isolated.json'
            spec=dict(depth_m=1.4,cells=56,solver_step_h=1/120,duration_h=2.5)
            data=dict(native=dict(column_cells=[56,28],connected=True),max_layers=56,spec=spec,
                      inputs=dict(spec=spec),staircase_section_area_m2=1.5)
            source.write_text(json.dumps(data));original=source.read_bytes()
            result=dict(state='completed',spec=spec,native=dict(connected=False),
                        staircase_section_area_m2=1.5,balance_and_ledger_passed=True)
            base=[str(source),'--horizontal','1','--vertical','1','--isolate-columns','--output',str(output)]
            with patch('validation.geostudio_fixed_mesh.prepare',return_value=([56,28],2,56)), \
                 patch('validation.geostudio_fixed_mesh.run_case',return_value=result) as solve:
                for extra in (['--horizontal','2'],['--vertical','2'],['--step-seconds','15'],['--duration-hours','2']):
                    with self.assertRaises(SystemExit):main(base+extra)
                solve.assert_not_called()
                main(base)
                self.assertIs(solve.call_args.kwargs['link_columns'],False)
            bad=root/'bad.json'
            with patch('validation.geostudio_fixed_mesh.prepare',return_value=([56,28],2,56)), \
                 patch('validation.geostudio_fixed_mesh.run_case',return_value=dict(result,native=dict(connected=True))):
                with self.assertRaisesRegex(ValueError,'still has lateral'):
                    main(base+['--output',str(bad)])
            self.assertEqual(json.loads(bad.read_text())['state'],'failed')

            self.assertEqual(source.read_bytes(),original)
            control=json.loads(output.read_text())['fixed_mesh_control']['connectivity_control']
            self.assertIs(control['selected_link_columns'],False)
            self.assertIn('Counterfactual',control['interpretation'])
