"""Offline saved-flow BE/error attribution for a completed failed wet history."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_nodal_registration import register
from hydrology.a1_source_forced import edges
from hydrology.column import parse_raw
from validation.reference_history import sha256,write_json


def scan(registration,native_dir,reference_history,output,fit='full'):
    registration,native_dir,reference_history,output=[Path(p).resolve() for p in (registration,native_dir,reference_history,output)];case=json.loads(registration.read_text());nodal=register(case,8,4,fit);variant=case['variants'][fit];raw=parse_raw(native_dir/'raw_observations.txt');decl=json.loads((native_dir/'declared_initial.json').read_text());history=json.loads(reference_history.read_text());times=[t/24 for t,value in raw['water_0']];g=nodal['geometry'];n=len(g['nodes_m']);panels=len(history)
    if len(times)!=panels+1 or any(abs(times[j+1]-history[j]['time_day'])>1e-12 for j in range(panels)):raise ValueError('Matched saved time grids required.')
    for name,value in decl.items():raw[name][0]=(0.,value)
    retained={str(native_dir/name):sha256(native_dir/name) for name in ('raw_observations.txt','declared_initial.json','summary.json','solution_details.txt')};retained.update({str(registration):sha256(registration),str(reference_history):sha256(reference_history)});rows=[];first=None;worst_water=worst_E=worst_R=None
    for j in range(1,panels+1):
        dt=times[j]-times[j-1];x=[raw[f'water_{i}'][j][1] for i in range(n)];old=[raw[f'water_{i}'][j-1][1] for i in range(n)];net=[0.]*n;Q=[0.]*(n+2)
        for e,l,a,b,shape,ids in edges(nodal,variant):
            f=raw[f'flow_{e}_{l}'][j][1];net[a]-=f;net[b]+=f;Q[a]+=abs(f);Q[b]+=abs(f)
        for i,q in enumerate(nodal['rain_total_m3_day']):
            if q:f=raw[f'rain_{i}'][j][1];net[i]+=f;Q[i]+=abs(f);Q[n]+=abs(f)
        for key in nodal['pressure_caps']:
            i=int(key);f=raw[f'reaction_flow_{i}'][j][1];c=raw[f'closure_flow_{i}'][j][1];net[i]-=f;Q[i]+=abs(f);Q[n+1]+=abs(c)
        defect=[(a-b)/dt-load for a,b,load in zip(x,old,net)];rainrate=(raw['Rain_water'][j][1]-raw['Rain_water'][j-1][1])/dt;collrate=(raw['Collector_water'][j][1]-raw['Collector_water'][j-1][1])/dt
        for i in range(n):Q[i]+=abs((x[i]-old[i])/dt)
        Q[n]+=abs(rainrate);Q[n+1]+=abs(collrate);qmax=max(Q);r=max(range(n),key=lambda i:abs(defect[i]));we=[abs(x[i]-history[j-1]['water_m3'][i])/g['lumped_volume_m3'][i] for i in range(n)];wi=max(range(n),key=lambda i:we[i]);er,ei=max((abs(raw[f'reaction_{i}'][j][1]-history[j-1]['reaction_m3_day'][i]),i) for i in map(int,nodal['pressure_caps']))
        row=dict(step=j,time_day=times[j],water_error=we[wi],water_node=wi,reaction_error_m3_day=er,reaction_node=ei,max_local_BE_defect_m3_day=abs(defect[r]),defect_node=r,defect_sign_m3_day=defect[r],physical_subtraction_ulp_bound_m3_day=(math.ulp(x[r])+math.ulp(old[r]))/dt,perblock_residual_target_m3_day=1e-12*(Q[r]+.001*qmax)+1e-16,Rain_BE_defect_m3_day=abs(rainrate+sum(nodal['rain_total_m3_day'])),collector_BE_defect_m3_day=abs(collrate-sum(raw[f'closure_flow_{i}'][j][1] for i in map(int,nodal['pressure_caps']))),node0_pressure_m=raw['pressure_0'][j][1],reference_node0_pressure_m=history[j-1]['pressure_m'][0],node0_water_error_m3=x[0]-history[j-1]['water_m3'][0]);rows.append(row)
        if first is None and (row['water_error']>1e-11 or er>1e-8):first=row
        if worst_water is None or row['water_error']>worst_water['water_error']:worst_water=row
        if worst_E is None or er>worst_E['reaction_error_m3_day']:worst_E=row
        if worst_R is None or row['max_local_BE_defect_m3_day']>worst_R['max_local_BE_defect_m3_day']:worst_R=row
    summary=json.loads((native_dir/'summary.json').read_text());unchanged=all(sha256(f)==h for f,h in retained.items());result=dict(integrity_passed=unchanged,panels=panels,failed_gates=[k for k,v in summary['criteria'].items() if not v],first_failed_step=first,worst_water=worst_water,worst_reaction=worst_E,worst_local_defect=worst_R,rows=rows,retained_sha256=retained,script_sha256=sha256(Path(__file__)),scope='Saved-flow physical BE defect/error scan only; no new solves or causality proof');write_json(output,result)
    if not unchanged:raise ValueError('Preserved inputs changed during scan.')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','native-dir','reference-history','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--fit',default='full');a=p.parse_args();r=scan(a.registration,a.native_dir,a.reference_history,a.output,a.fit);print(json.dumps({k:v for k,v in r.items() if k not in ('rows','retained_sha256')},indent=2))


if __name__=='__main__':main()
