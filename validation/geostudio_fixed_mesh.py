"""Split a saved flume staircase without changing its physical domain."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import time

from hydrology.column import BINARY, ROOT
from hydrology.rainfall import validate_schedule
from validation.geostudio_native_case import run_case


def refine_counts(counts, layers, horizontal, vertical):
    if any(type(v) is not int or not 1 <= v <= 2 for v in (horizontal, vertical)):
        raise ValueError('Refinement factors must be integers 1 or 2.')
    if (type(layers) is not int or not 1 <= layers <= 64
            or not isinstance(counts, list) or not counts
            or any(type(n) is not int or not 1 <= n <= layers for n in counts)
            or any(b > a for a, b in zip(counts, counts[1:]))):
        raise ValueError('Invalid descending staircase.')
    if layers*vertical > 64 or len(counts)*horizontal > 32 or sum(counts)*horizontal*vertical > 300:
        raise ValueError('Refined study grid exceeds 32 columns, 64 layers or 300 active cells.')
    return [n*vertical for n in counts for _ in range(horizontal)], layers*vertical


def controlled_step(source_step_h, requested_seconds=None):
    if (type(source_step_h) not in (int, float) or not math.isfinite(source_step_h)
            or not 6 <= source_step_h*3600 <= 360):
        raise ValueError('Source maximum step must be finite and between 6 and 360 seconds.')
    source_seconds = source_step_h*3600
    step = source_seconds if requested_seconds is None else requested_seconds
    if (type(step) not in (int, float) or not math.isfinite(step)
            or not 6 <= step <= source_seconds):
        raise ValueError('Controlled step must be finite, at least 6 seconds, and no larger than the source step.')
    return step


def prefix_inputs(source, duration=None):
    """Copy a completed source; optionally retain a saved, shorter forcing prefix."""
    inputs = copy.deepcopy(source['inputs'])
    expected = copy.deepcopy(source['spec'])
    if duration is None:
        return inputs, expected
    original = expected['duration_h']
    if (type(duration) not in (int, float) or not math.isfinite(duration)
            or not .25 <= duration < original):
        raise ValueError('Prefix duration must be finite, at least 0.25 hours and shorter than the source.')
    # Only grid resolution/maximum step may differ between audited inputs and result.
    canonical = dict(inputs['spec'], cells=expected['cells'], solver_step_h=expected['solver_step_h'])
    if canonical != expected:
        raise ValueError('Source physical specification and audited inputs differ.')
    interval = expected['output_interval_h']
    if not math.isclose(duration/interval, round(duration/interval), rel_tol=0, abs_tol=1e-9):
        raise ValueError('Prefix must end at a saved output time.')
    schedule = validate_schedule(expected['rainfall_schedule'], original)
    clipped = [dict(row, end_h=min(row['end_h'], duration))
               for row in schedule if row['start_h'] < duration]
    if not inputs.get('probes'):
        raise ValueError('Prefix requires saved reference probes.')
    for probe in inputs['probes'].values():
        series = probe['series']
        times = [row['time_h'] for row in series]
        if (not times or times[0] != 0 or any(not math.isfinite(t) for t in times)
                or any(b <= a for a, b in zip(times, times[1:]))):
            raise ValueError('Reference times must increase from zero.')
        rows = [row for row in series if row['time_h'] <= duration + 1e-10]
        if not rows or not math.isclose(rows[-1]['time_h'], duration, rel_tol=0, abs_tol=1e-10):
            raise ValueError('Prefix must end at a saved reference time for every probe.')
        probe['series'] = rows
    for spec in (inputs['spec'], expected):
        spec.update(duration_h=duration, rainfall_schedule=copy.deepcopy(clipped))
    return inputs, expected


def prepare(source, horizontal, vertical, resample_ground=False):
    """Return (counts, columns, layers). counts is None for resample_ground: run_case's own
    cell-centre resampling (column_cells=None) replaces the naive column-repeat refinement."""
    if source.get('state') != 'completed' or source.get('balance_and_ledger_passed') is not True:
        raise ValueError('Source must be completed with passed conservation/ledger checks.')
    if source['engine_binary_sha256'] != hashlib.sha256(BINARY.read_bytes()).hexdigest():
        raise ValueError('Source and current native binary differ.')
    if source['engine'] != json.loads((ROOT/'config/engine.json').read_text()):
        raise ValueError('Source and current engine identities differ.')
    run, spec = source['native'], source['spec']
    if run.get('connected') is not True:
        raise ValueError('Source must retain lateral connectivity; isolated cases are counterfactual outputs.')
    n = len(run['column_cells'])
    if source['columns'] != n or spec['cells'] != source['max_layers']:
        raise ValueError('Source grid dimensions are inconsistent.')
    dz, dx = spec['depth_m']/source['max_layers'], 2/n
    expected = dict(x_edges_m=[i*dx for i in range(n+1)], cell_height_m=dz,
                    surface_elevation_m=[c*dz for c in run['column_cells']])
    for key, value in expected.items():
        actual = run[key]
        x, y = (actual,value) if isinstance(value,list) else ([actual],[value])
        if len(x) != len(y) or any(not math.isclose(a,b,rel_tol=0,abs_tol=1e-12) for a,b in zip(x,y)):
            raise ValueError('Source does not match the sealed, two-metre flume grid.')
    if spec['base'] != 'sealed' or spec['surface_boundary'] != 'reviewed_infiltration':
        raise ValueError('Expected sealed base and reviewed infiltration.')
    wanted_outlets={(n-1,j) for j in range(run['column_cells'][-1])}
    wanted_outlets.update((i,j) for i in range(n-1) for j in range(run['column_cells'][i]-run['column_cells'][i+1]))
    if {tuple(p) for p in run['outlet_cells']} != wanted_outlets or run['routed_runoff']:
        raise ValueError('Source must use all exposed riser/toe outlets without runoff routing.')
    if resample_ground:
        if any(type(v) is not int or v not in (1, 2) for v in (horizontal, vertical)):
            raise ValueError('Refinement factors must be integers 1 or 2.')
        columns, layers = n*horizontal, source['max_layers']*vertical
        if columns > 32 or layers > 64:
            raise ValueError('Refined study grid exceeds 32 columns or 64 layers.')
        return None, columns, layers
    counts, layers = refine_counts(run['column_cells'], source['max_layers'], horizontal, vertical)
    return counts, len(counts), layers


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--horizontal',type=int,choices=(1,2),required=True)
    parser.add_argument('--vertical',type=int,choices=(1,2),required=True)
    parser.add_argument('--engine-seconds',type=int,default=900)
    parser.add_argument('--step-seconds',type=float,
                        help='Optional maximum step; at least 6 seconds and no larger than the source step.')
    parser.add_argument('--duration-hours',type=float,
                        help='Optional shorter prefix ending at a saved reference/output time.')
    parser.add_argument('--isolate-columns',action='store_true',
                        help='Counterfactual: remove only lateral soil links from a connected source; no other controls.')
    parser.add_argument('--observe-lateral-flows',action='store_true',help='Observation-only replay of connected source.')
    parser.add_argument('--lateral-conductivity',choices=('stock','arithmetic'),default='stock',help='Explicit connector-law diagnostic; stock baseline is retained.')
    parser.add_argument('--resample-ground',action='store_true',
                        help='Reviewed alternative to the naive column-repeat refinement: reuse run_case\'s own '
                             'cell-centre resampling of the true archived ground profile at the target column/layer '
                             'count, instead of subdividing the source staircase\'s existing terrace assignments. '
                             'Must be used alone (no isolate-columns, lateral diagnostics, step or duration change).')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    if args.source.resolve()==args.output.resolve():
        parser.error('Output must differ from the source.')
    if args.output.exists():
        parser.error('Choose a new output path; prior study outcomes are preserved.')
    source=json.loads(args.source.read_text())
    if args.resample_ground and (args.isolate_columns or args.observe_lateral_flows
            or args.lateral_conductivity!='stock' or args.duration_hours is not None or args.step_seconds is not None):
        parser.error('Ground resampling must be used alone, with the source step and full duration retained.')
    counts,columns,layers=prepare(source,args.horizontal,args.vertical,args.resample_ground)
    step_s=controlled_step(source['spec']['solver_step_h'],args.step_seconds)
    if source['native'].get('lateral_conductivity','stock')!='stock':
        parser.error('Source must use the stock baseline connector.')
    if args.lateral_conductivity!='stock' and (args.isolate_columns or args.horizontal!=1 or args.vertical!=1
            or args.duration_hours is not None or step_s!=source['spec']['solver_step_h']*3600):
        parser.error('Connector diagnostic must retain the connected source grid, step and duration.')
    if args.observe_lateral_flows and (args.isolate_columns or args.horizontal!=1 or args.vertical!=1
            or args.duration_hours is not None or step_s!=source['spec']['solver_step_h']*3600):
        parser.error('Flow observations require unchanged connected source grid, step and duration.')
    if args.isolate_columns and (source['native'].get('connected') is not True
            or args.horizontal != 1 or args.vertical != 1 or args.duration_hours is not None
            or step_s != source['spec']['solver_step_h']*3600):
        parser.error('Isolation requires a connected source with unchanged grid, duration and step.')
    inputs, expected_spec = prefix_inputs(source, args.duration_hours)
    expected_spec.update(cells=layers, solver_step_h=step_s/3600)
    provenance=dict(source_sha256=hashlib.sha256(args.source.read_bytes()).hexdigest(),
                    source_path=str(args.source.resolve()),horizontal_factor=args.horizontal,
                    vertical_factor=args.vertical,source_counts=source['native']['column_cells'],
                    resample_ground=args.resample_ground,
                    refined_counts=(counts if counts is not None
                                    else f'resampled at {columns} columns (see geometry_mapping)'),
                    source_max_layers=source['max_layers'],
                    refined_max_layers=layers,width_m=2.,depth_m=source['spec']['depth_m'],
                    source_step_seconds=source['spec']['solver_step_h']*3600,
                    selected_step_seconds=step_s)
    provenance.update(source_duration_h=source['spec'].get('duration_h'),
                      selected_duration_h=expected_spec.get('duration_h'),
                      expected_spec_sha256=hashlib.sha256(json.dumps(
                          expected_spec, sort_keys=True, allow_nan=False).encode()).hexdigest())
    if args.isolate_columns:
        provenance['connectivity_control'] = dict(source_link_columns=True, selected_link_columns=False,
            interpretation='Counterfactual sealed internal interfaces; exterior outlet links retained.')
    if args.observe_lateral_flows:
        provenance['lateral_flow_observation_control']='Add lateral-link observations; separate physical controls are recorded independently.'
    if args.lateral_conductivity!='stock':
        provenance['lateral_conductivity_control']=dict(source='stock',selected=args.lateral_conductivity,
            interpretation='Constitutive face-averaging sensitivity; not a calibrated replacement baseline.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    started=time.monotonic()
    def save(record):
        temporary=args.output.with_suffix(args.output.suffix+'.tmp')
        temporary.write_text(json.dumps(record,indent=2,allow_nan=False)+'\n')
        temporary.replace(args.output)
    save(dict(state='running',fixed_mesh_control=provenance))
    try:
        if args.resample_ground:
            inputs['geometry_mapping']=('Cell-centre resampling of the true archived ground profile at this '
                                         'column/layer count (run_case default); not a subdivision of the '
                                         'source staircase.')
        else:
            inputs['geometry_mapping']='Cell subdivision of the saved source staircase; no ground resampling.'
        result=run_case(args.output.parent/(args.output.stem+'_files'),inputs,columns,layers,
                        step_s,args.engine_seconds,column_cells=counts, link_columns=not args.isolate_columns,
                        observe_lateral_flows=args.observe_lateral_flows,lateral_conductivity=args.lateral_conductivity)
        if args.isolate_columns and result['native']['connected'] is not False:
            raise ValueError('Isolation result still has lateral connectivity.')
        # run_case derives its material/time specification from the audited input record.
        if result['spec'] != expected_spec:
            raise ValueError('Source physical specification changed during refinement.')
        if args.resample_ground:
            # Resampling deliberately changes the staircase area toward the true archived polygon;
            # it must not land further from that true area than the unrefined source already was.
            true_area=inputs['archive_geometry']['area_m2']
            if (abs(result['staircase_section_area_m2']-true_area)
                    > abs(source['staircase_section_area_m2']-true_area)+1e-12):
                raise ValueError('Resampled area is no closer to the true archived polygon than the source.')
            if sum(result['native']['column_cells']) > 300:
                raise ValueError('Resampled grid exceeds the 300 active-cell resource bound.')
        elif not math.isclose(result['staircase_section_area_m2'],source['staircase_section_area_m2'],rel_tol=0,abs_tol=1e-12):
            raise ValueError('Refinement changed the staircase area.')
        if not result['balance_and_ledger_passed']:
            raise ValueError('Native conservation/ledger checks failed.')
        result.update(fixed_mesh_control=provenance,wall_seconds=time.monotonic()-started)
        save(result)
    except Exception as error:
        save(dict(state='failed',error=str(error),fixed_mesh_control=provenance,
                  wall_seconds=time.monotonic()-started))
        raise
    print(f'Saved {args.output}: fixed-staircase control completed.')


if __name__=='__main__':
    main()
