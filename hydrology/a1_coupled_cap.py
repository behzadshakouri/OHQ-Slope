"""Synthetic positive-cap activation with native spatial Soil coupling and QP audit."""
import math
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from hydrology.a1_cap_reference import quadratic_step
from hydrology.a1_elements import operator
from hydrology.a1_element_applied import render as render_elements
from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_material import reference
from hydrology.a1_source_forced import edges
from hydrology.a1_node_cap import TEMPLATE,SCALE,TAU
from hydrology.a1_transition import EXCHANGE
from hydrology.column import parse_raw
from validation.reference_history import sha256,write_json

BASE=10.
GAP=.001


def control(registration,variant):
    assembled=operator(registration['geometry'],variant);c=assembled['capacity_m2'];q=registration['rain_total_m3_day'];rate=max(abs(a/b) for a,b in zip(q,c))
    if rate<=0:raise ValueError('Positive source forcing required.')
    return assembled,.003/rate,{int(i):GAP for i in registration['pressure_caps']}


def render(folder,source,registration,variant,steps,*,balanced_constraint=False,scaled_ledgers=False,constraint_steps=1000,jacobian_relative_step=1e-7):
    if steps not in (50,100,200) or constraint_steps not in (100,1000) or jacobian_relative_step not in (1e-7,1e-8):raise ValueError('Frozen steps and reviewed100/1000 constraint scales required.')
    folder=Path(folder);g=registration['geometry'];n=len(g['nodes_m']);assembled,duration,caps=control(registration,variant);material=nodal_material(variant);tau=constraint_steps*duration/steps if balanced_constraint else TAU;baseK=material['K_sat_original'];extra=[];obs=[];declared={}
    def observe(name,obj,q,value):obs.append(f'create observation;type=Observation,name={name},object={obj},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1');declared[name]=value
    for i,(_,z) in enumerate(g['nodes_m']):
        for name,q,value in [('head','head',BASE),('pressure','pressure_head',BASE-z),('water','Storage',g['lumped_volume_m3'][i]*reference(BASE-z,material)['water_content']),('K','conductivity_y',baseK)]:observe(f'{name}_{i}',f'Node{i}',q,value)
    for e,local,a,b,shape,ids in edges(registration,variant):
        observe(f'flow_{e}_{local}',f'Edge{e}_{local}','flow',0.);observe(f'unlimited_{e}_{local}',f'Edge{e}_{local}','algebraic_flux',0.)
    ledger_stock=2*math.fsum(abs(v) for v in registration['rain_total_m3_day'])*duration if scaled_ledgers else 10.
    if ledger_stock<=0:raise ValueError('Positive bounded auxiliary ledger stock required.')
    if scaled_ledgers:
        ledger=json.loads(EXCHANGE.read_text())['A1 Exchange Bath Diagnostic'];ledger['Storage']['initial_value_expression']='initial_storage';ledger['initial_storage']=dict(type='value',default='1',unit='m^3')
        write_json(folder/'cap_ledger_components.json',{'A1 Coupled Cap Ledger':ledger})
    for name in ('Rain','Collector'):
        extra.append(f'create block;type=A1 Coupled Cap Ledger,name={name},head=0,initial_storage={ledger_stock:.17g}' if scaled_ledgers else f'create block;type=A1 Exchange Bath Diagnostic,name={name},head=0');observe(name+'_water',name,'Storage',ledger_stock)
    for i,q in enumerate(registration['rain_total_m3_day']):
        if q:extra.append(f'create link;type=A1 Prescribed Exchange Diagnostic,name=Rain{i},from=Rain,to=Node{i},rate_m3_day={q:.17g}');observe(f'rain_{i}',f'Rain{i}','flow',q)
    for i in caps:
        watercap=g['lumped_volume_m3'][i]*reference(BASE+GAP-g['nodes_m'][i][1],material)['water_content']
        extra.extend([f'create block;type=A1 Nodal Reaction Controller,name=Cap{i},water_cap={watercap:.17g},flux_scale={SCALE:.17g},constraint_time={tau:.17g},initial_coordinate=1',f'create link;type=A1 Nodal Reaction Transfer,name=Reaction{i},from=Node{i},to=Cap{i}',f'create link;type=A1 Nodal Reaction Closure,name=Closure{i},from=Cap{i},to=Collector'])
        for name,q,value in [('coordinate','Storage',1.),('reaction','reaction',0.),('constraint','constraint',0.),('controlled_head','head',BASE)]:observe(f'{name}_{i}',f'Cap{i}',q,value)
        observe(f'reaction_flow_{i}',f'Reaction{i}','flow',0.);observe(f'closure_flow_{i}',f'Closure{i}','flow',0.)
    settings=dict(simulation_end_time=duration,initial_time_step=duration/steps,max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_block_tolerance=1e-12,update_jacobian_every_iteration='Yes',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='Yes',water_jacobian_assembly='Full')
    if jacobian_relative_step!=1e-7:settings['water_jacobian_relative_step']=jacobian_relative_step
    model=render_elements(folder,source,g,variant,heads=[BASE]*n,settings_override=settings);lines=model.read_text().splitlines();first=next(i for i,line in enumerate(lines) if line.startswith('create block;'));lines[first:first]=[f'addtemplate;filename={EXCHANGE}',f'addtemplate;filename={TEMPLATE}']+([f'addtemplate;filename={folder}/cap_ledger_components.json'] if scaled_ledgers else []);first=next(i for i,line in enumerate(lines) if line.startswith('setvalue;'));lines[first:first]=extra+obs;model.write_text('\n'.join(lines)+'\n');(folder/'expected.txt').rename(folder/'uncoupled_spatial_expected.txt')
    write_json(folder/'synthetic_cap_scope.json',dict(initial_total_head_m=BASE,total_head_caps_m={str(i):BASE+v for i,v in caps.items()},source_cap_values_replaced=True,balanced_constraint=balanced_constraint,constraint_time_day=tau,**(dict(scaled_ledgers=True,initial_ledger_storage_m3=ledger_stock) if scaled_ledgers else {}),scope='Synthetic positive saturated coupling control, not source boundary history'))
    return model,declared,assembled,duration,caps


def trial(folder,source,binary,registration,variant,steps,coarse,fine,*,balanced_constraint=False,raw_replay=None,scaled_ledgers=False,constraint_steps=1000,jacobian_relative_step=1e-7,render_profile=None,initial_reference_increment=None,reaction_scale=SCALE,control_mode='activation'):
    import numpy as np
    if control_mode not in ('activation','release') or not math.isfinite(reaction_scale) or reaction_scale<=0:raise ValueError('Explicit cap mode and positive reaction scale required.')
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False);renderer=render if render_profile is None else render_profile;model,declared,assembled,duration,caps=renderer(folder,source,registration,variant,steps,balanced_constraint=balanced_constraint,scaled_ledgers=scaled_ledgers,constraint_steps=constraint_steps,jacobian_relative_step=jacobian_relative_step)
    for line in model.read_text().splitlines():
        if line.startswith('create block;') and 'Reaction Controller' in line:
            fields=dict(v.split('=',1) for v in line.split(';',1)[1].split(','))
            if not math.isclose(float(fields['flux_scale']),reaction_scale,rel_tol=1e-12):raise ValueError('Audit reaction scale differs from native model.')
    if render_profile is not None and raw_replay is not None:raise ValueError('Custom profile replay requires its own input proof.')
    if raw_replay is None:
        with (folder/'ohq.log').open('w') as log:p=subprocess.run([str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},stdout=log,stderr=subprocess.STDOUT,timeout=125)
        if p.returncode:raise ValueError('Coupled cap solve failed; preserve logs.')
        execution=dict(mode='native',raw_sha256=sha256(folder/'raw_observations.txt'))
    else:
        original=Path(raw_replay).resolve()
        if model.read_text()!=(original/'element_soil.ohq').read_text().replace(str(original),str(folder)) or any(sha256(folder/f)!=sha256(original/f) for f in ('element_soil_components.json','initial.json','uncoupled_spatial_expected.txt','synthetic_cap_scope.json')+ (('cap_ledger_components.json',) if scaled_ledgers else ())):raise ValueError('Replay native inputs differ; do not reuse trajectory.')
        for f in ('raw_observations.txt','solution_details.txt'):shutil.copy2(original/f,folder/f)
        execution=dict(mode='re-audit preserved native output',source=str(original),raw_sha256=sha256(original/'raw_observations.txt'))
    details=(folder/'solution_details.txt').read_text();full=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details));refresh=bool(re.search(r'update_jacobian_every_iteration\s*:\s*Yes\b',details));assemblies=re.search(r'Jacobian assemblies\s*:\s*(\d+)',details)
    effective_step=re.search(r'water_jacobian_relative_step\s*:\s*(\S+)',details)
    if not full or not refresh or not assemblies or int(assemblies[1])<=0 or not effective_step or not math.isclose(float(effective_step[1]),jacobian_relative_step,rel_tol=1e-12):raise ValueError('Full/refresh/FD resolution execution not verified.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['water_0']]
    if len(times)!=steps+1 or abs(times[-1]-duration)>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in a]!=times for a in raw.values()) or any(not math.isfinite(v) for a in raw.values() for t,v in a):raise ValueError('Incomplete/nonfinite coupled history.')
    placeholder=all(a[0][1]==0 for a in raw.values())
    for name,value in declared.items():
        if not placeholder and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected coupled cap initial observation.')
        raw[name][0]=(0.,value)
    bath_initial=declared['Rain_water'];g=registration['geometry'];n=len(g['nodes_m']);material=nodal_material(variant);baseK=material['K_sat_original'];s=np.array(assembled['stiffness_m2_day']);c=np.array(assembled['capacity_m2']);q=np.array(registration['rain_total_m3_day']);initial_v=np.zeros(n) if initial_reference_increment is None else np.array(initial_reference_increment,dtype=float);v=initial_v.copy();working=set();water0=np.array([declared[f'water_{i}'] for i in range(n)]);ledger=np.zeros(n);rain=collector=0.;catalog=list(edges(registration,variant));minimum_pressure=math.inf;minimum_coordinate=math.inf;maximum_reaction=0.;first_active=None;history=[]
    if len(initial_v)!=n or not np.all(np.isfinite(initial_v)) or any(abs(declared[f'head_{i}']-BASE-initial_v[i])>1e-12 for i in range(n)):raise ValueError('Independent reference initial head differs from native initial declaration.')
    errors=dict(native_discrete_head_m=0.,native_discrete_reaction_m3_day=0.,reference_resolution_head_m=0.,reference_KKT_m3_day=max(coarse.KKT,fine.KKT),native_global_mass_m3=0.,native_local_ledger_m3=0.,flow_law_m3_day=0.,constraint_m3_day=0.,negative_reaction_m3_day=0.,cap_water_violation_m3=0.,controller_head_m=0.,constant_K_m_day=0.,fine_reference_head_m=0.)
    for j,t in enumerate(times):
        head=np.array([raw[f'head_{i}'][j][1] for i in range(n)]);water=np.array([raw[f'water_{i}'][j][1] for i in range(n)]);net=np.zeros(n);inflow=outflow=0.;reaction=np.zeros(n)
        if j:
            dt=t-times[j-1];v,expected_e,working,review=quadratic_step(np.diag(c/dt)+s,c*v/dt+q,v,caps,working);errors['reference_KKT_m3_day']=max(errors['reference_KKT_m3_day'],review['KKT'])
        else:expected_e=np.zeros(n)
        errors['native_discrete_head_m']=max(errors['native_discrete_head_m'],float(np.max(np.abs(head-BASE-v))));errors['reference_resolution_head_m']=max(errors['reference_resolution_head_m'],float(np.max(np.abs(coarse.at(t)-fine.at(t)))));errors['fine_reference_head_m']=max(errors['fine_reference_head_m'],float(np.max(np.abs(head-BASE-fine.at(t)))));errors['native_global_mass_m3']=max(errors['native_global_mass_m3'],abs(math.fsum(water)+raw['Rain_water'][j][1]+raw['Collector_water'][j][1]-math.fsum(water0)-2*bath_initial))
        for e,local,a,b,shape,ids in catalog:
            flow=raw[f'flow_{e}_{local}'][j][1];expected=shape*baseK*(head[a]-head[b]);net[a]-=flow;net[b]+=flow;errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(flow-expected),abs(flow-raw[f'unlimited_{e}_{local}'][j][1]))
        for i,load in enumerate(q):
            if load:
                flow=raw[f'rain_{i}'][j][1];net[i]+=flow;inflow+=flow;errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(flow-load))
        for i,cap in caps.items():
            e=raw[f'reaction_{i}'][j][1];f=raw[f'reaction_flow_{i}'][j][1];cl=raw[f'closure_flow_{i}'][j][1];reaction[i]=e;net[i]-=f;outflow+=cl;maximum_reaction=max(maximum_reaction,e);minimum_coordinate=min(minimum_coordinate,raw[f'coordinate_{i}'][j][1]);errors['constraint_m3_day']=max(errors['constraint_m3_day'],abs(raw[f'constraint_{i}'][j][1]));errors['negative_reaction_m3_day']=max(errors['negative_reaction_m3_day'],max(-e,0.));errors['controller_head_m']=max(errors['controller_head_m'],abs(raw[f'controlled_head_{i}'][j][1]-head[i]));errors['cap_water_violation_m3']=max(errors['cap_water_violation_m3'],max(water[i]-(water0[i]+c[i]*(cap-initial_v[i])),0.));errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(f-e),abs(cl-e-raw[f'constraint_{i}'][j][1]),abs(e-reaction_scale*(raw[f'coordinate_{i}'][j][1]-1)))
            if e>1e-6 and first_active is None:first_active=t
        errors['native_discrete_reaction_m3_day']=max(errors['native_discrete_reaction_m3_day'],float(np.max(np.abs(reaction-expected_e))))
        if j:ledger+=dt*net;rain+=dt*inflow;collector+=dt*outflow
        errors['native_local_ledger_m3']=max(errors['native_local_ledger_m3'],float(np.max(np.abs(water-water0-ledger))),abs(raw['Rain_water'][j][1]-bath_initial+rain),abs(raw['Collector_water'][j][1]-bath_initial-collector));errors['constant_K_m_day']=max(errors['constant_K_m_day'],max(abs(raw[f'K_{i}'][j][1]-baseK) for i in range(n)));minimum_pressure=min(minimum_pressure,min(raw[f'pressure_{i}'][j][1] for i in range(n)));history.append(dict(time_day=t,native_head_m=head.tolist(),discrete_reference_head_m=(BASE+v).tolist(),native_reaction_m3_day=reaction.tolist(),discrete_reference_reaction_m3_day=expected_e.tolist()))
    limits=dict(native_discrete_head_m=1e-8,native_discrete_reaction_m3_day=1e-8,reference_resolution_head_m=1e-6,reference_KKT_m3_day=1e-9,native_global_mass_m3=1e-10,native_local_ledger_m3=1e-9,flow_law_m3_day=1e-8,constraint_m3_day=1e-10,negative_reaction_m3_day=1e-10,cap_water_violation_m3=1e-10,controller_head_m=1e-8,constant_K_m_day=1e-10);criteria={k:errors[k]<=value for k,value in limits.items()};criteria.update(positive_pressure=minimum_pressure>1.,positive_coordinate=minimum_coordinate>=.9)
    if control_mode=='activation':criteria.update(active_reaction=maximum_reaction>1e-6,activation_after_initial=first_active is not None and first_active>0)
    else:
        released=[i for i,cap in caps.items() if abs(initial_v[i]-cap)<=1e-10];drop=min([BASE+initial_v[i]-head[i] for i in released] or [0.]);criteria.update(initial_caps_present=bool(released),initial_caps_released=drop>=1e-4,no_positive_release_reaction=maximum_reaction<=1e-8)
    minimum_ledger=min(value for name in ('Rain_water','Collector_water') for t,value in raw[name]);criteria['positive_ledger']=minimum_ledger>0
    criteria={k:bool(value) for k,value in criteria.items()}
    write_json(folder/'comparison_histories.json',history);write_json(folder/'state_final.json',dict(head_m=head.tolist(),storage_m3=water.tolist(),reaction_m3_day=reaction.tolist(),discrete_reference_head_m=(BASE+v).tolist(),scope='Retained synthetic saturated activation state; not a source final history'))
    return dict(passed=all(criteria.values()),execution=execution,control_mode=control_mode,reaction_scale_m3_day=reaction_scale,balanced_constraint=balanced_constraint,scaled_ledgers=scaled_ledgers,constraint_steps=constraint_steps,jacobian_relative_step=jacobian_relative_step,initial_ledger_storage_m3=bath_initial,minimum_ledger_storage_m3=minimum_ledger,criteria=criteria,errors=errors,limits=limits,steps=steps,actual_steps=len(times)-1,duration_days=duration,maximum_reaction_m3_day=maximum_reaction,first_active_day=first_active,minimum_coordinate=minimum_coordinate,minimum_pressure_m=minimum_pressure,Full_active=full,refresh_active=refresh,Jacobian_assemblies=int(assemblies[1]),initial_placeholder_reconstructed=placeholder,model_sha256=sha256(model),component_sha256=sha256(folder/'element_soil_components.json'),binary_sha256=sha256(binary),adapter_sha256=sha256(__file__),scope='Synthetic positive saturated cap activation only; not source zero seepage/physical validation')
