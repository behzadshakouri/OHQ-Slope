import json
import copy
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from hydrology.column import DEFAULT
from validation.geostudio_native_case import run_case
from validation.geostudio_fixed_mesh import controlled_step, main, prepare, refine_counts, prefix_inputs


class FixedMeshTests(unittest.TestCase):
    def prefix_source(self):
        spec=dict(duration_h=4.5, output_interval_h=.5, cells=56, solver_step_h=1/120,
                  initial_theta=.05, rainfall_schedule=[
                      dict(start_h=.5,end_h=1.,intensity_mm_h=20),
                      dict(start_h=1.5,end_h=3.5,intensity_mm_h=67.5),
                      dict(start_h=4.,end_h=4.5,intensity_mm_h=10)])
        refs={name:dict(position_m=[x,.1], series=[dict(time_h=i/2,pressure_head_m=-i)
              for i in range(10)]) for name,x in [('crest',.25),('toe',1.8)]}
        return dict(spec=spec, inputs=dict(spec=dict(spec,cells=14,solver_step_h=1/60),probes=refs))

    def test_prefix_preserves_forcing_and_source_and_clips_every_reference(self):
        from hydrology.rainfall import cumulative_depth_m
        source=self.prefix_source(); original=copy.deepcopy(source)
        inputs,spec=prefix_inputs(source,2.5)
        self.assertEqual(source,original)
        self.assertEqual(spec['duration_h'],2.5)
        self.assertEqual(spec['rainfall_schedule'][-1],dict(start_h=1.5,end_h=2.5,intensity_mm_h=67.5))
        self.assertEqual(inputs['spec']['initial_theta'],.05)
        for i in range(151):
            t=i/60
            self.assertAlmostEqual(cumulative_depth_m(source['spec'],t),cumulative_depth_m(spec,t))
        for name,ref in inputs['probes'].items():
            self.assertEqual(ref['series'],source['inputs']['probes'][name]['series'][:6])
        inputs['probes']['crest']['position_m'][0]=999
        self.assertEqual(source,original)

    def test_prefix_rejects_extensions_unsaved_times_and_inconsistent_sources(self):
        for duration in (True,0,.2,2.6,4.5,5,float('nan'),float('inf'),'2.5'):
            with self.subTest(duration=duration),self.assertRaises(ValueError):
                prefix_inputs(self.prefix_source(),duration)
        source=self.prefix_source();source['inputs']['probes']['toe']['series'].pop(5)
        with self.assertRaisesRegex(ValueError,'reference time'):
            prefix_inputs(source,2.5)
        source=self.prefix_source();source['inputs']['spec']['initial_theta']=.1
        with self.assertRaisesRegex(ValueError,'specification'):
            prefix_inputs(source,2.5)

    def test_prefix_cli_passes_clipped_inputs_and_records_distinct_durations(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder); source=folder/'source.json'; output=folder/'prefix.json'
            data=self.prefix_source()
            data.update(native=dict(column_cells=[56,28]),max_layers=56,
                        staircase_section_area_m2=1.5)
            data['spec']['depth_m']=1.4;data['inputs']['spec']['depth_m']=1.4
            source.write_text(json.dumps(data));original=source.read_bytes()
            def solve(path,inputs,columns,layers,step,budget,**kwargs):
                self.assertEqual(inputs['probes']['toe']['series'][-1]['time_h'],2.5)
                return dict(spec=dict(inputs['spec'],cells=layers,solver_step_h=step/3600),
                            staircase_section_area_m2=1.5,balance_and_ledger_passed=True,state='completed')
            with patch('validation.geostudio_fixed_mesh.prepare',return_value=([56,28],2,56)), \
                 patch('validation.geostudio_fixed_mesh.run_case',side_effect=solve):
                main([str(source),'--horizontal','1','--vertical','1','--duration-hours','2.5',
                      '--step-seconds','15','--output',str(output)])
            saved=json.loads(output.read_text())
            self.assertEqual(source.read_bytes(),original)
            self.assertEqual(saved['fixed_mesh_control']['source_duration_h'],4.5)
            self.assertEqual(saved['fixed_mesh_control']['selected_duration_h'],2.5)
            self.assertEqual(saved['spec']['duration_h'],2.5)

    def test_step_override_is_refinement_only_and_defaults_to_source(self):
        self.assertEqual(controlled_step(1/120),30)
        self.assertEqual(controlled_step(1/120,15),15)
        self.assertEqual(controlled_step(1/120,6),6)
        for source in (True,0,float('nan'),float('inf'),1,'0.01'):
            with self.subTest(source=source),self.assertRaises(ValueError):
                controlled_step(source,15)
        for step in (True,0,5.9,31,float('nan'),float('inf'),'15'):
            with self.subTest(step=step),self.assertRaises(ValueError):
                controlled_step(1/120,step)

    def test_step_override_reaches_solver_without_changing_physical_spec(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);source=folder/'source.json';output=folder/'output.json'
            spec={'depth_m':1.4,'cells':2,'solver_step_h':1/120,'initial_theta':.2}
            source.write_text(json.dumps({'native':{'column_cells':[2,1]},'max_layers':2,
                                         'spec':spec,'inputs':{'spec':spec},'staircase_section_area_m2':1.}))
            result={'spec':dict(spec,cells=4,solver_step_h=1/240),
                    'staircase_section_area_m2':1.,'balance_and_ledger_passed':True,'state':'completed'}
            with patch('validation.geostudio_fixed_mesh.prepare',return_value=([4,2],2,4)), \
                 patch('validation.geostudio_fixed_mesh.run_case',return_value=result) as solve:
                main([str(source),'--horizontal','1','--vertical','2','--step-seconds','15','--output',str(output)])
                self.assertEqual(solve.call_args.args[4],15)
                saved=json.loads(output.read_text())
                self.assertEqual(saved['fixed_mesh_control']['selected_step_seconds'],15)
                self.assertEqual(saved['spec']['initial_theta'],.2)
                self.assertEqual(saved['spec']['solver_step_h'],1/240)

    def test_subdivision_preserves_area_and_every_terrace_riser(self):
        original=[7,7,4,2]
        def geometry(counts,layers):
            dx,dz=2/len(counts),1.4/layers
            corners=[(i*dx,counts[i]*dz) for i in range(1,len(counts)) if counts[i]!=counts[i-1]]
            return dx*dz*sum(counts),corners
        for h,v in ((2,1),(1,2),(2,2)):
            counts,layers=refine_counts(original,7,h,v)
            a,corners=geometry(counts,layers)
            b,reference=geometry(original,7)
            self.assertAlmostEqual(a,b)
            self.assertEqual(corners,reference)
            self.assertEqual(sum(counts),sum(original)*h*v)

    def test_rejects_noninteger_invalid_or_oversize_grids(self):
        for counts,layers,h,v in [([3,4],4,2,1),([True],4,1,1),([4],4,True,1),
                                   ([4],4,3,1),([40],40,1,2),([20]*10,20,2,2)]:
            with self.subTest(counts=counts,layers=layers,h=h,v=v), self.assertRaises(ValueError):
                refine_counts(counts,layers,h,v)

    def test_explicit_grid_rejects_inconsistent_counts_before_native_solve(self):
        spec=dict(DEFAULT,depth_m=1.4,formulation='cell_centred')
        with patch('validation.geostudio_native_case.grid_trial') as native:
            for counts in ([14,14],[14,15,1],[14,2,3],[14,True,1]):
                with self.subTest(counts=counts),self.assertRaisesRegex(ValueError,'Explicit staircase'):
                    run_case(Path('/unused'),{'spec':spec},3,14,30,900,column_cells=counts)
            native.assert_not_called()

    def test_source_outlets_and_engine_must_match(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'config').mkdir()
            (root/'config/engine.json').write_text('{"pin":"test"}')
            source={'state':'completed','balance_and_ledger_passed':True,
                    'engine_binary_sha256':hashlib.sha256(b'engine').hexdigest(),
                    'engine':{'pin':'test'},'columns':2,'max_layers':4,
                    'spec':{'cells':4,'depth_m':1.4,'base':'sealed','surface_boundary':'reviewed_infiltration'},
                    'native':{'column_cells':[4,2],'x_edges_m':[0,1,2],'connected':True,
                              'cell_height_m':.35,'surface_elevation_m':[1.4,.7],
                              'outlet_cells':[[1,0],[1,1],[0,0],[0,1]],'routed_runoff':False}}
            with patch('validation.geostudio_fixed_mesh.ROOT',root), \
                 patch('validation.geostudio_fixed_mesh.BINARY',Mock(read_bytes=lambda:b'engine')):
                self.assertEqual(prepare(source,2,2),([8,8,4,4],4,8))
                for change in ('outlet','height','engine','completion','connectivity'):
                    bad=copy.deepcopy(source)
                    if change=='outlet':bad['native']['outlet_cells'].pop()
                    if change=='height':bad['native']['surface_elevation_m'][1]=.8
                    if change=='engine':bad['engine']['pin']='other'
                    if change=='completion':bad['state']='failed'
                    if change=='connectivity':bad['native']['connected']=False
                    with self.subTest(change=change),self.assertRaises(ValueError):
                        prepare(bad,2,2)

    def test_failed_solve_is_recorded_and_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder)
            source=folder/'source.json';output=folder/'result.json'
            source.write_text(json.dumps({'native':{'column_cells':[2,1]},'max_layers':2,
                                          'spec':{'depth_m':1.4,'solver_step_h':1/120},'inputs':{}}))
            argv=[str(source),'--horizontal','2','--vertical','1','--output',str(output)]
            with patch('validation.geostudio_fixed_mesh.prepare',return_value=([2,2,1,1],4,2)), \
                 patch('validation.geostudio_fixed_mesh.run_case',side_effect=ValueError('test incomplete native solve')):
                with self.assertRaisesRegex(ValueError,'incomplete'):
                    main(argv)
                result=json.loads(output.read_text())
                self.assertEqual(result['state'],'failed')
                self.assertIn('incomplete',result['error'])
                with self.assertRaises(SystemExit):
                    main(argv)
            self.assertEqual(json.loads(output.read_text()),result)

    def test_resample_ground_prepare_returns_none_counts_and_enforces_grid_caps(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'config').mkdir()
            (root/'config/engine.json').write_text('{"pin":"test"}')
            source={'state':'completed','balance_and_ledger_passed':True,
                    'engine_binary_sha256':hashlib.sha256(b'engine').hexdigest(),
                    'engine':{'pin':'test'},'columns':2,'max_layers':4,
                    'spec':{'cells':4,'depth_m':1.4,'base':'sealed','surface_boundary':'reviewed_infiltration'},
                    'native':{'column_cells':[4,2],'x_edges_m':[0,1,2],'connected':True,
                              'cell_height_m':.35,'surface_elevation_m':[1.4,.7],
                              'outlet_cells':[[1,0],[1,1],[0,0],[0,1]],'routed_runoff':False}}
            with patch('validation.geostudio_fixed_mesh.ROOT',root), \
                 patch('validation.geostudio_fixed_mesh.BINARY',Mock(read_bytes=lambda:b'engine')):
                self.assertEqual(prepare(source,2,2,resample_ground=True),(None,4,8))
                self.assertEqual(prepare(source,1,1,resample_ground=True),(None,2,4))
                big=copy.deepcopy(source);big['columns']=17;big['native']['column_cells']=[4]*17
                big['native']['x_edges_m']=[i*2/17 for i in range(18)]
                big['native']['surface_elevation_m']=[1.4]*17
                big['native']['outlet_cells']=[[16,j] for j in range(4)]
                with self.assertRaisesRegex(ValueError,'32 columns'):
                    prepare(big,2,1,resample_ground=True)

    def test_resample_ground_cli_calls_run_case_with_no_explicit_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);source=folder/'source.json';output=folder/'output.json'
            spec={'depth_m':1.4,'cells':4,'solver_step_h':1/120,'initial_theta':.2,'duration_h':1.}
            data={'native':{'column_cells':[4,2]},'max_layers':4,'spec':spec,
                  'inputs':{'spec':spec,'archive_geometry':{'area_m2':1.3}},
                  'staircase_section_area_m2':1.4}
            source.write_text(json.dumps(data))
            result={'spec':dict(spec,cells=4,solver_step_h=1/120),
                    'staircase_section_area_m2':1.29,'balance_and_ledger_passed':True,'state':'completed',
                    'native':{'column_cells':[4,4,2,2]}}
            with patch('validation.geostudio_fixed_mesh.prepare',return_value=(None,4,4)), \
                 patch('validation.geostudio_fixed_mesh.run_case',return_value=result) as solve:
                main([str(source),'--horizontal','2','--vertical','1','--resample-ground',
                      '--output',str(output)])
                self.assertIsNone(solve.call_args.kwargs['column_cells'])
                self.assertEqual(solve.call_args.args[2],4)
                saved=json.loads(output.read_text())
                self.assertEqual(saved['state'],'completed')
                self.assertTrue(saved['fixed_mesh_control']['resample_ground'])

    def test_resample_ground_rejects_area_that_moves_away_from_true_polygon(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);source=folder/'source.json';output=folder/'output.json'
            spec={'depth_m':1.4,'cells':4,'solver_step_h':1/120,'initial_theta':.2,'duration_h':1.}
            data={'native':{'column_cells':[4,2]},'max_layers':4,'spec':spec,
                  'inputs':{'spec':spec,'archive_geometry':{'area_m2':1.3}},
                  'staircase_section_area_m2':1.4}
            source.write_text(json.dumps(data))
            worse={'spec':dict(spec,cells=4,solver_step_h=1/120),
                   'staircase_section_area_m2':1.6,'balance_and_ledger_passed':True,'state':'completed',
                   'native':{'column_cells':[4,4,2,2]}}
            with patch('validation.geostudio_fixed_mesh.prepare',return_value=(None,4,4)), \
                 patch('validation.geostudio_fixed_mesh.run_case',return_value=worse):
                with self.assertRaisesRegex(ValueError,'no closer'):
                    main([str(source),'--horizontal','2','--vertical','1','--resample-ground',
                          '--output',str(output)])

    def test_resample_ground_must_be_used_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);source=folder/'source.json';output=folder/'output.json'
            source.write_text(json.dumps({'native':{'column_cells':[2,1]},'max_layers':2,
                                          'spec':{'depth_m':1.4,'solver_step_h':1/120},'inputs':{}}))
            for extra in (['--isolate-columns'],['--duration-hours','1'],['--step-seconds','15']):
                with self.subTest(extra=extra), self.assertRaises(SystemExit):
                    main([str(source),'--horizontal','1','--vertical','1','--resample-ground',
                          *extra,'--output',str(output)])
