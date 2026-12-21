"""Bounded source-forced element histories with explicitly inactive cap controllers."""
import json
import math
import os
from pathlib import Path
import re
import subprocess

from hydrology.a1_element_applied import render as render_elements
from hydrology.a1_element_nonlinear import WaterReference,rk_step
from hydrology.a1_element_unsaturated import state,residual_from_storage,nodal_material
from hydrology.a1_material import reference
from hydrology.a1_nodal_registration import observe
from hydrology.a1_node_cap import TEMPLATE,SCALE,TAU
from hydrology.a1_transition import EXCHANGE
from hydrology.a1_unsaturated import inverse
from hydrology.column import ROOT,parse_raw
from validation.reference_history import sha256,write_json


def control(registration,variant):
    g=registration['geometry'];initial=state(g,variant,registration['initial_head_m']);q=registration['rain_total_m3_day']
    rate=max(abs((load-f)/c) for load,f,c in zip(q,initial['spatial_residual_m3_day'],initial['capacity_m2']))
    if rate<=0:raise ValueError('Nontrivial source-forced pressure rate required.')
    return initial,.03/rate


class ForcedReference(WaterReference):
    def __init__(self,registration,variant,panels):
        initial,duration=control(registration,variant)
        if panels not in (2048,4096):raise ValueError('Frozen nested reference panels required.')
        self.registration=registration;self.geometry=registration['geometry'];self.variant=variant;self.duration=duration;self.panels=panels;self.dt=duration/panels
        self.material=nodal_material(variant);self.initial=initial['storage_m3'];self.water=[self.initial]
        for _ in range(panels):self.water.append(rk_step(self.water[-1],self.dt,self.rate))
        self.max_mass_error=max(abs(math.fsum(x)-math.fsum(self.initial)-math.fsum(registration['rain_total_m3_day'])*j*self.dt) for j,x in enumerate(self.water))

    def rate(self,x):return [q-f for q,f in zip(self.registration['rain_total_m3_day'],residual_from_storage(self.geometry,self.variant,x))]


def edges(registration,variant):
    material=nodal_material(variant)
    for e,element in enumerate(registration['geometry']['elements']):
        mult=variant['regions'][element['material_region_id']]['native_material']['layer_multiplier']
        for local,(i,j) in enumerate(((0,1),(1,2),(2,0))):
            a,b=element['nodes'][i],element['nodes'][j];shape=-mult*element['area_m2']*(material['aniso_ratio']*element['gradient_x'][i]*element['gradient_x'][j]+element['gradient_z'][i]*element['gradient_z'][j])
            yield e,local,a,b,shape,element['nodes']


def render(folder,source,registration,variant,steps):
    if steps not in (50,100,200):raise ValueError('Frozen50/100/200 step sequence required.')
    initial,duration=control(registration,variant);g=registration['geometry'];n=len(g['nodes_m']);folder=Path(folder);extra=[];observations=[];declared={};material=nodal_material(variant)
    def obs(name,obj,q,value):
        observations.append(f'create observation;type=Observation,name={name},object={obj},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1');declared[name]=value
    for i in range(n):
        for name,q,value in [('pressure','pressure_head',registration['initial_head_m'][i]),('head','head',initial['head_m'][i]),('water','Storage',initial['storage_m3'][i]),('K','conductivity_y',reference(registration['initial_head_m'][i],material)['conductivity_y'])]:obs(f'{name}_{i}',f'Node{i}',q,value)
    for e,local,a,b,shape,ids in edges(registration,variant):
        q=shape*math.fsum(reference(registration['initial_head_m'][i],material)['conductivity_y'] for i in ids)/3*(initial['head_m'][a]-initial['head_m'][b])
        obs(f'flow_{e}_{local}',f'Edge{e}_{local}','flow',q);obs(f'unlimited_{e}_{local}',f'Edge{e}_{local}','algebraic_flux',q)
    for name in ('Rain','Collector'):
        extra.append(f'create block;type=A1 Exchange Bath Diagnostic,name={name},head=0');obs(name+'_water',name,'Storage',10.)
    for i,q in enumerate(registration['rain_total_m3_day']):
        if q:
            extra.append(f'create link;type=A1 Prescribed Exchange Diagnostic,name=Rain{i},from=Rain,to=Node{i},rate_m3_day={q:.17g}');obs(f'rain_{i}',f'Rain{i}','flow',q)
    for key,cap in registration['pressure_caps'].items():
        i=int(key);watercap=g['lumped_volume_m3'][i]*reference(cap['head_cap_m'],material)['water_content']
        extra.extend([f'create block;type=A1 Nodal Reaction Controller,name=Cap{i},water_cap={watercap:.17g},flux_scale={SCALE:.17g},constraint_time={TAU:.17g},initial_coordinate=1',f'create link;type=A1 Nodal Reaction Transfer,name=Reaction{i},from=Node{i},to=Cap{i}',f'create link;type=A1 Nodal Reaction Closure,name=Closure{i},from=Cap{i},to=Collector'])
        for name,q,value in [('coordinate','Storage',1.),('reaction','reaction',0.),('constraint','constraint',0.),('controlled_head','head',initial['head_m'][i])]:obs(f'{name}_{i}',f'Cap{i}',q,value)
        obs(f'reaction_flow_{i}',f'Reaction{i}','flow',0.);obs(f'closure_flow_{i}',f'Closure{i}','flow',0.)
    settings=dict(simulation_end_time=duration,initial_time_step=duration/steps,max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_block_tolerance=1e-12,update_jacobian_every_iteration='Yes',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='Yes',water_jacobian_assembly='Full')
    model=render_elements(folder,source,g,variant,heads=initial['head_m'],settings_override=settings,pressure_domain='unsaturated',derivative_reference=initial)
    lines=model.read_text().splitlines();first=next(i for i,line in enumerate(lines) if line.startswith('create block;'));lines[first:first]=[f'addtemplate;filename={EXCHANGE}',f'addtemplate;filename={TEMPLATE}'];first_setting=next(i for i,line in enumerate(lines) if line.startswith('setvalue;'));lines[first_setting:first_setting]=extra+observations;model.write_text('\n'.join(lines)+'\n')
    # This derivative payload is for the uncoupled spatial Soil operator, not the augmented DAE.
    (folder/'expected.txt').rename(folder/'uncoupled_spatial_expected.txt');write_json(folder/'nodal_registration.json',registration)
    return model,initial,duration,declared


def trial(folder,source,binary,registration,variant,steps,coarse,fine,*,renderer=None,reaction_scale=SCALE):
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False);model,initial,duration,declared=(render if renderer is None else renderer)(folder,source,registration,variant,steps)
    with (folder/'ohq.log').open('w') as log:p=subprocess.run([str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},stdout=log,stderr=subprocess.STDOUT,timeout=125)
    if p.returncode:raise ValueError('Source-forced native solve failed; preserve logs.')
    details=(folder/'solution_details.txt').read_text();full=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details));refresh=bool(re.search(r'update_jacobian_every_iteration\s*:\s*Yes\b',details));assemblies=re.search(r'Jacobian assemblies\s*:\s*(\d+)',details)
    if not full or not refresh or not assemblies or int(assemblies[1])<=0:raise ValueError('Full/refresh execution not verified.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['water_0']]
    if len(times)!=steps+1 or abs(times[-1]-duration)>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in a]!=times for a in raw.values()) or any(not math.isfinite(v) for a in raw.values() for t,v in a):raise ValueError('Incomplete/nonfinite source-forced history.')
    placeholder=all(a[0][1]==0 for a in raw.values())
    for name,value in declared.items():
        if not placeholder and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected source-forced initial state.')
        raw[name][0]=(0.,value)
    g=registration['geometry'];n=len(g['nodes_m']);material=nodal_material(variant);q=registration['rain_total_m3_day'];catalog=list(edges(registration,variant));caps=registration['pressure_caps'];ledger=[0.]*n;collector=0.;rain=0.;minimum_margin=math.inf;minimum_coordinate=math.inf;maximum_activity=0.;sensors=[]
    errors=dict(reference_resolution_pressure_m=0.,reference_mass_m3=max(coarse.max_mass_error,fine.max_mass_error),native_global_mass_m3=0.,native_local_ledger_m3=0.,constitutive_pressure_m=0.,flow_law_m3_day=0.,rain_link_m3_day=0.,reaction_and_constraint_m3_day=0.,controller_head_m=0.,continuous_pressure_m=0.,continuous_sensor_kPa=0.)
    hmin=math.inf;hmax=-math.inf
    for j,t in enumerate(times):
        h=[raw[f'pressure_{i}'][j][1] for i in range(n)];heads=[raw[f'head_{i}'][j][1] for i in range(n)];water=[raw[f'water_{i}'][j][1] for i in range(n)];_,hc=coarse.at(t);_,hf=fine.at(t);net=[0.]*n;inflow=outflow=0.;ky=[reference(v,material)['conductivity_y'] for v in h];sensor=observe(registration,h);sensor_ref=observe(registration,hf);sensors.append(dict(time_day=t,native_kPa=sensor,reference_kPa=sensor_ref))
        errors['reference_resolution_pressure_m']=max(errors['reference_resolution_pressure_m'],max(abs(a-b) for a,b in zip(hc,hf)));errors['continuous_pressure_m']=max(errors['continuous_pressure_m'],max(abs(a-b) for a,b in zip(h,hf)));errors['continuous_sensor_kPa']=max(errors['continuous_sensor_kPa'],max(abs(sensor[k]-sensor_ref[k]) for k in sensor));errors['native_global_mass_m3']=max(errors['native_global_mass_m3'],abs(math.fsum(water)+raw['Rain_water'][j][1]+raw['Collector_water'][j][1]-math.fsum(initial['storage_m3'])-20))
        errors['constitutive_pressure_m']=max(errors['constitutive_pressure_m'],max(abs(inverse(w/v,material)-p) for w,v,p in zip(water,g['lumped_volume_m3'],h)))
        for e,local,a,b,shape,ids in catalog:
            flow=raw[f'flow_{e}_{local}'][j][1];expected=shape*math.fsum(ky[i] for i in ids)/3*(heads[a]-heads[b]);net[a]-=flow;net[b]+=flow;errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(flow-expected),abs(flow-raw[f'unlimited_{e}_{local}'][j][1]))
        for i,load in enumerate(q):
            if load:
                flow=raw[f'rain_{i}'][j][1];net[i]+=flow;inflow+=flow;errors['rain_link_m3_day']=max(errors['rain_link_m3_day'],abs(flow-load))
        for key,cap in caps.items():
            i=int(key);e=raw[f'reaction_{i}'][j][1];f=raw[f'reaction_flow_{i}'][j][1];c=raw[f'closure_flow_{i}'][j][1];net[i]-=f;outflow+=c;minimum_margin=min(minimum_margin,cap['head_cap_m']-h[i]);minimum_coordinate=min(minimum_coordinate,raw[f'coordinate_{i}'][j][1]);errors['reaction_and_constraint_m3_day']=max(errors['reaction_and_constraint_m3_day'],abs(e),abs(f),abs(c),abs(raw[f'constraint_{i}'][j][1]),abs(e-reaction_scale*(raw[f'coordinate_{i}'][j][1]-1)));errors['controller_head_m']=max(errors['controller_head_m'],abs(raw[f'controlled_head_{i}'][j][1]-heads[i]))
        if j:
            dt=t-times[j-1];rain+=dt*inflow;collector+=dt*outflow
            for i in range(n):ledger[i]+=dt*net[i]
        errors['native_local_ledger_m3']=max(errors['native_local_ledger_m3'],max(abs(w-w0-l) for w,w0,l in zip(water,initial['storage_m3'],ledger)),abs(raw['Rain_water'][j][1]-10+rain),abs(raw['Collector_water'][j][1]-10-collector));hmin=min(hmin,min(h));hmax=max(hmax,max(h));maximum_activity=max(maximum_activity,max(abs(a-b) for a,b in zip(h,registration['initial_head_m'])))
    limits=dict(reference_resolution_pressure_m=1e-8,reference_mass_m3=1e-10,native_global_mass_m3=1e-10,native_local_ledger_m3=1e-9,constitutive_pressure_m=1e-8,flow_law_m3_day=1e-8,rain_link_m3_day=1e-10,reaction_and_constraint_m3_day=1e-10,controller_head_m=1e-8);criteria={k:errors[k]<=v for k,v in limits.items()};criteria.update(cap_head_margin=minimum_margin>=.1,positive_coordinate=minimum_coordinate>=.9,nontrivial_pressure=maximum_activity>=.005,strict_unsaturated=-5<hmin and hmax<-.05)
    write_json(folder/'sensor_histories.json',sensors)
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,steps=steps,actual_steps=len(times)-1,duration_days=duration,minimum_cap_head_margin_m=minimum_margin,minimum_coordinate=minimum_coordinate,maximum_pressure_change_m=maximum_activity,pressure_range_m=[hmin,hmax],Full_active=full,refresh_active=refresh,Jacobian_assemblies=int(assemblies[1]),initial_placeholder_reconstructed=placeholder,model_sha256=sha256(model),component_sha256=sha256(folder/'element_soil_components.json'),binary_sha256=sha256(binary),adapter_sha256=sha256(__file__),scope='Source-forced applied dynamics with all caps inactive; no switching/source-boundary equivalence or physical validation')
