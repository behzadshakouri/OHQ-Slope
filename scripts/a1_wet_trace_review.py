"""Offline review of a completed one-step trace; never repeats native/root solves."""
import argparse
import json
import math
from pathlib import Path
import re

from hydrology.a1_nodal_registration import register
from hydrology.a1_shifted_controller import ShiftedResidual
from hydrology.a1_scaled_water import MU
from hydrology.column import ROOT,parse_raw
from validation.reference_history import sha256,write_json


def review(registration,trace_dir,executed_source,output):
    import numpy as np
    registration,trace_dir,executed_source,output=[Path(p).resolve() for p in (registration,trace_dir,executed_source,output)];p=json.loads((trace_dir/'provenance.json').read_text());runner=str(ROOT/'scripts/a1_wet_single_step_trace.py')
    if sha256(executed_source)!=p['profile_sha256'][runner]:raise ValueError('Exact executed-before-recording-fix source required.')
    for f,h in p['profile_sha256'].items():
        if sha256(executed_source if f==runner else f)!=h:raise ValueError('Executed physical profile changed.')
    if any(sha256(f)!=h for f,h in {**p['retained_sha256'],**p['object_sha256']}.items()) or any(sha256(Path(p['source'])/f)!=h for f,h in p['tracked_source_sha256'].items()) or sha256(p['binary'])!=p['binary_sha256'] or sha256(registration)!=p['registration_sha256']:raise ValueError('Trace/engine/reference identities changed.')
    retained={str(trace_dir/name):sha256(trace_dir/name) for name in ('provenance.json','failure.json','native.log','raw_observations.txt','replay_scope.json','independent_root.json','state_residual_review.json','accepted_eta_sv0.txt','solution_details.txt')};retained[str(executed_source)]=sha256(executed_source);scope=json.loads((trace_dir/'replay_scope.json').read_text());saved=json.loads((trace_dir/'state_residual_review.json').read_text());root=json.loads((trace_dir/'independent_root.json').read_text());out=parse_raw(trace_dir/'raw_observations.txt');old=parse_raw(Path(scope['source'])/'raw_observations.txt');case=json.loads(registration.read_text());nodal=register(case,8,4,'full');model=ShiftedResidual(nodal,case['variants']['full']);eta=np.array(saved['accepted_eta']);initial=np.array(saved['initial_eta']);dt=scope['dt_day'];R,_=model.parts(eta);R[:42]+=(eta[:42]-initial[:42])/dt
    residual_recheck=float(max(abs(R-np.array(saved['residual_normalized_day']))));vol=np.array([out[f'seed_volume_{i}'][-1][1] for i in range(40)]);wc=np.array([out[f'seed_wc_{i}'][-1][1] for i in range(40)]);scale=np.array([out[f'seed_scale_{i}'][-1][1] for i in range(40)]);xold=vol*wc;native_x=np.array([out[f'water_{i}'][-1][1] for i in range(40)]);native_h=np.array([out[f'pressure_{i}'][-1][1] for i in range(40)]);seed_error=float(max(abs(xold-np.array([old[f'water_{i}'][12][1] for i in range(40)]))/vol));replay_error=float(max(abs(native_x-np.array([old[f'water_{i}'][13][1] for i in range(40)]))/vol));log=(trace_dir/'native.log').read_text();vecs=[line for line in log.splitlines() if line.startswith('NRVEC ')];logs=[line for line in log.splitlines() if line.startswith('NRLOG ')];last_vec,last_log=vecs[-1],logs[-1];m=re.search(r'argmaxF=(\d+) F=([^ ]+) X=([^ ]+) \| argmaxdx=(\d+) dx=([^ ]+)',last_vec);fi=int(m[1]);F=float(m[2]);X=float(m[3]);di=int(m[4]);maxdx=abs(float(m[5]));dxnorm=float(re.search(r' dxn=([^ ]+)',last_log)[1]);Xnorm=float(re.search(r' Xn=([^ ]+)',last_log)[1]);Q=np.array(saved['throughput_normalized_day']);balanced=abs(R)<=1e-12*(Q+.001*max(Q))+1e-12;small=maxdx<=1e-10*abs(eta);allowed=balanced|small;physical_defect=float(max(abs(R[:40])))*MU;logged_residual_error=abs(F-R[fi])*MU;details=(trace_dir/'solution_details.txt').read_text()
    criteria=dict(seed_encoding=seed_error<=1e-13,scale_unchanged=bool(np.all(scale==MU)),replay_water=replay_error<=1e-11,reference_root=root['review']['passed'],native_physical_defect_observed=physical_defect>1e-8,last_trace_matches_accepted_state=abs(X-eta[fi])<=1e-9*max(1.,abs(eta[fi])),last_trace_residual_consistent=logged_residual_error<=1e-8,all_blocks_exit_allowed_by_logged_maxdx=bool(np.all(allowed)),global_small_update=dxnorm/Xnorm<=1e-10,residual_cache_rechecked=residual_recheck<=1e-12,profile_settings=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details) and re.search(r'update_jacobian_every_iteration\s*:\s*Yes\b',details) and re.search(r'water_jacobian_relative_step\s*:\s*1e-08',details)))
    unchanged=all(sha256(f)==h for f,h in retained.items());criteria['retained_cache_unchanged']=unchanged;criteria={key:bool(value) for key,value in criteria.items()};result=dict(passed=all(criteria.values()),criteria=criteria,native_runs_in_original_trace=1,new_native_runs=0,new_reference_roots=0,independent_root_previously_completed=True,seed_water_content_error=seed_error,replay_vs_original_water_content_error=replay_error,native_vs_local_BE_water_content_error=float(max(abs(native_x-np.array(root['water_m3']))/vol)),native_vs_local_BE_head_error_m=float(max(abs(native_h-np.array(root['pressure_m'])))),physical_BE_defect_m3_day=physical_defect,last_logged_argmaxF=fi,last_logged_F_physical_m3_day=F*MU,last_logged_argmaxdx=di,last_logged_max_abs_dx=maxdx,min_accepted_eta=float(min(abs(eta))),all_components_small_by_maxdx_bound=bool(np.all(small)),balanced_blocks=int(sum(balanced)),exit_allowed_blocks=int(sum(allowed)),global_logged_dx_relative=dxnorm/Xnorm,trace_residual_match_error_m3_day=logged_residual_error,last_NRLOG=last_log,last_NRVEC=last_vec,Newton_iterations=len(logs),causal_exit_evidence_complete=all(criteria.values()),native_accuracy_qualified=False,scope='Actual accepted native one-step exit review from immutable cache; native accuracy fails by design')
    output.mkdir(exist_ok=False);write_json(output/'provenance.json',dict(retained_sha256=retained,auditor_sha256=sha256(Path(__file__)),runner_before_recording_fix_sha256=sha256(executed_source),runner_current_sha256=sha256(runner),recording_fix='Explicit bool conversion only; native/root outputs reused unchanged'));write_json(output/'summary.json',result)
    if not result['passed']:raise ValueError('Trace diagnostic consistency remains incomplete; preserve artifacts.')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','trace-dir','executed-source','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=review(a.registration,a.trace_dir,a.executed_source,a.output);print(json.dumps(r,indent=2))


if __name__=='__main__':main()
