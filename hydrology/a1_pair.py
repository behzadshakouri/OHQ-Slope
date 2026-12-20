"""Synthetic saturated A1 two-cell controls; axis-aligned series resistance only."""
import json
import math
from pathlib import Path

from hydrology.a1_material import DEFAULT, TEMPLATE as MATERIAL, reference
from hydrology.column import BINARY, ENGINE, ROOT, run_engine
from validation.reference_history import sha256

CONNECTOR=ROOT/'components/a1_axis_series_diagnostic.json'
LIMITS=dict(max_discrete_pressure_error_m=1e-8,max_global_storage_residual_m3=1e-10,
            max_endpoint_cell_ledger_residual_m3=1e-10,max_darcy_flow_error_m3_day=1e-9,
            max_hydrostatic_head_drift_m=1e-8)


def series_conductance(a,b,axis,area=1.,distances=(.5,.5)):
    if axis not in ('x','y'):
        raise ValueError('Only orthogonal x/y controls are supported.')
    values=(area,*distances,a,b)
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in values):
        raise ValueError('Conductivities, face area and both half-distances must be finite and positive.')
    return area/(distances[0]/a+distances[1]/b)


def run_pair(folder,materials,elevations,heads0,axis,steps,duration):
    """Shared native harness; caller owns scenario-specific independent checks."""
    if (axis not in ('x','y') or isinstance(steps,bool) or not isinstance(steps,int)
            or not 10<=steps<=400 or not math.isfinite(duration) or duration<=0):
        raise ValueError('Invalid pair axis, time resolution or duration.')
    if len(materials)!=2 or len(elevations)!=2 or len(heads0)!=2:
        raise ValueError('Exactly two cells are required.')
    pressure0=[h-z for h,z in zip(heads0,elevations)]
    initial=[reference(h,p)['water_content'] for h,p in zip(pressure0,materials)]
    k=[reference(h,p)['conductivity_'+axis] for h,p in zip(pressure0,materials)]
    g=series_conductance(*k,axis)
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',
           f'addtemplate;filename={MATERIAL}',f'addtemplate;filename={CONNECTOR}']
    quantities=('Storage','head','pressure_head','conductivity_'+axis)
    for i,p in enumerate(materials):
        fields=dict(p,area=1,depth=1,initial_water_content=initial[i],centroid_elevation=elevations[i])
        lines.append(f'create block;type=A1 Reference Soil,name=Cell{i},'+','.join(f'{key}={v:.17g}' for key,v in fields.items()))
        for q in quantities:
            lines.append(f'create observation;type=Observation,name={q}_{i},object=Cell{i},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    lines.append(f'create link;type=A1 Axis Series Diagnostic,from=Cell0,to=Cell1,name=Face,direction_x={int(axis=="x")},face_area=1,distance_s=0.5,distance_e=0.5')
    for q in ('flow','conductance'):
        lines.append(f'create observation;type=Observation,name={q},object=Face,expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=duration,initial_time_step=duration/steps,
                  max_timestep_increase_factor=1,minimum_timestep=1e-10,nr_tolerance=1e-12,
                  nr_block_tolerance=1e-12,update_jacobian_every_iteration='Yes',
                  maximum_time_allowed=120,make_timeseries_uniform='No',record_results='No',
                  alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={key},value={v}' for key,v in settings.items())
    model=folder/'pair.ohq';model.write_text('\n'.join(lines)+'\n')
    raw=run_engine(folder,model)
    initial_observations=dict(flow=g*(heads0[0]-heads0[1]),conductance=g)
    for i in range(2):
        initial_observations.update({f'Storage_{i}':initial[i],f'head_{i}':heads0[i],
                                     f'pressure_head_{i}':pressure0[i],f'conductivity_{axis}_{i}':k[i]})
    times=[t for t,v in raw['flow']]
    if abs(times[-1]/24-duration)>1e-10 or any([t for t,v in series]!=times for series in raw.values()):
        raise ValueError('Incomplete or misaligned native pair observations.')
    placeholders=all(values[0][1]==0 for values in raw.values())
    for name,expected in initial_observations.items():
        if not placeholders and abs(raw[name][0][1]-expected)>1e-8:
            raise ValueError('Unexpected native initial observation '+name)
        raw[name][0]=(0.,expected)
    return raw,initial,model


def trial(folder,axis='x',layer_b=1.,steps=100,hydrostatic=False,reverse=False):
    if axis not in ('x','y') or isinstance(steps,bool) or not isinstance(steps,int) or not 10<=steps<=400:
        raise ValueError('Use axis x/y and 10–400 steps.')
    materials=[dict(DEFAULT,aniso_ratio=3.),dict(DEFAULT,aniso_ratio=3.,layer_multiplier=layer_b)]
    k=[reference(1,p)['conductivity_'+axis] for p in materials]
    g=series_conductance(*k,axis)
    capacity=[p['specific_storage'] for p in materials]  # unit-volume sealed cells
    rate=g*sum(1/c for c in capacity)
    duration=1/rate  # identical nondimensional relaxation horizon across controls
    elevations=[0.,0.] if axis=='x' else [.5,-.5]
    heads0=[2.,2.] if hydrostatic else ([1.5,2.5] if reverse else [2.5,1.5])
    raw,initial,model=run_pair(folder,materials,elevations,heads0,axis,steps,duration)
    times=[t for t,v in raw['flow']]
    mean=sum(c*h for c,h in zip(capacity,heads0))/sum(capacity)
    d0=heads0[0]-heads0[1];d_discrete=d0
    ledger=[0.,0.]
    maxima={key:0. for key in LIMITS}
    continuous_error=0.
    bounds_ok=True
    for index,t_h in enumerate(times):
        if index:
            dt=(t_h-times[index-1])/24
            d_discrete/=1+rate*dt
            exchange=dt*raw['flow'][index][1]
            ledger[0]-=exchange;ledger[1]+=exchange
        expected=[mean+capacity[1]/sum(capacity)*d_discrete,
                  mean-capacity[0]/sum(capacity)*d_discrete]
        d_continuous=d0*math.exp(-rate*t_h/24)
        continuous=[mean+capacity[1]/sum(capacity)*d_continuous,
                    mean-capacity[0]/sum(capacity)*d_continuous]
        heads=[raw[f'head_{i}'][index][1] for i in range(2)]
        storage=[raw[f'Storage_{i}'][index][1] for i in range(2)]
        pressure=[raw[f'pressure_head_{i}'][index][1] for i in range(2)]
        if min(pressure)<=0:
            raise ValueError('Synthetic saturated control left its analytic domain.')
        continuous_error=max(continuous_error,max(abs(a-b) for a,b in zip(heads,continuous)))
        maxima['max_discrete_pressure_error_m']=max(maxima['max_discrete_pressure_error_m'],max(abs(a-b) for a,b in zip(heads,expected)))
        maxima['max_global_storage_residual_m3']=max(maxima['max_global_storage_residual_m3'],abs(sum(storage)-sum(initial)))
        maxima['max_endpoint_cell_ledger_residual_m3']=max(maxima['max_endpoint_cell_ledger_residual_m3'],max(abs(storage[i]-initial[i]-ledger[i]) for i in range(2)))
        maxima['max_darcy_flow_error_m3_day']=max(maxima['max_darcy_flow_error_m3_day'],abs(raw['flow'][index][1]-g*(heads[0]-heads[1])))
        if hydrostatic:
            maxima['max_hydrostatic_head_drift_m']=max(maxima['max_hydrostatic_head_drift_m'],max(abs(a-b) for a,b in zip(heads,heads0)))
        bounds_ok=bounds_ok and all(min(heads0)-1e-8<=h<=max(heads0)+1e-8 for h in heads)
    criteria={name:val<=LIMITS[name] for name,val in maxima.items()}
    criteria.update(head_bounds=bounds_ok)
    return dict(passed=all(criteria.values()),criteria=criteria,maxima=maxima,limits=LIMITS,
                max_continuous_head_error_m=continuous_error,axis=axis,layer_b=layer_b,steps=steps,
                hydrostatic=hydrostatic,reverse=reverse,conductance_m2_day=g,
                duration_days=duration,relaxation_rate_per_day=rate,raw=raw,
                scope='Synthetic saturated orthogonal two-cell diagnostic; not FEM spatial equivalence or full A1 hydrology',
                material_sha256=sha256(MATERIAL),connector_sha256=sha256(CONNECTOR),
                adapter_sha256=sha256(__file__),binary_sha256=sha256(BINARY),model_sha256=sha256(model),
                build=json.loads((BINARY.parent/'build.json').read_text()))
