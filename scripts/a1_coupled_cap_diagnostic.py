"""Initial DAE matrix/conditioning diagnosis after preserved cap activation failure."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_coupled_cap import render,control,BASE
from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_material import reference
from hydrology.a1_nodal_registration import register
from hydrology.a1_node_cap import SCALE,TAU
from hydrology.column import ROOT
from scripts.a1_water_jacobian import build_harness,read_matrix
from validation.reference_history import sha256,write_json


def study(source,build,registration,output,balanced_finest=False,constraint_steps=1000,relative_step=1e-7):
    import numpy as np
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());variant=case['variants']['full'];nodal=register(case,8,4,'full');assembled,duration,caps=control(nodal,variant);c=assembled['capacity_m2'];q=nodal['rain_total_m3_day'];active=max(caps,key=lambda i:q[i]/c[i]);dt=duration/50;output.mkdir(parents=True,exist_ok=False)
    files=[ROOT/f for f in ('hydrology/a1_coupled_cap.py','hydrology/a1_cap_reference.py','hydrology/a1_node_cap.py','components/a1_node_cap.json','scripts/native/a1_water_jacobian.cpp')]+[Path(__file__)]
    fingerprints={str(f):sha256(f) for f in files};harness,provenance=build_harness(source,build,output);provenance.update(profile_sha256=fingerprints,registration_sha256=sha256(registration));write_json(output/'provenance.json',provenance);records=[]
    controls=[('balanced_finest',constraint_steps*duration/200,200)] if balanced_finest else [('fixed',TAU,50),('dt_scaled',dt,50)]
    for label,tau,steps in controls:
        folder=output/label;folder.mkdir();model,declared,_,_,_=render(folder,source,nodal,variant,steps);lines=model.read_text().splitlines();material=nodal_material(variant);watercap=nodal['geometry']['lumped_volume_m3'][active]*reference(BASE-nodal['geometry']['nodes_m'][active][1],material)['water_content']
        for j,line in enumerate(lines):
            if line.startswith('create block;type=A1 Nodal Reaction Controller'):
                line=line.replace(f'constraint_time={TAU:.17g}',f'constraint_time={tau:.17g}')
                if f'name=Cap{active},' in line:
                    parts=line.split(',');parts=[f'water_cap={watercap:.17g}' if v.startswith('water_cap=') else 'initial_coordinate=2' if v.startswith('initial_coordinate=') else v for v in parts];line=','.join(parts)
                lines[j]=line
        model.write_text('\n'.join(lines)+'\n');n=len(c);size=n+2+len(caps);a=np.zeros((size,size));a[:n,:n]=np.array(assembled['stiffness_m2_day'])/np.array(c)[None,:];storage=[declared[f'water_{i}'] for i in range(n)]+[10.,10.];heads=[BASE]*n+[0.,0.]
        for local,i in enumerate(caps):
            j=n+2+local;a[i,j]=SCALE;storage.append(2. if i==active else 1.);heads.append(BASE)
            if i==active:a[j,i]=-1/tau;a[n+1,i]=1/tau;a[n+1,j]=-SCALE
            else:a[j,j]=SCALE;a[n+1,j]=-2*SCALE
        expected=folder/'expected_DAE.txt';expected.write_text(str(size)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in a)+'\n'+' '.join(format(v,'.17g') for v in storage)+'\n'+' '.join(format(v,'.17g') for v in heads)+'\n')
        cmd=[str(harness),str(source/'resources')+'/',str(folder)+'/',str(model),str(expected),str(folder/'matrix.txt'),str(relative_step)]
        with (folder/'native.log').open('w') as log:p=subprocess.run(cmd,cwd=folder,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
        native=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')));matrix,actualdt=read_matrix(folder/'matrix.txt');analytic=a.copy()
        for i in range(n+2):analytic[i,i]+=1/actualdt
        native_condition=float(np.linalg.cond(matrix,np.inf));analytic_condition=float(np.linalg.cond(analytic,np.inf));r=dict(label=label,passed=p.returncode==0 and native['passed'] and native['rigid_unknowns']==len(caps),native=native,active_node=active,constraint_time_day=tau,actual_dt_day=actualdt,native_condition_inf=native_condition,analytic_condition_inf=analytic_condition,candidate_inverse_condition_limit=1e14,native_rejected_by_condition_gate=native_condition>1e14,analytic_rejected_by_condition_gate=analytic_condition>1e14,scope='Initial one-active DAE matrix only; no transient qualification');records.append(r);write_json(folder/'result.json',r)
    unchanged=all(sha256(f)==h for f,h in fingerprints.items()) and all(sha256(source/f)==h for f,h in provenance['source_sha256'].items())
    result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,ready_for_native_forward=False,activation_history_qualified=False);write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--balanced-finest',action='store_true');p.add_argument('--constraint-steps',type=int,choices=(100,1000),default=1000);p.add_argument('--relative-step',type=float,choices=(1e-7,1e-8),default=1e-7);a=p.parse_args();r=study(a.source,a.build,a.registration,a.output,a.balanced_finest,a.constraint_steps,a.relative_step);print('Static cap diagnosis passed:',r['passed'])
    if not r['passed']:raise SystemExit('Static derivative gate failed; preserve artifacts.')


if __name__=='__main__':main()
