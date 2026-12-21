"""Two static native controls for a JSON-only shifted-origin/smaller-FD profile."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_nodal_registration import register
from hydrology.a1_scaled_water import MU, REACTION_SCALE
from hydrology.a1_shifted_controller import ShiftedResidual, ORIGIN, RELATIVE_STEP, render
from hydrology.a1_wet_probe_audit import audit
from hydrology.a1_wet_residual import AugmentedResidual
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json


def study(source,registration,initial_dir,active_dir,reference_dir,diagnostic_dir,audit_baseline,output):
    import numpy as np
    source,registration,initial_dir,active_dir,reference_dir,diagnostic_dir,audit_baseline,output=[Path(p).resolve() for p in (source,registration,initial_dir,active_dir,reference_dir,diagnostic_dir,audit_baseline,output)];case=json.loads(registration.read_text());ip=json.loads((initial_dir/'provenance.json').read_text());ap=json.loads((active_dir/'provenance.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text());dp=json.loads((diagnostic_dir/'provenance.json').read_text());audit_file=str(ROOT/'hydrology/a1_wet_probe_audit.py')
    for folder in (initial_dir,active_dir,reference_dir,diagnostic_dir):
        if not json.loads((folder/'summary.json').read_text())['passed']:raise ValueError('Qualified prerequisite missing.')
    baseline_hash=sha256(audit_baseline)
    if baseline_hash!=ap['profile_sha256'][audit_file] or sha256(registration)!=ip['registration_sha256']:raise ValueError('Exact pre-parameterization audit baseline required.')
    for provenance in (ip,ap,rp,dp):
        for f,h in provenance.get('profile_sha256',{}).items():
            if sha256(audit_baseline if f==audit_file else f)!=h:raise ValueError('Prerequisite profile changed: '+f)
        for key in ('retained_sha256','object_sha256','original_source_sha256'):
            if any(sha256(f)!=h for f,h in provenance.get(key,{}).items()):raise ValueError('Prerequisite retained/object/source changed.')
    if subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip() or subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=ip['source_head'] or any(sha256(source/f)!=h for f,h in ip['tracked_source_sha256'].items()):raise ValueError('Clean original isolated candidate required.')
    binary=Path(ip['probe_binary'])
    if sha256(binary)!=ip['probe_binary_sha256']:raise ValueError('Qualified harness changed.')
    files=set(ap['profile_sha256'])|set(dp['profile_sha256'])|{str(ROOT/f) for f in ('hydrology/a1_shifted_controller.py','scripts/a1_shifted_controller_controls.py')};hashes={f:sha256(f) for f in files};retained={str(folder/name):sha256(folder/name) for folder in (initial_dir,active_dir,reference_dir,diagnostic_dir) for name in ('summary.json','provenance.json')};retained.update({str(initial_dir/name):sha256(initial_dir/name) for name in ('state.txt','matrix.txt','samples.txt','native.log')});retained.update({str(active_dir/'active_zero'/name):sha256(active_dir/'active_zero'/name) for name in ('state.txt','matrix.txt','samples.txt','native.log')});retained[str(reference_dir/'wet_partial.json')]=sha256(reference_dir/'wet_partial.json');retained[str(reference_dir/'wet_scope.json')]=sha256(reference_dir/'wet_scope.json');retained[str(audit_baseline)]=baseline_hash
    output.mkdir(exist_ok=False);provenance=dict(source=str(source),source_head=ip['source_head'],tracked_source_sha256=ip['tracked_source_sha256'],object_sha256=ip['object_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),probe_binary=str(binary),probe_binary_sha256=ip['probe_binary_sha256'],audit_evolution=dict(path=audit_file,exact_old_baseline=str(audit_baseline),baseline_sha256=baseline_hash,current_sha256=sha256(audit_file),change='Optional relative_step default1e-6; legacy criteria/errors re-audited before new probes'),native_budget=2);write_json(output/'provenance.json',provenance);records=[];current='compatibility'
    try:
        v=case['variants']['full'];nodal=register(case,8,4,'full');base=AugmentedResidual(nodal,v);model=ShiftedResidual(nodal,v);history=json.loads((reference_dir/'wet_partial.json').read_text());active=next(row for row in history if 0 in row['active']);water,_=base.law.evaluate([-.02]*40);dt=json.loads((reference_dir/'wet_scope.json').read_text())['duration_day']/50;states=[dict(label='wet_initial',pressure_m=[-.02]*40,water_m3=water.tolist(),reaction_m3_day=[0.]*40),dict(label='active_zero',**active)]
        for s,previous in zip(states,(initial_dir,active_dir/'active_zero')):
            old=audit(previous,output/('legacy_'+s['label']),base,v,base.encode(s['water_m3'],s['reaction_m3_day']),s['pressure_m'],dt,point_head_limit=1e-8 if s['label']=='wet_initial' else None);expected=json.loads((initial_dir/'summary.json' if s['label']=='wet_initial' else active_dir/'active_zero/review/summary.json').read_text());expected_errors=expected['errors']
            if not old['passed'] or old['errors']!=expected_errors or any(old['criteria'].get(k)!=value for k,value in expected['criteria'].items() if k not in ('inputs_unchanged','active_zero_baseline')):raise ValueError('Default audit compatibility failed; no new native job.')
        equivalence=[]
        for s in states:
            original=base.encode(s['water_m3'],s['reaction_m3_day']);shifted=model.encode(s['water_m3'],s['reaction_m3_day'])
            for change in (0.,1e-6,-1e-6):
                a=original.copy();b=shifted.copy();a[0]+=change*original[0];b[0]+=change*original[0];a[42]+=change;b[42]+=change;ra,_=base.parts(a);rb,_=model.parts(b);err=float(max(abs(ra-rb)))*MU;equivalence.append(dict(state=s['label'],perturbation=change,physical_residual_difference_m3_day=err,passed=err<=1e-11))
        max_u=max(ORIGIN+max(row['reaction_m3_day'])/REACTION_SCALE for row in history);stop_bound=REACTION_SCALE*max_u*1e-10;law=dict(passed=all(r['passed'] for r in equivalence) and stop_bound<1e-8,paired_physical_residuals=equivalence,retained_domain_max_u=max_u,rigid_small_update_reaction_bound_m3_day=stop_bound,reaction_gate_m3_day=1e-8,physical_empty_eta=0,noncontroller_template_identity_checked_during_render=True);write_json(output/'law_reuse.json',law)
        if not law['passed']:raise ValueError('Shifted physical conjugacy/stopping bound failed.')
        for s in states:
            current=s['label'];folder=output/current;folder.mkdir();file=render(folder,source,nodal,v,s['pressure_m'],s['reaction_m3_day'],dt)
            if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()) or sha256(binary)!=ip['probe_binary_sha256']:raise ValueError('Inputs changed before static probe.')
            with (folder/'native.log').open('w') as log:process=subprocess.run([str(binary),str(source/'resources')+'/',str(folder)+'/',str(file),str(folder),str(RELATIVE_STEP)],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},timeout=125)
            if process.returncode:raise ValueError('Shifted static native probe failed.')
            r=audit(folder,folder/'review',model,v,model.encode(s['water_m3'],s['reaction_m3_day']),s['pressure_m'],dt,point_head_limit=1e-8 if s['label']=='wet_initial' else None,relative_step=RELATIVE_STEP);r['label']=s['label'];r['criteria']['physical_template_reuse']=json.loads((folder/'physical_template_reuse_proof.json').read_text())['passed']
            if s['label']=='active_zero':r['criteria']['active_zero']=r['baseline_node0_reaction_m3_day']>1e-6 and abs(r['native_node0_constraint_m3_day'])<=1e-10
            r['passed']=all(r['criteria'].values());records.append(r);write_json(folder/'review/summary.json',r);write_json(output/'partial.json',records);print(s['label'],r['passed'],flush=True)
            if not r['passed']:raise ValueError('Shifted native static gate failed; no second/dependent job.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**ip['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in ip['tracked_source_sha256'].items()) and sha256(binary)==ip['probe_binary_sha256'] and sha256(registration)==provenance['registration_sha256'];result=dict(passed=unchanged and len(records)==2 and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,legacy_audit_compatibility=True,law_reuse=law,native_runs=2,new_compilations=0,new_history_integrations=0,origin=ORIGIN,relative_step=RELATIVE_STEP,shifted_static_profile_qualified=unchanged and len(records)==2 and all(r['passed'] for r in records),wet_history_qualified=False,scope='Two shifted-origin/smaller-FD static JSON controls only, no history/refinement/physical validation');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','registration','initial-dir','active-dir','reference-dir','diagnostic-dir','audit-baseline','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.registration,a.initial_dir,a.active_dir,a.reference_dir,a.diagnostic_dir,a.audit_baseline,a.output);print('Shifted JSON static profile passed:',r['passed'])
    if not r['passed']:raise SystemExit('Shifted static profile gate failed; preserve artifacts.')


if __name__=='__main__':main()
