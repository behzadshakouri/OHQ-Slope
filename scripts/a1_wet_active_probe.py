"""Reuse the qualified static harness for one retained active-zero state only."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_nodal_registration import register
from hydrology.a1_wet_native import render
from hydrology.a1_wet_probe_audit import audit
from hydrology.a1_wet_residual import AugmentedResidual
from hydrology.column import ROOT
from validation.reference_history import sha256, write_json


def study(source,registration,previous,reference_dir,output):
    source,registration,previous,reference_dir,output=[Path(p).resolve() for p in (source,registration,previous,reference_dir,output)];case=json.loads(registration.read_text());prior=json.loads((previous/'summary.json').read_text());pp=json.loads((previous/'provenance.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text())
    retained={str(previous/name):sha256(previous/name) for name in ('state.txt','matrix.txt','samples.txt','native.log','summary.json','provenance.json','wet.ohq','wet_components.json')};retained.update({str(reference_dir/name):sha256(reference_dir/name) for name in ('summary.json','provenance.json','wet_scope.json','wet_partial.json')})
    if not prior['passed'] or sha256(registration)!=pp['registration_sha256'] or not json.loads((reference_dir/'summary.json').read_text())['passed']:raise ValueError('Qualified matching retained static/reference prerequisites required.')
    if str(source)!=pp['source'] or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip() or subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=pp['source_head']:raise ValueError('Clean qualified candidate required.')
    if any(sha256(f)!=h for f,h in {**pp['profile_sha256'],**pp['retained_sha256'],**pp['object_sha256'],**rp['profile_sha256'],**rp['original_source_sha256']}.items()) or any(sha256(source/f)!=h for f,h in pp['tracked_source_sha256'].items()):raise ValueError('Prerequisite profile/source/object identities changed.')
    binary=Path(pp['probe_binary']);binary_hash=pp['probe_binary_sha256']
    if sha256(binary)!=binary_hash:raise ValueError('Qualified harness changed.')
    files=set(pp['profile_sha256'])|set(rp['profile_sha256'])|{str(ROOT/f) for f in ('hydrology/a1_wet_probe_audit.py','scripts/a1_wet_active_probe.py')};hashes={f:sha256(f) for f in files};output.mkdir(exist_ok=False);provenance=dict(source=str(source),source_head=pp['source_head'],tracked_source_sha256=pp['tracked_source_sha256'],object_sha256=pp['object_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),probe_binary=str(binary),probe_binary_sha256=binary_hash,qualified_probe_provenance_sha256=sha256(previous/'provenance.json'),new_compilations=0);write_json(output/'provenance.json',provenance);current='compatibility'
    try:
        v=case['variants']['full'];nodal=register(case,8,4,'full');model=AugmentedResidual(nodal,v);dt=json.loads((reference_dir/'wet_scope.json').read_text())['duration_day']/50;water,_=model.law.evaluate([-.02]*40);planned=model.encode(water,[0.]*40)
        compatibility=audit(previous,output/'retained_initial_review',model,v,planned,[-.02]*40,dt,point_head_limit=1e-8)
        if not compatibility['passed']:raise ValueError('New audit failed qualified retained initial-state compatibility; no new native job.')
        if any(compatibility['criteria'].get(k)!=value for k,value in prior['criteria'].items() if k!='inputs_unchanged'):raise ValueError('Retained original criteria differ.')
        state=next(row for row in json.loads((reference_dir/'wet_partial.json').read_text()) if 0 in row['active']);pressure=state['pressure_m'];reaction=state['reaction_m3_day'];planned=model.encode(state['water_m3'],reaction);folder=output/'active_zero';folder.mkdir();file=render(folder,source,nodal,v,pressure,reaction,dt);write_json(folder/'retained_state.json',state);current='native_active_zero'
        if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()) or sha256(binary)!=binary_hash:raise ValueError('Inputs changed before active probe.')
        with (folder/'native.log').open('w') as log:process=subprocess.run([str(binary),str(source/'resources')+'/',str(folder)+'/',str(file),str(folder),'1e-6'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},timeout=125)
        if process.returncode:raise ValueError('Native active static probe failed; preserve logs.')
        result=audit(folder,folder/'review',model,v,planned,pressure,dt);result['criteria']['active_zero_baseline']=result['baseline_node0_reaction_m3_day']>1e-6 and abs(result['baseline_node0_constraint_m3_day'])<=1e-10 and abs(result['native_node0_constraint_m3_day'])<=1e-10
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**pp['object_sha256'],**rp['original_source_sha256']}.items()) and all(sha256(source/f)==h for f,h in pp['tracked_source_sha256'].items()) and sha256(binary)==binary_hash and sha256(registration)==provenance['registration_sha256'];result['criteria']['inputs_unchanged']=unchanged;result['passed']=all(result['criteria'].values());write_json(folder/'review/summary.json',result)
        summary=dict(passed=result['passed'] and compatibility['passed'],active_zero_result=result,retained_initial_compatibility_passed=compatibility['passed'],native_runs=1,new_history_integrations=0,new_compilations=0,native_active_zero_finite_radius_qualified=result['passed'],native_switching_history_qualified=False,classical_zero_head_jacobian_qualified=False,scope='One retained active-zero native static finite-radius probe plus offline retained-initial compatibility; no history/physical validation');write_json(output/'summary.json',summary)
        if not summary['passed']:raise ValueError('Active-zero native static gate failed; stop before history.')
        return summary
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','registration','previous','reference-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.registration,a.previous,a.reference_dir,a.output);print('Native active-zero finite-radius probe passed:',r['passed'])


if __name__=='__main__':main()
