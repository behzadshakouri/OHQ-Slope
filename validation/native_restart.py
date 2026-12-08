"""Explicit bounded continuation of the reviewed, zero-surface-storage flume."""
import argparse,hashlib,json,math,time
from pathlib import Path
from hydrology.column import BINARY,ROOT,initial_pressure,validate_column
from hydrology.native_grid import grid_trial
from hydrology.rainfall import validate_schedule

def continuation_schedule(prefix,full,until_h):
    offset=prefix['duration_h']
    windows=validate_schedule(full['rainfall_schedule'],full['duration_h'])
    expected=[dict(r,end_h=min(offset,r['end_h'])) for r in windows if r['start_h']<offset]
    if prefix['rainfall_schedule']!=expected:
        raise ValueError('Prefix rainfall differs from the declared full event before the seam.')
    return [dict(start_h=max(0,r['start_h']-offset),end_h=min(until_h,r['end_h'])-offset,intensity_mm_h=r['intensity_mm_h']) for r in windows if r['end_h']>offset and r['start_h']<until_h]

def continuation_inputs(source,until_h):
    if source.get('state')!='completed' or source.get('balance_and_ledger_passed') is not True:
        raise ValueError('Require completed conservative source.')
    old=source['spec'];run=source['native'];offset=old['duration_h']
    if type(until_h) not in (int,float) or not math.isfinite(until_h) or not offset<until_h<=72:raise ValueError('Continuation must extend source time.')
    if run.get('lateral_conductivity','stock')!='stock':raise ValueError('Continuation currently supports the stock baseline connector only.')
    from validation.geostudio_fixed_mesh import refine_counts
    refine_counts(run['column_cells'],old['cells'],1,1)
    ncols=len(run['column_cells'])
    if source['columns']!=ncols or any(abs(x-2*i/ncols)>1e-12 for i,x in enumerate(run['x_edges_m'])) or len(run['x_edges_m'])!=ncols+1 or abs(run['cell_height_m']-old['depth_m']/old['cells'])>1e-12:
        raise ValueError('Continuation requires the uniform two-metre source staircase.')
    wanted={(ncols-1,j) for j in range(run['column_cells'][-1])}
    wanted.update((i,j) for i in range(ncols-1) for j in range(run['column_cells'][i]-run['column_cells'][i+1]))
    if {tuple(v) for v in run['outlet_cells']}!=wanted:raise ValueError('Source exterior outlets differ.')
    if old['base']!='sealed' or old['surface_boundary']!='reviewed_infiltration' or run['routed_runoff']:
        raise ValueError('Only reviewed sealed-base unrouted flume supported.')
    if run.get('rainfall_schedules') is not None or run['rainfall_mm_h']!=[0]*source['columns']:
        raise ValueError('Require shared explicit rainfall schedule.')
    if len(run['histories'])!=len(run['column_cells']):raise ValueError('Missing source columns.')
    # Original absolute schedule must be supplied separately if source is a clipped prefix.
    spec=dict(old,duration_h=until_h-offset,rainfall_schedule=[])
    cells=[];max_storage_error=0.;max_head_error=0.
    for i,(rows,n) in enumerate(zip(run['histories'],run['column_cells'])):
        row=rows[-1]
        if abs(row['time_h']-offset)>1e-9 or abs(row['surface_storage_m3'])>1e-12:
            raise ValueError('Need complete source with zero surface storage.')
        if len(row['theta'])!=n or any(not math.isfinite(v) or not old['theta_res']<v<1 for v in row['theta']):
            raise ValueError('Invalid source moisture state.')
        material=[dict(spec,initial_theta=v) for v in row['theta']];cells.append(material)
        dx=run['x_edges_m'][i+1]-run['x_edges_m'][i]
        storage=dx*run['cell_height_m']*math.fsum(row['theta'])
        max_storage_error=max(max_storage_error,abs(storage-row['water_storage_m3']))
        max_head_error=max(max_head_error,max(abs(initial_pressure(m)-h) for m,h in zip(material,row['pressure_head_m'])))
    if max_storage_error>1e-10 or max_head_error>1e-8:raise ValueError('Saved theta cannot reproduce source storage/head.')
    return spec,cells,dict(global_start_h=offset,global_end_h=until_h,initial_storage_replay_error_m3=max_storage_error,initial_head_replay_error_m=max_head_error)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('forcing_source',type=Path);p.add_argument('--until-hours',type=float,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists():p.error('Preserve prior outputs; choose new path.')
    source=json.loads(a.source.read_text());forcing=json.loads(a.forcing_source.read_text())
    if forcing.get('state')!='completed' or forcing.get('balance_and_ledger_passed') is not True or forcing['engine_binary_sha256']!=source['engine_binary_sha256']:
        raise ValueError('Full-event forcing reference must be a completed conservative case on the same engine.')
    if source['engine_binary_sha256']!=hashlib.sha256(BINARY.read_bytes()).hexdigest() or source['engine']!=json.loads((ROOT/'config/engine.json').read_text()):raise ValueError('Native identity changed.')
    spec,cells,meta=continuation_inputs(source,a.until_hours);offset=meta['global_start_h']
    # Only numerical cells/step and source duration/schedule may differ from forcing case.
    keys=set(source['spec'])-{'cells','solver_step_h','duration_h','rainfall_schedule'}
    if any(source['spec'][k]!=forcing['spec'][k] for k in keys) or forcing['spec']['duration_h']<a.until_hours:raise ValueError('Forcing source physics/duration mismatch.')
    spec['rainfall_schedule']=continuation_schedule(source['spec'],forcing['spec'],a.until_hours)
    validate_column(spec,.1)
    for column in cells:
        for cell in column:cell['rainfall_schedule']=spec['rainfall_schedule']
    meta.update(source_path=str(a.source.resolve()),source_sha256=hashlib.sha256(a.source.read_bytes()).hexdigest(),forcing_source_path=str(a.forcing_source.resolve()),forcing_source_sha256=hashlib.sha256(a.forcing_source.read_bytes()).hexdigest(),collector_reset='Zero at seam; add saved cumulative ledgers for global totals.')
    a.output.parent.mkdir(parents=True,exist_ok=True);started=time.monotonic()
    def save(d):
        temp=a.output.with_suffix('.tmp');temp.write_text(json.dumps(d,indent=2,allow_nan=False)+'\n');temp.replace(a.output)
    save(dict(state='running',continuation=meta))
    try:
        counts=source['native']['column_cells']
        run=grid_trial(a.output.parent/(a.output.stem+'_files'),spec,[0]*len(counts),width_m=2,column_cells=counts,exposed_step_outlets=True,right_outlet_rows=range(counts[-1]),engine_seconds=900,cell_specs=cells,saved_state_initialization=True,link_columns=source['native']['connected'])
        passed=run['water_balance_max_residual_m3']<=1e-7 and run['minimum_native_excess_increment_m3']>=-1e-9 and run['minimum_native_outlet_increment_m3']>=-1e-9 and max(abs(row['surface_storage_m3']) for col in run['histories'] for row in col)<=1e-9
        if not passed:raise ValueError('Continuation conservation/ledger failure.')
        save(dict(state='completed',balance_and_ledger_passed=True,spec=spec,initial_cell_specs=cells,native=run,continuation=meta,engine=source['engine'],engine_binary_sha256=source['engine_binary_sha256'],wall_seconds=time.monotonic()-started))
    except Exception as e:
        save(dict(state='failed',error=str(e),continuation=meta,wall_seconds=time.monotonic()-started));raise
if __name__=='__main__':main()
