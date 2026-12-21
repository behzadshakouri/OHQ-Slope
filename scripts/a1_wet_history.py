"""One bounded native wet-start history vs retained nonlinear BE; no refinement."""
import argparse
import copy
import json
import math
import os
from pathlib import Path
import re
import subprocess

from hydrology.a1_material import reference
from hydrology.a1_nodal_registration import register
from hydrology.a1_scaled_water import MU, REACTION_SCALE
from hydrology.a1_source_forced import edges
from hydrology.a1_wet_native import render
from hydrology.a1_wet_residual import AugmentedResidual
from hydrology.a1_zero_cap import W_TOL, head_from_water
from hydrology.column import ROOT,parse_raw
from scripts.a1_element_nonlinear import candidate
from validation.reference_history import sha256,write_json


def prepare(folder,source,nodal,variant,duration):
    model=AugmentedResidual(nodal,variant);g=nodal['geometry'];pressure=[-.02]*40;water,_=model.law.evaluate(pressure);file=render(folder,source,nodal,variant,pressure,[0.]*40,duration/50);template=folder/'wet_components.json';before=json.loads(template.read_text());after=copy.deepcopy(before)
    for name,block in after.items():
        if name.startswith('A1 Element Edge '):block['physical_flow']=dict(type='expression',expression='flow*water_scale.s',unit='m^3/day')
    stripped=copy.deepcopy(after)
    for name,block in stripped.items():
        if name.startswith('A1 Element Edge '):block.pop('physical_flow')
    if stripped!=before:raise ValueError('Observation-only template change failed.')
    write_json(template,after);write_json(folder/'observation_only_template_proof.json',dict(passed=True,baseline_components=before,added_only='Edge physical_flow=flow*water_scale.s'))
    declared={};observations=[]
    def obs(name,obj,q,value):declared[name]=float(value);observations.append(f'create observation;type=Observation,name={name},object={obj},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    h=[p+z for p,(_,z) in zip(pressure,g['nodes_m'])];k=reference(-.02,model.law.material)['conductivity_y']
    for i in range(40):
        for name,q,value in [('water','physical_water',water[i]),('pressure','pressure_head',-.02),('head','head',h[i]),('K','conductivity_y',k)]:obs(f'{name}_{i}',f'Node{i}',q,value)
    for e,local,a,b,shape,ids in edges(nodal,variant):
        flow=shape*k*(h[a]-h[b]);obs(f'flow_{e}_{local}',f'Edge{e}_{local}','physical_flow',flow);obs(f'unlimited_{e}_{local}',f'Edge{e}_{local}','algebraic_flux',flow)
    for name in ('Rain','Collector'):obs(name+'_water',name,'physical_water',10.)
    for i,q in enumerate(nodal['rain_total_m3_day']):
        if q:obs(f'rain_{i}',f'Rain{i}','physical_flow',q)
    for i in model.caps:
        for name,q,value in [('coordinate','Storage',1.),('reaction','reaction',0.),('constraint','constraint',0.),('controlled_head','head',h[i])]:obs(f'{name}_{i}',f'Cap{i}',q,value)
        obs(f'reaction_flow_{i}',f'Reaction{i}','physical_flow',0.);obs(f'closure_flow_{i}',f'Closure{i}','physical_flow',0.)
    settings=dict(simulation_end_time=duration,max_timestep_increase_factor=1,minimum_timestep=1e-12,write_solution_details='Yes',alloutputfile='',observed_outputfile='observations.csv');lines=[]
    for line in file.read_text().splitlines():
        if line.startswith('setvalue;') and any(f'quantity={key},' in line for key in settings):continue
        lines.append(line)
    i=next(i for i,line in enumerate(lines) if line.startswith('setvalue;'));lines[i:i]=observations;lines.extend(f'setvalue;object=system,quantity={key},value={value}' for key,value in settings.items());file.write_text('\n'.join(lines)+'\n');write_json(folder/'declared_initial.json',declared);return file,declared,model


def assess(folder,nodal,variant,model,declared,duration,history,*,reaction_origin=1.,relative_step=1e-6,audit_output=None,steps=50):
    details=(folder/'solution_details.txt').read_text();full=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details));refresh=bool(re.search(r'update_jacobian_every_iteration\s*:\s*Yes\b',details));step=re.search(r'water_jacobian_relative_step\s*:\s*(\S+)',details)
    if not full or not refresh or not step or not math.isclose(float(step[1]),relative_step,rel_tol=1e-12):raise ValueError('Full/refresh/FD execution unverified.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['water_0']]
    if set(raw)!=set(declared) or len(times)!=steps+1 or abs(times[-1]-duration)>1e-10 or any(abs(t-j*duration/steps)>1e-12 for j,t in enumerate(times)) or any([t/24 for t,v in rows]!=times for rows in raw.values()) or any(not math.isfinite(v) for rows in raw.values() for t,v in rows):raise ValueError('Incomplete/nonfinite/nonuniform requested wet-start history.')
    placeholder=all(rows[0][1]==0 for rows in raw.values())
    for name,value in declared.items():
        if not placeholder and abs(raw[name][0][1]-value)>1e-8:raise ValueError('Unexpected native wet initial observation.')
        raw[name][0]=(0.,value)
    errors=dict(volumetric_water=0.,raw_point_head_m=0.,reaction_BE_m3_day=0.,global_mass_m3=0.,local_ledger_m3=0.,flow_law_m3_day=0.,rain_m3_day=0.,constraint_m3_day=0.,negative_reaction_m3_day=0.,cap_water_excess_m3=0.,controller_head_m=0.,forward_water_content=0.,forward_K_m_day=0.)
    g=nodal['geometry'];p=model.law.material;catalog=list(edges(nodal,variant));x0=[declared[f'water_{i}'] for i in range(40)];ledger=[0.]*40;rain=collector=0.;head_bands=K_bands=True;minimum_water=math.inf;minimum_u=math.inf;max_band=0.;first_active=None;first_ref=next(j+1 for j,row in enumerate(history) if row['reaction_m3_day'][0]>1e-6);rows=[]
    for j,t in enumerate(times):
        reference_state=dict(pressure_m=[-.02]*40,water_m3=x0,reaction_m3_day=[0.]*40) if j==0 else history[j-1]
        if j and abs(t-reference_state['time_day'])>1e-12:raise ValueError('Retained BE grid differs.')
        h=[raw[f'pressure_{i}'][j][1] for i in range(40)];head=[raw[f'head_{i}'][j][1] for i in range(40)];x=[raw[f'water_{i}'][j][1] for i in range(40)];ky=[raw[f'K_{i}'][j][1] for i in range(40)];net=[0.]*40;inflow=outflow=0.;bands=[]
        for i,volume in enumerate(g['lumped_volume_m3']):
            w=reference_state['water_m3'][i]/volume;lo=head_from_water(w-W_TOL,p);hi=head_from_water(w+W_TOL,p);klo=reference(lo,p)['conductivity_y'];khi=reference(hi,p)['conductivity_y'];head_bands=head_bands and lo<=h[i]<=hi;K_bands=K_bands and klo-1e-10<=ky[i]<=khi+1e-10;max_band=max(max_band,hi-lo);bands.append([lo,hi]);forward=reference(h[i],p)
            errors['volumetric_water']=max(errors['volumetric_water'],abs(x[i]-reference_state['water_m3'][i])/volume);errors['raw_point_head_m']=max(errors['raw_point_head_m'],abs(h[i]-reference_state['pressure_m'][i]));errors['forward_water_content']=max(errors['forward_water_content'],abs(x[i]/volume-forward['water_content']));errors['forward_K_m_day']=max(errors['forward_K_m_day'],abs(ky[i]-forward['conductivity_y']))
        for e,local,a,b,shape,ids in catalog:
            flow=raw[f'flow_{e}_{local}'][j][1];expected=shape*math.fsum(ky[i] for i in ids)/3*(head[a]-head[b]);net[a]-=flow;net[b]+=flow;errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(flow-expected),abs(flow-raw[f'unlimited_{e}_{local}'][j][1]))
        for i,q in enumerate(nodal['rain_total_m3_day']):
            if q:
                f=raw[f'rain_{i}'][j][1];net[i]+=f;inflow+=f;errors['rain_m3_day']=max(errors['rain_m3_day'],abs(f-q))
        for i in model.caps:
            e=raw[f'reaction_{i}'][j][1];phi=raw[f'constraint_{i}'][j][1];f=raw[f'reaction_flow_{i}'][j][1];c=raw[f'closure_flow_{i}'][j][1];u=raw[f'coordinate_{i}'][j][1];net[i]-=f;outflow+=c;minimum_u=min(minimum_u,u);errors['reaction_BE_m3_day']=max(errors['reaction_BE_m3_day'],abs(e-reference_state['reaction_m3_day'][i]));errors['constraint_m3_day']=max(errors['constraint_m3_day'],abs(phi));errors['negative_reaction_m3_day']=max(errors['negative_reaction_m3_day'],max(-e,0.));errors['cap_water_excess_m3']=max(errors['cap_water_excess_m3'],max(x[i]-model.cap_eta[i]*MU,0.));errors['controller_head_m']=max(errors['controller_head_m'],abs(raw[f'controlled_head_{i}'][j][1]-head[i]));errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(f-e),abs(c-e-phi),abs(e-REACTION_SCALE*(u-reaction_origin)))
        if j and raw['reaction_0'][j][1]>1e-6 and first_active is None:first_active=j
        if j:
            dt=t-times[j-1];rain+=dt*inflow;collector+=dt*outflow
            for i in range(40):ledger[i]+=dt*net[i]
        errors['global_mass_m3']=max(errors['global_mass_m3'],abs(math.fsum(x)+raw['Rain_water'][j][1]+raw['Collector_water'][j][1]-math.fsum(x0)-20));errors['local_ledger_m3']=max(errors['local_ledger_m3'],max(abs(x[i]-x0[i]-ledger[i]) for i in range(40)),abs(raw['Rain_water'][j][1]-10+rain),abs(raw['Collector_water'][j][1]-10-collector));minimum_water=min(minimum_water,min(x),raw['Rain_water'][j][1],raw['Collector_water'][j][1]);rows.append(dict(time_day=t,native_pressure_m=h,reference_pressure_m=reference_state['pressure_m'],native_water_m3=x,reference_water_m3=reference_state['water_m3'],native_node0reaction_m3_day=raw['reaction_0'][j][1],reference_node0reaction_m3_day=reference_state['reaction_m3_day'][0],head_bands_m=bands));write_json((folder if audit_output is None else Path(audit_output))/'comparison_partial.json',rows)
    limits=dict(volumetric_water=1e-11,reaction_BE_m3_day=1e-8,global_mass_m3=1e-10,local_ledger_m3=1e-9,flow_law_m3_day=1e-8,rain_m3_day=1e-10,constraint_m3_day=1e-10,negative_reaction_m3_day=1e-10,cap_water_excess_m3=1e-10,controller_head_m=1e-8,forward_water_content=1e-11,forward_K_m_day=1e-10);criteria={k:errors[k]<=value for k,value in limits.items()};criteria.update(head_bands=bool(head_bands),K_bands=bool(K_bands),activation_step_matches=first_active==first_ref,positive_physical_water=minimum_water>0,positive_controller=minimum_u>=.9)
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,steps=steps,initial_placeholder_reconstructed=placeholder,first_active_step=first_active,reference_first_active_step=first_ref,minimum_physical_water_m3=minimum_water,minimum_controller_u=minimum_u,max_head_band_width_m=max_band,Full=full,refresh=refresh,FD=relative_step,reaction_origin=reaction_origin,scope='One synthetic wet-start discrete BE comparison, no time-order or physical-validation claim')


def study(source,build,registration,previous,reference_dir,output):
    source,build,registration,previous,reference_dir,output=[Path(p).resolve() for p in (source,build,registration,previous,reference_dir,output)];prior=json.loads((previous/'summary.json').read_text());pp=json.loads((previous/'provenance.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text());case=json.loads(registration.read_text())
    if not prior['passed'] or not prior['native_active_zero_finite_radius_qualified'] or sha256(registration)!=pp['registration_sha256'] or any(sha256(f)!=h for f,h in {**pp['profile_sha256'],**pp['retained_sha256'],**pp['object_sha256'],**rp['profile_sha256'],**rp['original_source_sha256']}.items()) or any(sha256(source/f)!=h for f,h in pp['tracked_source_sha256'].items()):raise ValueError('Qualified static/reference identities required.')
    output.mkdir(exist_ok=False);binary,provenance=candidate(source,build,output);files=set(pp['profile_sha256'])|{str(ROOT/'scripts/a1_wet_history.py')};hashes={f:sha256(f) for f in files};retained={**pp['retained_sha256'],str(previous/'summary.json'):sha256(previous/'summary.json'),str(previous/'provenance.json'):sha256(previous/'provenance.json')};provenance.update(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration));write_json(output/'provenance.json',provenance);current='prepare'
    try:
        v=case['variants']['full'];nodal=register(case,8,4,'full');duration=json.loads((reference_dir/'wet_scope.json').read_text())['duration_day'];history=json.loads((reference_dir/'wet_partial.json').read_text());file,declared,model=prepare(output,source,nodal,v,duration);current='native_history'
        with (output/'native.log').open('w') as log:process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=output,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(output/'raw_observations.txt')},stdout=log,stderr=subprocess.STDOUT,timeout=125)
        if process.returncode:raise ValueError('Native wet-start solve failed; preserve logs.')
        current='audit';r=assess(output,nodal,v,model,declared,duration,history);write_json(output/'numerical_review.json',r);unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**provenance['object_sha256'],**rp['original_source_sha256']}.items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and sha256(binary)==provenance['binary_sha256'] and sha256(registration)==provenance['registration_sha256'];r['criteria']['inputs_unchanged']=unchanged;r['passed']=all(r['criteria'].values());result=dict(passed=r['passed'],history=r,native_runs=1,new_reference_integrations=0,synthetic_wet_start_discrete_history_qualified=r['passed'],time_refinement_qualified=False,physical_validation=False,scope=r['scope']);write_json(output/'summary.json',result)
        if not result['passed']:raise ValueError('Native wet-start numerical gate failed; stop before refinement.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','build','registration','previous','reference-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.previous,a.reference_dir,a.output);print('Bounded native wet-start history passed:',r['passed'])


if __name__=='__main__':main()
