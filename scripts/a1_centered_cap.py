"""Gated centered-water JSON scalar, full-matrix and finest-history controls."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess

from hydrology.a1_centered_cap import MU,transform,render,trial
from hydrology.a1_coupled_cap import control,BASE
from hydrology.a1_node_cap import render as scalar_render,SCALE
from hydrology.a1_material import DEFAULT
from hydrology.a1_nodal_registration import register
from hydrology.column import ROOT,parse_raw
from scripts.a1_water_jacobian import build_harness,read_matrix
from validation.a1_cap_cache import load_cache
from validation.reference_history import sha256,write_json


def scalar(folder,source,binary,mode):
    folder.mkdir();model,s=scalar_render(folder,source,mode,50);volume=1.;capacity=DEFAULT['specific_storage'];caps={'Controller':1+capacity*(.2-s['h0'])/MU};declared=dict(water=s['initial'],pressure=s['h0'],coordinate=1.,reaction=0.,constraint=0.,gap=capacity*(.2-s['h0']),rain_water=10.,collector_water=10.,inflow=s['rain'],soil_outflow=0.,collected=0.)
    coordinates=transform(folder,model,declared,{'Soil':dict(water=s['initial'],pressure=s['h0'])},caps,s['duration'],s['rain']);(folder/'expected.txt').rename(folder/'uncentered_expected.txt');text=model.read_text().replace('write_solution_details,value=No','write_solution_details,value=Yes');model.write_text(text)
    with (folder/'native.log').open('w') as log:p=subprocess.run([str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},stdout=log,stderr=subprocess.STDOUT,timeout=125)
    if p.returncode:raise ValueError('Centered scalar native solve failed.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in raw['water']]
    if len(times)!=51 or abs(times[-1]-s['duration'])>1e-10 or any(not math.isfinite(v) for a in raw.values() for t,v in a):raise ValueError('Complete scalar history required.')
    if not all(a[0][1]==0 for a in raw.values()):raise ValueError('Expected declared initial placeholder convention.')
    for k,v in declared.items():raw[k][0]=(0.,v)
    errors=dict(head_m=0.,water_m3=0.,reaction_m3_day=0.,constraint_m3_day=0.,global_water_m3=0.,local_water_m3=0.,flow_m3_day=0.,constitutive_m3=0.);previous=s['initial'];cap=s['initial']+capacity*(.2-s['h0']);ledger=0.;minimum=math.inf;minimum_water=math.inf;peak_reaction=0.
    for j,t in enumerate(times):
        if j:dt=t-times[j-1];expected=min(previous+dt*s['rain'],cap);expected_e=(previous+dt*s['rain']-expected)/dt;previous=expected;ledger+=dt*(raw['inflow'][j][1]-raw['soil_outflow'][j][1])
        else:expected=s['initial'];expected_e=0.
        w=raw['water'][j][1];e=raw['reaction'][j][1];head=s['h0']+(expected-s['initial'])/capacity;errors['head_m']=max(errors['head_m'],abs(raw['pressure'][j][1]-head));errors['water_m3']=max(errors['water_m3'],abs(w-expected));errors['reaction_m3_day']=max(errors['reaction_m3_day'],abs(e-expected_e));errors['constraint_m3_day']=max(errors['constraint_m3_day'],abs(raw['constraint'][j][1]));errors['global_water_m3']=max(errors['global_water_m3'],abs(w+raw['rain_water'][j][1]+raw['collector_water'][j][1]-s['initial']-20));errors['local_water_m3']=max(errors['local_water_m3'],abs(w-s['initial']-ledger));errors['flow_m3_day']=max(errors['flow_m3_day'],abs(raw['inflow'][j][1]-s['rain']),abs(raw['soil_outflow'][j][1]-e),abs(raw['collected'][j][1]-e-raw['constraint'][j][1]));peak_reaction=max(peak_reaction,e);minimum_water=min(minimum_water,w,raw['rain_water'][j][1],raw['collector_water'][j][1]);minimum=min(minimum,min(raw['state_'+name][j][1] for name in coordinates));errors['constitutive_m3']=max(errors['constitutive_m3'],abs(raw['constitutive_Soil'][j][1]))
    limits=dict(head_m=1e-8,water_m3=1e-10,reaction_m3_day=1e-8,constraint_m3_day=1e-10,global_water_m3=1e-10,local_water_m3=1e-10,flow_m3_day=1e-8,constitutive_m3=1e-13);criteria={k:errors[k]<=v for k,v in limits.items()};criteria.update(coordinate_positive=minimum>=.1,physical_water_positive=minimum_water>0,active_or_release=peak_reaction>=.005 if mode=='activation' else raw['water'][-1][1]<s['initial']);r=dict(passed=all(criteria.values()),mode=mode,errors=errors,limits=limits,criteria=criteria,minimum_coordinate=minimum,maximum_reaction_m3_day=peak_reaction,actual_steps=50,scope='Centered scalar positive-branch coordinate/physical-flow control');write_json(folder/'summary.json',r);return r


def study(source,build,registration,prior,output):
    import numpy as np
    source,build,registration,prior,output=[Path(p).resolve() for p in (source,build,registration,prior,output)];case=json.loads(registration.read_text());output.mkdir(exist_ok=False);harness,provenance=build_harness(source,build,output);binary=build/'OpenHydroQual-Console'
    files=[ROOT/f for f in ('hydrology/a1_centered_cap.py','hydrology/a1_coupled_cap.py','hydrology/a1_node_cap.py','hydrology/a1_cap_reference.py','hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','hydrology/a1_nodal_registration.py','components/a1_reference_soil.json','components/a1_node_cap.json','components/a1_exchange_diagnostic.json','components/a1_element_probe.json','validation/a1_cap_cache.py')]+[Path(__file__)]
    provenance.update(profile_sha256={str(f):sha256(f) for f in files},registration_sha256=sha256(registration),trajectory_binary_sha256=sha256(binary));write_json(output/'provenance.json',provenance);records=[];current='scalar controls'
    try:
        for mode in ('activation','release'):
            r=scalar(output/mode,source,binary,mode);records.append(r);write_json(output/'partial.json',records)
            if not r['passed']:raise ValueError('Centered scalar gate failed; no full probe/history.')
        variant=case['variants']['full'];nodal=register(case,8,4,'full');assembled,duration,caps=control(nodal,variant);current='matrix';folder=output/'matrix';folder.mkdir();model,declared,*_=render(folder,source,nodal,variant,200,balanced_constraint=True,scaled_ledgers=True,constraint_steps=100,jacobian_relative_step=1e-8);active=max(caps,key=lambda i:nodal['rain_total_m3_day'][i]/assembled['capacity_m2'][i]);lines=model.read_text().splitlines()
        for j,line in enumerate(lines):
            if line.startswith('create block;type=A1 Centered Reaction Controller') and f'name=Cap{active},' in line:
                parts=line.split(',');lines[j]=','.join('cap_coordinate=1' if v.startswith('cap_coordinate=') else 'initial_coordinate=2' if v.startswith('initial_coordinate=') else v for v in parts)
        model.write_text('\n'.join(lines)+'\n');n=len(assembled['capacity_m2']);size=n+2+len(caps);a=np.zeros((size,size));a[:n,:n]=np.array(assembled['stiffness_m2_day'])/np.array(assembled['capacity_m2'])[None,:];stock=[declared[f'state_Node{i}'] for i in range(n)]+[declared['state_Rain'],declared['state_Collector']];heads=[BASE]*n+[0.,0.];tau=100*duration/200
        for local,i in enumerate(caps):
            j=n+2+local;a[i,j]=SCALE/MU;stock.append(2. if i==active else 1.);heads.append(BASE)
            if i==active:a[j,i]=-1/tau;a[n+1,i]=1/tau;a[n+1,j]=-SCALE/MU
            else:a[j,j]=SCALE/MU;a[n+1,j]=-2*SCALE/MU
        expected=folder/'expected_DAE.txt';expected.write_text(str(size)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in a)+'\n'+' '.join(format(v,'.17g') for v in stock)+'\n'+' '.join(format(v,'.17g') for v in heads)+'\n')
        with (folder/'native.log').open('w') as log:p=subprocess.run([str(harness),str(source/'resources')+'/',str(folder)+'/',str(model),str(expected),str(folder/'matrix.txt'),'1e-8'],cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
        native=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')));matrix,dt=read_matrix(folder/'matrix.txt');condition=float(np.linalg.cond(matrix,np.inf));matrix_review=dict(passed=p.returncode==0 and native['passed'] and native['rigid_unknowns']==12 and condition<=1e14,native=native,condition_inf=condition);write_json(folder/'summary.json',matrix_review)
        if not matrix_review['passed']:raise ValueError('Centered matrix gate failed; no full history.')
        current='full200';cache=prior/'native/reference_full.npz';cache_sha=json.loads((prior/'balanced_reaudit/provenance.json').read_text())['cache_sha256'];refs=[];cache_reviews=[]
        for panels in (2048,4096):
            ref,review=load_cache(cache,cache_sha,assembled,nodal['rain_total_m3_day'],caps,[0.]*n,duration,panels);refs.append(ref);cache_reviews.append(review)
        write_json(output/'cache_reviews.json',cache_reviews);r=trial(output/'full_200',source,binary,nodal,variant,200,*refs);write_json(output/'full_200/summary.json',r)
        unchanged=all(sha256(f)==h for f,h in provenance['profile_sha256'].items()) and all(sha256(source/f)==h for f,h in provenance['source_sha256'].items()) and sha256(binary)==provenance['trajectory_binary_sha256'];result=dict(passed=unchanged and all(x['passed'] for x in records) and matrix_review['passed'] and r['passed'],scalar_controls=records,matrix=matrix_review,pilot=r,source_unchanged=unchanged,ready_for_native_forward=False,scope='Centered positive scalar/matrix/full200 control only; not source saturation or physical qualification');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_controls=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','prior','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.prior,a.output);print('Centered controls passed:',r['passed'])
    if not r['passed']:raise SystemExit('Centered control gate failed; artifacts retained.')


if __name__=='__main__':main()
