"""Flat-crest local cap complementarity with real saturated A1 Soil storage."""
import math
from pathlib import Path

from hydrology.a1_material import reference,TEMPLATE as MATERIAL
from hydrology.a1_transition import EXCHANGE
from hydrology.column import ROOT,ENGINE,BINARY,run_engine
from validation.reference_history import sha256

TEMPLATE=ROOT/'components/a1_crest_cap_diagnostic.json'
MODES=('below_cap','rain_to_cap','zero_rain_relief')


def specification(variant,mode):
    if mode not in MODES:raise ValueError('Unknown crest-cap mode.')
    material=variant['regions'][3]['native_material']
    crest=5.7;centre=5.45;distance=crest-centre;volume=.5
    cap=crest+variant['crest_pressure_cap_m'];g=material['K_sat_original']*material['layer_multiplier']/distance
    capacity=volume*material['specific_storage'];rain=.72
    initial=centre+.1;threshold=cap-rain/g;event=capacity*(threshold-initial)/rain
    if event<=0:raise ValueError('Rain-cap benchmark must begin below the activation threshold.')
    tau=capacity/g
    if mode=='zero_rain_relief':rain=0.;initial=cap+.1;duration=4*tau
    else:duration=.5*event if mode=='below_cap' else event+4*tau
    return dict(material=material,mode=mode,crest=crest,centre=centre,distance=distance,volume=volume,
                cap=cap,g=g,capacity=capacity,rain=rain,initial=initial,event=event,tau=tau,duration=duration)


def continuous(s,t):
    if t<0 or t>s['duration']+1e-10:raise ValueError('Outside benchmark window.')
    if s['mode']=='zero_rain_relief':return s['cap']+(s['initial']-s['cap'])*math.exp(-t/s['tau'])
    if t<=s['event']:return s['initial']+s['rain']*t/s['capacity']
    return s['cap']-s['rain']/s['g']*math.exp(-(t-s['event'])/s['tau'])


def backward_euler(s,previous,dt):
    predicted=previous+dt*s['rain']/s['capacity']
    threshold=s['cap']-s['rain']/s['g']
    if predicted<=threshold:return predicted
    return (s['capacity']*previous+dt*s['g']*s['cap'])/(s['capacity']+dt*s['g'])


def execute(folder,s,steps):
    if isinstance(steps,bool) or not isinstance(steps,int) or not 10<=steps<=400:raise ValueError('Use10–400 steps.')
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    initial_water=reference(s['initial']-s['centre'],s['material'])['water_content'];initial_storage=s['volume']*initial_water
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',f'addtemplate;filename={MATERIAL}',f'addtemplate;filename={EXCHANGE}',f'addtemplate;filename={TEMPLATE}']
    values=dict(s['material'],area=1,depth=.5,centroid_elevation=s['centre'],initial_water_content=initial_water)
    lines.append('create block;type=A1 Reference Soil,name=Cell,'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
    for name in ('Rain','Excess'):lines.append(f'create block;type=A1 Exchange Bath Diagnostic,name={name},head={s["cap"]:.17g}')
    lines.append(f'create link;type=A1 Prescribed Exchange Diagnostic,name=RainFace,from=Rain,to=Cell,rate_m3_day={s["rain"]:.17g}')
    lines.append(f'create link;type=A1 Crest Excess Diagnostic,name=CapFace,from=Cell,to=Excess,rain_rate={s["rain"]:.17g},face_area=1,half_distance={s["distance"]:.17g}')
    for name,obj,quantity in [('head','Cell','head'),('pressure','Cell','pressure_head'),('storage','Cell','Storage'),('rain_storage','Rain','Storage'),('excess_storage','Excess','Storage'),('rain','RainFace','flow'),('excess','CapFace','flow'),('face_head','CapFace','face_head'),('cap_gap','CapFace','cap_gap'),('complementarity','CapFace','complementarity'),('conductance','CapFace','conductance')]:
        lines.append(f'create observation;type=Observation,name={name},object={obj},expression={quantity},observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=s['duration'],initial_time_step=s['duration']/steps,
                  max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_tolerance=1e-12,nr_block_tolerance=1e-12,
                  update_jacobian_every_iteration='Yes',maximum_time_allowed=120,make_timeseries_uniform='No',record_results='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'crest_cap.ohq';model.write_text('\n'.join(lines)+'\n');raw=run_engine(folder,model)
    times=[t/24 for t,v in raw['head']]
    if len(times)<2 or abs(times[-1]-s['duration'])>1e-10 or any([t/24 for t,v in values]!=times for values in raw.values()):raise ValueError('Incomplete crest-cap window.')
    if any(b<=a for a,b in zip(times,times[1:])) or any(not math.isfinite(v) for values in raw.values() for t,v in values):raise ValueError('Invalid crest-cap history.')
    initial_g=reference(s['initial']-s['centre'],s['material'])['conductivity_y']/s['distance']
    q0=max(s['rain']-initial_g*(s['cap']-s['initial']),0.)
    fh0=s['initial']+(s['rain']-q0)/initial_g
    initial=dict(head=s['initial'],pressure=s['initial']-s['centre'],storage=initial_storage,rain_storage=10.,excess_storage=10.,rain=s['rain'],excess=q0,face_head=fh0,cap_gap=s['cap']-fh0,complementarity=q0*(s['cap']-fh0),conductance=initial_g)
    placeholders=all(v[0][1]==0 for v in raw.values())
    for key,value in initial.items():
        if not placeholders and abs(raw[key][0][1]-value)>1e-8:raise ValueError('Unexpected native initial value.')
        raw[key][0]=(0.,value)
    return raw,model,initial_storage


def run(folder,variant,mode,steps):
    s=specification(variant,mode)
    raw,model,initial_storage=execute(folder,s,steps)
    times=[t/24 for t,v in raw['head']]
    errors=dict(native_vs_BE_head_m=0.,continuous_head_m=0.,global_mass_m3=0.,local_endpoint_ledger_m3=0.,flow_law_m3_day=0.,face_cap_head_m=0.,complementarity_product=0.,rain_inventory_m3=0.)
    be=s['initial'];infiltration_ledger=0.
    for i,t in enumerate(times):
        h=raw['head'][i][1];r=raw['rain'][i][1];e=raw['excess'][i][1]
        if i:
            dt=t-times[i-1];be=backward_euler(s,be,dt);infiltration_ledger+=dt*(r-e)
        errors['native_vs_BE_head_m']=max(errors['native_vs_BE_head_m'],abs(h-be))
        errors['continuous_head_m']=max(errors['continuous_head_m'],abs(h-continuous(s,t)))
        errors['global_mass_m3']=max(errors['global_mass_m3'],abs(raw['storage'][i][1]+raw['rain_storage'][i][1]+raw['excess_storage'][i][1]-initial_storage-20))
        errors['local_endpoint_ledger_m3']=max(errors['local_endpoint_ledger_m3'],abs(raw['storage'][i][1]-initial_storage-infiltration_ledger))
        errors['rain_inventory_m3']=max(errors['rain_inventory_m3'],abs(10-raw['rain_storage'][i][1]-s['rain']*t))
        errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(r-s['rain']),abs(e-max(s['rain']-s['g']*(s['cap']-h),0.)))
        errors['face_cap_head_m']=max(errors['face_cap_head_m'],max(raw['face_head'][i][1]-s['cap'],0.))
        errors['complementarity_product']=max(errors['complementarity_product'],abs(raw['complementarity'][i][1]))
    limits=dict(native_vs_BE_head_m=1e-8,global_mass_m3=1e-10,local_endpoint_ledger_m3=1e-9,flow_law_m3_day=1e-8,face_cap_head_m=1e-8,complementarity_product=1e-8,rain_inventory_m3=1e-10)
    criteria={k:errors[k]<=limit for k,limit in limits.items()}
    criteria['nonnegative_excess']=min(v for t,v in raw['excess'])>=-1e-10
    if mode=='below_cap':criteria['inactive_excess']=max(v for t,v in raw['excess'])<=1e-8
    else:criteria['active_excess']=max(v for t,v in raw['excess'])>1e-4
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,mode=mode,steps=steps,specification=s,raw=raw,
                scope='Local saturated crest-cap FV diagnostic; no unsaturated/skew/full slope or FEM active-set reproduction',
                material_sha256=sha256(MATERIAL),exchange_sha256=sha256(EXCHANGE),template_sha256=sha256(TEMPLATE),adapter_sha256=sha256(__file__),binary_sha256=sha256(BINARY),model_sha256=sha256(model))
