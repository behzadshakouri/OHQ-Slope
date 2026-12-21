"""Reusable nodal water-cap renderer and positive-branch benchmark."""
import json
import math
from pathlib import Path
import re
import os
import subprocess

from hydrology.a1_material import DEFAULT,reference,TEMPLATE as MATERIAL
from hydrology.a1_transition import EXCHANGE
from hydrology.column import ROOT,parse_raw
from validation.reference_history import sha256

TEMPLATE=ROOT/'components/a1_node_cap.json'
MODES=('below','activation','release')
SCALE=.01
TAU=.01


def specification(mode,active_initial=False):
    if mode not in MODES:raise ValueError('Explicit nodal cap mode required.')
    cap=reference(.2,DEFAULT)['water_content'];low=reference(.1,DEFAULT)['water_content'];event=(cap-low)/.01
    h0=.2 if mode=='release' or active_initial else .1;rain=-.01 if mode=='release' else .01;duration=4*event if mode=='activation' else .5*event
    return dict(cap=cap,initial=reference(h0,DEFAULT)['water_content'],h0=h0,rain=rain,duration=duration,initial_coordinate=2. if active_initial else 1.)


def render(folder,source,mode,steps,*,active_initial=False,custom_spec=None,write_jacobian_reference=True):
    s=specification(mode,active_initial) if custom_spec is None else dict(custom_spec);folder=Path(folder).resolve()
    volume=s.get('volume',1.);material=s.get('material',DEFAULT)
    if not math.isfinite(volume) or volume<=0:raise ValueError('Positive physical volume required.')
    if abs(s['initial']/volume-reference(s['h0'],material)['water_content'])>1e-12:raise ValueError('Initial physical water/head mismatch.')
    lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={MATERIAL}',f'addtemplate;filename={EXCHANGE}',f'addtemplate;filename={TEMPLATE}']
    values=dict(material,area=volume,depth=1,centroid_elevation=0,initial_water_content=s['initial']/volume)
    lines.append('create block;type=A1 Reference Soil,name=Soil,'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
    lines.append(f'create block;type=A1 Nodal Reaction Controller,name=Controller,water_cap={s["cap"]:.17g},flux_scale={SCALE:.17g},constraint_time={TAU:.17g},initial_coordinate={s["initial_coordinate"]:.17g}')
    for name in ('Rain','Collector'):lines.append(f'create block;type=A1 Exchange Bath Diagnostic,name={name},head=0')
    lines.extend([f'create link;type=A1 Prescribed Exchange Diagnostic,name=RainFace,from=Rain,to=Soil,rate_m3_day={s["rain"]:.17g}',
                  'create link;type=A1 Nodal Reaction Transfer,name=Reaction,from=Soil,to=Controller',
                  'create link;type=A1 Nodal Reaction Closure,name=Closure,from=Controller,to=Collector'])
    for name,obj,q in [('water','Soil','Storage'),('pressure','Soil','pressure_head'),('coordinate','Controller','Storage'),('reaction','Controller','reaction'),('constraint','Controller','constraint'),('gap','Controller','water_gap'),('rain_water','Rain','Storage'),('collector_water','Collector','Storage'),('inflow','RainFace','flow'),('soil_outflow','Reaction','flow'),('collected','Closure','flow')]:
        lines.append(f'create observation;type=Observation,name={name},object={obj},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=s['duration'],initial_time_step=s['duration']/steps,max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_tolerance=1e-12,nr_block_tolerance=1e-12,maximum_time_allowed=120,n_threads=1,record_results='No',make_timeseries_uniform='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='Yes',water_jacobian_assembly='Full',update_jacobian_every_iteration='Yes')
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items());model=folder/'node_cap.ohq';model.write_text('\n'.join(lines)+'\n')
    j=[[0.]*4 for _ in range(4)];j[0][1]=SCALE
    if active_initial:j[1][0]=-1/TAU;j[3][0]=1/TAU;j[3][1]=-SCALE
    else:j[1][1]=SCALE;j[3][1]=-2*SCALE
    tail=[s['initial'],s['initial_coordinate'],10.,10.];heads=[s['h0'],s['h0'],0.,0.]
    if write_jacobian_reference:(folder/'expected.txt').write_text('4\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in j)+'\n'+' '.join(format(v,'.17g') for v in tail)+'\n'+' '.join(format(v,'.17g') for v in heads)+'\n')
    return model,s


def run(folder,source,binary,mode,steps):
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False);model,s=render(folder,source,mode,steps)
    with (folder/'ohq.log').open('w') as log:process=subprocess.run([str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},timeout=125)
    if process.returncode:raise ValueError('Nodal cap native solve failed; preserve log.')
    details=(folder/'solution_details.txt').read_text();full=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details))
    if not full:raise ValueError('Effective Full not verified.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['water']]
    if len(times)!=steps+1 or abs(times[-1]-s['duration'])>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in values]!=times for values in raw.values()) or any(not math.isfinite(v) for values in raw.values() for t,v in values):raise ValueError('Incomplete/non-finite nodal cap history.')
    initial=dict(water=s['initial'],pressure=s['h0'],coordinate=1.,reaction=0.,constraint=0.,gap=s['cap']-s['initial'],rain_water=10.,collector_water=10.,inflow=s['rain'],soil_outflow=0.,collected=0.)
    placeholder=all(a[0][1]==0 for a in raw.values())
    for name,value in initial.items():
        if not placeholder and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected initial cap state.')
        raw[name][0]=(0.,value)
    errors=dict(water_reference_m3=0.,pressure_reference_m=0.,reaction_reference_m3_day=0.,constraint_residual_m3_day=0.,physical_global_mass_m3=0.,local_mass_ledger_m3=0.,cap_water_violation_m3=0.,negative_reaction_m3_day=0.,transfer_law_m3_day=0.);previous=s['initial'];ledger=0.;collector=0.;minimum_coordinate=2.
    for i,t in enumerate(times):
        if i:
            dt=t-times[i-1];expected=min(previous+dt*s['rain'],s['cap']);reaction=(previous+dt*s['rain']-expected)/dt;previous=expected;ledger+=dt*(raw['inflow'][i][1]-raw['soil_outflow'][i][1]);collector+=dt*raw['collected'][i][1]
        else:expected=s['initial'];reaction=0.
        continuous=min(s['initial']+s['rain']*t,s['cap']);h=(continuous-DEFAULT['porosity']*DEFAULT['maximum_saturation'])/DEFAULT['specific_storage'];water=raw['water'][i][1];e=raw['reaction'][i][1];coordinate=raw['coordinate'][i][1];minimum_coordinate=min(minimum_coordinate,coordinate)
        errors['water_reference_m3']=max(errors['water_reference_m3'],abs(water-expected));errors['pressure_reference_m']=max(errors['pressure_reference_m'],abs(raw['pressure'][i][1]-h));errors['reaction_reference_m3_day']=max(errors['reaction_reference_m3_day'],abs(e-reaction));errors['constraint_residual_m3_day']=max(errors['constraint_residual_m3_day'],abs(raw['constraint'][i][1]));errors['physical_global_mass_m3']=max(errors['physical_global_mass_m3'],abs(water+raw['rain_water'][i][1]+raw['collector_water'][i][1]-s['initial']-20))
        errors['local_mass_ledger_m3']=max(errors['local_mass_ledger_m3'],abs(water-s['initial']-ledger),abs(raw['collector_water'][i][1]-10-collector),abs(raw['rain_water'][i][1]-(10-s['rain']*t)));errors['cap_water_violation_m3']=max(errors['cap_water_violation_m3'],max(water-s['cap'],0.));errors['negative_reaction_m3_day']=max(errors['negative_reaction_m3_day'],max(-e,0.));errors['transfer_law_m3_day']=max(errors['transfer_law_m3_day'],abs(raw['soil_outflow'][i][1]-e),abs(raw['collected'][i][1]-e-raw['constraint'][i][1]),abs(e-SCALE*(coordinate-1)))
    limits=dict(water_reference_m3=1e-10,pressure_reference_m=1e-8,reaction_reference_m3_day=1e-8,constraint_residual_m3_day=1e-10,physical_global_mass_m3=1e-10,local_mass_ledger_m3=1e-10,cap_water_violation_m3=1e-10,negative_reaction_m3_day=1e-10,transfer_law_m3_day=1e-10);criteria={k:v<=limits[k] for k,v in errors.items()};criteria['positive_normalized_coordinate']=minimum_coordinate>=.9
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,mode=mode,steps=steps,minimum_coordinate=minimum_coordinate,Full_active=full,raw=raw,
                scope='Positive nodal water-cap reaction feasibility; rigid coordinate excluded from physical inventory',model_sha256=sha256(model),template_sha256=sha256(TEMPLATE),adapter_sha256=sha256(__file__),binary_sha256=sha256(binary))
