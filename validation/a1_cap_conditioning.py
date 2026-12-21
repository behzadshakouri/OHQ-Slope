"""Separate global reaction-history conditioning from one-step equation correctness."""
import argparse
import json
from pathlib import Path

from hydrology.a1_cap_reference import quadratic_step
from hydrology.a1_elements import operator
from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_nodal_registration import register
from hydrology.a1_coupled_cap import BASE
from hydrology.column import parse_raw
from validation.reference_history import sha256,write_json


def assess(folder,registration,fit,output):
    import numpy as np
    folder,registration,output=[Path(p).resolve() for p in (folder,registration,output)];case=json.loads(registration.read_text());saved=json.loads((folder.parent/'summary.json').read_text())
    for f,h in [('raw_observations.txt',saved['execution']['raw_sha256']),('element_soil.ohq',saved['model_sha256']),('element_soil_components.json',saved['component_sha256'])]:
        if sha256(folder/f)!=h:raise ValueError('Preserved native artifact changed.')
    files=[folder/f for f in ('raw_observations.txt','element_soil.ohq','element_soil_components.json','initial.json','comparison_histories.json')]+[registration,Path(__file__)]
    hashes={str(f):sha256(f) for f in files};nodal=register(case,8,4,fit);variant=case['variants'][fit];material=nodal_material(variant);g=nodal['geometry'];assembled=operator(g,variant);s=np.array(assembled['stiffness_m2_day']);c=np.array(assembled['capacity_m2']);q=np.array(nodal['rain_total_m3_day']);vol=np.array(g['lumped_volume_m3']);z=np.array([v[1] for v in g['nodes_m']]);x0=np.array(json.loads((folder/'initial.json').read_text())['storage_m3']);n=len(x0)
    cap_water={}
    for line in (folder/'element_soil.ohq').read_text().splitlines():
        if line.startswith('create block;type=A1 Nodal Reaction Controller'):
            fields=dict(v.split('=',1) for v in line.split(';',1)[1].split(','));cap_water[int(fields['name'][3:])]=float(fields['water_cap'])
    if set(cap_water)!=set(map(int,nodal['pressure_caps'])):raise ValueError('Exact cap input ownership required.')
    # Reference variable y=(X-X0)/C. Constants come from the actual encoded inputs,
    # not a fitted correction to the native reaction or an observed future state.
    h0=z+(x0/vol-material['porosity']*material['maximum_saturation'])/material['specific_storage'];caps={i:(x-x0[i])/c[i] for i,x in cap_water.items()};force=q-s@h0
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['water_0']];global_history=json.loads((folder/'comparison_histories.json').read_text())
    if len(times)!=saved['actual_steps']+1 or len(global_history)!=len(times):raise ValueError('Completed matching histories required.')
    raw_water=np.array([[raw[f'water_{i}'][j][1] for i in range(n)] for j in range(len(times))]);raw_water[0]=x0;native_h=np.array([[raw[f'head_{i}'][j][1] for i in range(n)] for j in range(len(times))]);native_h[0]=BASE
    errors=dict(one_step_head_m=0.,one_step_reaction_m3_day=0.,one_step_KKT_m3_day=0.,cumulative_global_reaction_mass_m3=0.,global_point_reaction_m3_day=0.,encoded_global_head_m=0.,encoded_global_reaction_m3_day=0.);encoded_y=np.zeros(n);encoded_working=set();cumulative=np.zeros(n);records=[];worst=None
    for j in range(1,len(times)):
        dt=times[j]-times[j-1];old=(raw_water[j-1]-x0)/c;y,e,active,review=quadratic_step(np.diag(c/dt)+s,c*old/dt+force,old,caps)
        native_e=np.zeros(n)
        for i in caps:native_e[i]=raw[f'reaction_{i}'][j][1]
        encoded_y,encoded_e,encoded_working,encoded_review=quadratic_step(np.diag(c/dt)+s,c*encoded_y/dt+force,encoded_y,caps,encoded_working)
        errors['encoded_global_head_m']=max(errors['encoded_global_head_m'],float(np.max(np.abs(native_h[j]-(h0+encoded_y)))));errors['encoded_global_reaction_m3_day']=max(errors['encoded_global_reaction_m3_day'],float(np.max(np.abs(native_e-encoded_e))))
        global_e=np.array(global_history[j]['discrete_reference_reaction_m3_day']);global_h=np.array(global_history[j]['discrete_reference_head_m']);point=np.abs(native_e-global_e);index=int(np.argmax(point));cumulative+=dt*(native_e-global_e)
        errors['one_step_head_m']=max(errors['one_step_head_m'],float(np.max(np.abs(native_h[j]-(h0+y)))));errors['one_step_reaction_m3_day']=max(errors['one_step_reaction_m3_day'],float(np.max(np.abs(native_e-e))));errors['one_step_KKT_m3_day']=max(errors['one_step_KKT_m3_day'],review['KKT']);errors['cumulative_global_reaction_mass_m3']=max(errors['cumulative_global_reaction_mass_m3'],float(np.max(np.abs(cumulative))))
        if float(point[index])>errors['global_point_reaction_m3_day']:
            errors['global_point_reaction_m3_day']=float(point[index]);previous_h=np.array(global_history[j-1]['discrete_reference_head_m']);ld=np.longdouble;dx=(raw_water[j].astype(ld)-x0.astype(ld))-c.astype(ld)*(global_h.astype(ld)-ld(BASE));dx_old=(raw_water[j-1].astype(ld)-x0.astype(ld))-c.astype(ld)*(previous_h.astype(ld)-ld(BASE));predicted=-(s@(native_h[j]-global_h))-(dx-dx_old)/ld(dt)
            worst=dict(index=j,node=index,time_day=times[j],native_reaction_m3_day=float(native_e[index]),global_reaction_m3_day=float(global_e[index]),state_conditioned_reaction_m3_day=float(e[index]),previous_head_difference_m=float(native_h[j-1,index]-previous_h[index]),water_error_change_m3=float(dx[index]-dx_old[index]),predicted_rate_difference_m3_day=float(predicted[index]),actual_rate_difference_m3_day=float(native_e[index]-global_e[index]))
        records.append(dict(index=j,time_day=times[j],native_reaction_m3_day=native_e.tolist(),state_conditioned_reference_reaction_m3_day=e.tolist(),state_conditioned_head_m=(h0+y).tolist(),encoded_global_head_m=(h0+encoded_y).tolist(),encoded_global_reaction_m3_day=encoded_e.tolist()))
    limits=dict(one_step_head_m=1e-8,one_step_reaction_m3_day=1e-8,one_step_KKT_m3_day=1e-9,cumulative_global_reaction_mass_m3=1e-13,encoded_global_head_m=1e-8,encoded_global_reaction_m3_day=1e-8);criteria={k:bool(errors[k]<=v) for k,v in limits.items()};unchanged=all(sha256(f)==h for f,h in hashes.items());result=dict(passed=unchanged and all(criteria.values()),criteria=criteria,errors=errors,limits=limits,worst_global_reaction=worst,original_global_reaction_gate_passed=errors['global_point_reaction_m3_day']<=1e-8,source_unchanged=unchanged,scope='Offline local equation/encoded-water conditioning assessment; original global point gate retained separately, no physical/source-history qualification')
    output.mkdir(exist_ok=False);write_json(output/'provenance.json',dict(input_sha256=hashes,source=str(folder),native_solves=0));write_json(output/'histories.json',records);write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('folder','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--fit',choices=('full','split'),required=True);a=p.parse_args();r=assess(a.folder,a.registration,a.fit,a.output);print('Conditioning assessment passed:',r['passed'])


if __name__=='__main__':main()
