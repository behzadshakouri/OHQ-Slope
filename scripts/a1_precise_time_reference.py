"""Bounded precise200/400/800 references with cached-native compatibility first."""
import argparse
from datetime import datetime,timezone
import json
import math
import os
from pathlib import Path

from hydrology.a1_material import reference
from hydrology.a1_nodal_registration import register
from hydrology.a1_precise_cap_reference import PreciseLaw,step,INTERNAL_STOP
from hydrology.a1_shifted_controller import ShiftedResidual,ORIGIN,RELATIVE_STEP
from hydrology.a1_zero_cap import head_from_water,W_TOL
from hydrology.column import ROOT
from scripts.a1_wet_history import assess
from scripts.a1_wet_time_reference import compare
from validation.reference_history import sha256,write_json


def legacy_compatibility(new,old,law):
    import numpy as np
    if len(new)!=len(old):raise ValueError('New/old200 state counts differ.')
    volume=np.array(law.geometry['lumped_volume_m3']);water=E=head=0.;bands=Kbands=True
    for left,right in zip(new,old):
        if abs(left['time_day']-right['time_day'])>1e-12:raise ValueError('New/old200time grids differ.')
        water=max(water,float(max(abs(np.array(left['water_m3'])-right['water_m3'])/volume)));E=max(E,float(max(abs(np.array(left['reaction_m3_day'])-right['reaction_m3_day']))));head=max(head,float(max(abs(np.array(left['pressure_m'])-right['pressure_m']))))
        for i,h in enumerate(right['pressure_m']):
            w=left['water_m3'][i]/volume[i];lo=head_from_water(w-W_TOL,law.material);hi=head_from_water(w+W_TOL,law.material);k=reference(h,law.material)['conductivity_y'];bands=bands and lo<=h<=hi;Kbands=Kbands and reference(float(lo),law.material)['conductivity_y']-1e-10<=k<=reference(float(hi),law.material)['conductivity_y']+1e-10
    criteria=dict(water=water<=1e-11,reaction=E<=1e-8,head_bands=bool(bands),K_bands=bool(Kbands));return dict(passed=all(criteria.values()),criteria=criteria,volumetric_water_error=water,reaction_error_m3_day=E,raw_head_difference_m=head,old_reference_not_relabelled=True)


def study(registration,controls_dir,native_dir,legacy_dir,temporal_dir,output):
    import numpy as np
    registration,controls_dir,native_dir,legacy_dir,temporal_dir,output=[Path(p).resolve() for p in (registration,controls_dir,native_dir,legacy_dir,temporal_dir,output)];case=json.loads(registration.read_text());cp=json.loads((controls_dir/'provenance.json').read_text());np0=json.loads((native_dir/'provenance.json').read_text());rp=json.loads((legacy_dir/'provenance.json').read_text())
    if not json.loads((controls_dir/'summary.json').read_text())['precise_reference_functional_controls_qualified'] or not json.loads((native_dir/'summary.json').read_text())['passed'] or sha256(registration)!=cp['registration_sha256']:raise ValueError('Qualified precise controls and native55 required.')
    for p in (cp,np0,rp):
        if any(sha256(f)!=h for f,h in {**p['profile_sha256'],**p.get('retained_sha256',{}),**p.get('original_source_sha256',{})}.items()):raise ValueError('Qualified/reference profile/input bytes changed.')
    files=set(cp['profile_sha256'])|set(np0['profile_sha256'])|{str(ROOT/'scripts/a1_precise_time_reference.py')};hashes={f:sha256(f) for f in files};retained={str(folder/name):sha256(folder/name) for folder,names in ((controls_dir,('summary.json','provenance.json')),(native_dir,('summary.json','provenance.json','raw_observations.txt','declared_initial.json','solution_details.txt')),(legacy_dir,('summary.json','provenance.json','wet_scope.json')),(temporal_dir,('summary.json','provenance.json','reference_200/history_partial.json'))) for name in names};output.mkdir(exist_ok=False);provenance=dict(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),internal_stop_m3_day=INTERNAL_STOP,native_runs=0,planned_reference_steps=1400);write_json(output/'provenance.json',provenance);records=[];groups={};compatibility=None;native_review=None;current='initial';folder=None;history=[]
    try:
        v=case['variants']['full'];nodal=register(case,8,4,'full');law=PreciseLaw(nodal['geometry'],v);caps={int(i):a['head_cap_m'] for i,a in nodal['pressure_caps'].items()};q=np.array(nodal['rain_total_m3_day']);duration=json.loads((legacy_dir/'wet_scope.json').read_text())['duration_day']
        write_json(output/'Run_state.json',dict(status='running',pid=os.getpid(),started_utc=datetime.now(timezone.utc).isoformat(),planned_reference_steps=1400,native_runs=0))
        for panels in (200,400,800):
            current=str(panels);folder=output/f'reference_{panels}';folder.mkdir();h=np.full(40,-.02);x0,_=law.evaluate(h);active=set();dt=duration/panels;extracted=0.;max_global=0.;maxima={};history=[];first=None;max_NR=0
            with (folder/'accepted_states.jsonl').open('w') as stream:
                for j in range(panels):
                    old_h=h.copy();h,x,e,active,review=step(law,h,q,caps,dt,active);extracted+=dt*math.fsum(e);mass=abs(math.fsum(x)-math.fsum(x0)-dt*(j+1)*math.fsum(q)+extracted);max_global=max(max_global,mass);max_NR=max(max_NR,review['newton_iterations'])
                    for key in review['limits']:maxima[key]=max(maxima.get(key,0.),review[key])
                    if any(e[i]>1e-6 and caps[i]==0 for i in caps) and first is None:first=(j+1)*dt
                    row=dict(time_day=(j+1)*dt,pressure_m=h.tolist(),water_m3=x.tolist(),reaction_m3_day=e.tolist(),active=sorted(active),review=review,global_mass_m3=mass);history.append(row);stream.write(json.dumps(row,allow_nan=False)+'\n')
                    if (j+1)%25==0 or j+1==panels:
                        stream.flush();write_json(output/'Run_state.json',dict(status='running',panels=panels,accepted=j+1,native_runs=0,max_global_mass_m3=max_global))
                    if not review['passed'] or mass>1e-10:raise ValueError('Precise reference per-step/global physical gate failed.')
            write_json(folder/'history.json',history);criteria=dict(complete=len(history)==panels,global_mass=max_global<=1e-10,zero_cap_active=first is not None,mixed_domain=bool(min(h)<-.001 and max(h)>0),internal_accuracy=maxima['balance_m3_day']<=INTERNAL_STOP);record=dict(panels=panels,passed=all(criteria.values()),criteria=criteria,maxima=maxima,max_global_mass_m3=max_global,first_active_zero_day=first,maximum_NR=max_NR,internal_stop_m3_day=INTERNAL_STOP);records.append(record);write_json(folder/'summary.json',record);write_json(output/'partial.json',records);print(panels,record['passed'],flush=True)
            if not record['passed']:raise ValueError('Precise reference history gate failed; stop before finer grid.')
            groups[panels]=history
            if panels==200:
                compatibility=legacy_compatibility(history,json.loads((temporal_dir/'reference_200/history_partial.json').read_text()),law);write_json(output/'legacy200_compatibility.json',compatibility)
                if not compatibility['passed']:raise ValueError('Precise200/legacy200 comparison failed; stop before400/800.')
                audit_folder=output/'retained_native55_review';audit_folder.mkdir();native_review=assess(native_dir,nodal,v,ShiftedResidual(nodal,v),json.loads((native_dir/'declared_initial.json').read_text()),duration,history,reaction_origin=ORIGIN,relative_step=RELATIVE_STEP,audit_output=audit_folder,steps=200);write_json(audit_folder/'summary.json',native_review)
                if not native_review['passed']:raise ValueError('Retained native55 comparison to precise200 failed; stop before400/800.')
        coarse=compare(groups[200],groups[400],nodal['geometry']);fine=compare(groups[400],groups[800],nodal['geometry']);ratio=coarse['volumetric_water']/fine['volumetric_water'];temporal=dict(coarse_200_400=coarse,fine_400_800=fine,water_ratio=ratio,water_self_convergence_gate=ratio>=1.6,head_ratio=coarse['head_m']/fine['head_m'],provisional_head_resolution_target_m=1e-3,provisional_head_resolution_gate=fine['head_m']<=1e-3,scope='Precise-reference intergrid differences, not an exact continuous-error bound')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained}.items()) and sha256(registration)==provenance['registration_sha256'];passed=unchanged and all(r['passed'] for r in records) and compatibility['passed'] and native_review['passed'] and temporal['water_self_convergence_gate'];result=dict(passed=passed,records=records,legacy200_compatibility=compatibility,retained_native55_vs_precise200=native_review,temporal=temporal,inputs_unchanged=unchanged,native_runs=0,new_reference_steps=1400,precise_references_qualified=passed,reference_pressure1mm_intergrid_qualified=passed and temporal['provisional_head_resolution_gate'],native_finer_grid_qualified=False,physical_validation=False,scope='Bounded precise200/400/800 reference refinement with retained native55/legacy200 audits');write_json(output/'summary.json',result);write_json(output/'Run_state.json',dict(status='completed',passed=passed,finished_utc=datetime.now(timezone.utc).isoformat(),new_reference_steps=1400,native_runs=0))
        if not passed:raise ValueError('Precise reference temporal water/identity gate failed; no further grids.')
        return result
    except Exception as error:
        if folder is not None and history:write_json(folder/'history_partial.json',history)
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));write_json(output/'Run_state.json',dict(status='failed',case=current,error=str(error),finished_utc=datetime.now(timezone.utc).isoformat()));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','controls-dir','native-dir','legacy-dir','temporal-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.controls_dir,a.native_dir,a.legacy_dir,a.temporal_dir,a.output);print('Precise reference refinement passed:',r['passed'])


if __name__=='__main__':main()
