"""One saved-step native Newton exit trace; no full-history retry or engine edit."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess

from hydrology.a1_nonlinear_cap_reference import step
from hydrology.a1_nodal_registration import register
from hydrology.a1_shifted_controller import ShiftedResidual, ORIGIN, RELATIVE_STEP
from hydrology.a1_scaled_water import MU
from hydrology.a1_zero_cap import head_from_water
from hydrology.column import ROOT,parse_raw
from scripts.a1_shifted_wet_history import prepare_shifted
from scripts.a1_wet_native_probe import throughput
from validation.reference_history import sha256,write_json


def study(source,registration,previous,output):
    import numpy as np
    source,registration,previous,output=[Path(p).resolve() for p in (source,registration,previous,output)];pp=json.loads((previous/'provenance.json').read_text());failed=previous/'native_200';summary=json.loads((failed/'summary.json').read_text());case=json.loads(registration.read_text())
    if summary['passed'] or sha256(registration)!=pp['registration_sha256'] or any(sha256(f)!=h for f,h in {**pp['profile_sha256'],**pp['retained_sha256'],**pp['object_sha256']}.items()) or any(sha256(source/f)!=h for f,h in pp['tracked_source_sha256'].items()):raise ValueError('Exact failed native/source identities required.')
    binary=Path(pp['binary'])
    if sha256(binary)!=pp['binary_sha256']:raise ValueError('Original readonly console changed.')
    hashes={f:sha256(f) for f in set(pp['profile_sha256'])|{str(ROOT/'scripts/a1_wet_single_step_trace.py')}};retained={str(failed/name):sha256(failed/name) for name in ('summary.json','raw_observations.txt','declared_initial.json','solution_details.txt')};retained.update({str(previous/'provenance.json'):sha256(previous/'provenance.json')});output.mkdir(exist_ok=False);provenance=dict(source=str(source),source_head=pp['source_head'],tracked_source_sha256=pp['tracked_source_sha256'],object_sha256=pp['object_sha256'],binary=str(binary),binary_sha256=pp['binary_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),source_step=13,seed_step=12,planned_native_runs=1,planned_reference_roots=1);write_json(output/'provenance.json',provenance);current='prepare'
    try:
        v=case['variants']['full'];nodal=register(case,8,4,'full');model=ShiftedResidual(nodal,v);raw=parse_raw(failed/'raw_observations.txt');dt=(raw['water_0'][-1][0]/24)/200;seed={name:rows[12][1] for name,rows in raw.items()};file,declared,_=prepare_shifted(output,source,nodal,v,dt);g=nodal['geometry'];seed_wc=[seed[f'water_{i}']/vol for i,vol in enumerate(g['lumped_volume_m3'])];lines=[]
        for line in file.read_text().splitlines():
            if line.startswith('create block;'):
                fields=dict(part.split('=',1) for part in line.split(';',1)[1].split(','));name=fields['name']
                if name.startswith('Node'):fields['initial_water_content']=format(seed_wc[int(name[4:])],'.17g')
                elif name in ('Rain','Collector'):fields['initial_physical_water']=format(seed[name+'_water'],'.17g')
                elif name.startswith('Cap'):fields['initial_coordinate']=format(seed['coordinate_'+name[3:]],'.17g')
                line='create block;'+','.join(f'{k}={value}' for k,value in fields.items())
            if line.startswith('setvalue;') and 'quantity=initial_time_step,' in line:line=f'setvalue;object=system,quantity=initial_time_step,value={dt:.17g}'
            lines.append(line)
        metadata=[]
        for i in range(40):
            for label,quantity in [('seed_wc','initial_water_content'),('seed_volume','bulk_volume'),('seed_scale','water_scale')]:metadata.append(f'create observation;type=Observation,name={label}_{i},object=Node{i},expression={quantity},observed_data=,error_structure=normal,error_standard_deviation=1')
        index=next(i for i,line in enumerate(lines) if line.startswith('setvalue;'));lines[index:index]=metadata;file.write_text('\n'.join(lines)+'\n');write_json(output/'declared_initial.json',seed);write_json(output/'replay_scope.json',dict(seed_step=12,target_step=13,source=str(failed),dt_day=dt,initial_bath_water_m3={name:seed[name+'_water'] for name in ('Rain','Collector')},unchanged_origin=ORIGIN,unchanged_FD=RELATIVE_STEP,observations_added_only_for_native_parsed_constants=True))
        current='native_single_step'
        with (output/'native.log').open('w') as log:process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=output,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(output/'raw_observations.txt'),'OHQ_NRLOG':'1','OHQ_NRVEC':'1','OHQ_XDUMP':str(output/'accepted_eta')},timeout=125)
        if process.returncode:raise ValueError('Single-step native trace failed; preserve logs.')
        out=parse_raw(output/'raw_observations.txt');times=[t/24 for t,value in out['water_0']]
        if len(times)!=2 or abs(times[-1]-dt)>1e-15 or any([t/24 for t,value in rows]!=times for rows in out.values()) or any(not math.isfinite(value) for rows in out.values() for t,value in rows):raise ValueError('Exactly one finite native step required.')
        parsed_wc=[out[f'seed_wc_{i}'][-1][1] for i in range(40)];volume=[out[f'seed_volume_{i}'][-1][1] for i in range(40)];scale=[out[f'seed_scale_{i}'][-1][1] for i in range(40)];xold=np.array([a*b for a,b in zip(parsed_wc,volume)]);old_head=np.array([head_from_water(w,model.law.material) for w in parsed_wc]);initial=model.encode(xold,[seed.get(f'reaction_{i}',0.) for i in range(40)])
        for j,name in enumerate(('Rain','Collector')):initial[40+j]=seed[name+'_water']/MU
        final_values=np.loadtxt(output/'accepted_eta_sv0.txt',comments='#');eta=final_values[:,1]
        if final_values.shape!=(54,2) or not np.all(np.isfinite(eta)):raise ValueError('Complete accepted54coordinate dump required.')
        native_head=np.array([out[f'pressure_{i}'][-1][1] for i in range(40)]);native_x=np.array([out[f'water_{i}'][-1][1] for i in range(40)]);native_e=np.array([out[f'reaction_{i}'][-1][1] if i in model.caps else 0. for i in range(40)]);caps={int(i):v['head_cap_m'] for i,v in nodal['pressure_caps'].items()};q=np.array(nodal['rain_total_m3_day']);current='reference_root';h,x,e,active,review=step(model.law,old_head,q,caps,dt);write_json(output/'independent_root.json',dict(pressure_m=h.tolist(),water_m3=x.tolist(),reaction_m3_day=e.tolist(),active=sorted(active),review=review,seed_forward_water_discrepancy_m3=float(max(abs(model.law.evaluate(old_head)[0]-xold)))))
        residual,parts=model.parts(eta);residual[:42]+=(eta[:42]-initial[:42])/dt;physical_defect=float(max(abs(residual[:40])))*MU;links=throughput(model,v,eta);Q=links.copy();Q[:42]+=abs((eta[:42]-initial[:42])/dt);balanced=abs(residual)<=1e-12*(Q+.001*max(Q))+1e-12
        log=(output/'native.log').read_text();vecs=[line for line in log.splitlines() if line.startswith('NRVEC ')];logs=[line for line in log.splitlines() if line.startswith('NRLOG ')]
        if not vecs or not logs:raise ValueError('Actual native Newton trace missing.')
        last_vec=vecs[-1];last_log=logs[-1];match=re.search(r'argmaxF=(\d+) F=([^ ]+) X=([^ ]+) \| argmaxdx=(\d+) dx=([^ ]+)',last_vec)
        if not match:raise ValueError('Unrecognized native NRVEC format.')
        fi=int(match[1]);logged_F=float(match[2]);logged_X=float(match[3]);di=int(match[4]);max_dx=abs(float(match[5]));dxnorm=float(re.search(r' dxn=([^ ]+)',last_log)[1]);Xnorm=float(re.search(r' Xn=([^ ]+)',last_log)[1]);small_upper=max_dx<=1e-10*abs(eta);allowed=balanced|small_upper
        seed_error=max(abs(xold[i]-seed[f'water_{i}'])/volume[i] for i in range(40));replay_error=max(abs(native_x[i]-raw[f'water_{i}'][13][1])/volume[i] for i in range(40));logged_residual_error=abs(logged_F-residual[fi])*MU;criteria=dict(seed_encoding=seed_error<=1e-13,scale_unchanged=all(value==MU for value in scale),replay_water=replay_error<=1e-11,reference_root=review['passed'],native_physical_defect_observed=physical_defect>1e-8,last_trace_matches_accepted_state=abs(logged_X-eta[fi])<=1e-9*max(1.,abs(eta[fi])),last_trace_residual_consistent=logged_residual_error<=1e-8,all_blocks_exit_allowed_by_logged_maxdx=bool(np.all(allowed)),global_small_update=dxnorm/Xnorm<=1e-10)
        details=(output/'solution_details.txt').read_text();criteria['profile_settings']=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details) and re.search(r'update_jacobian_every_iteration\s*:\s*Yes\b',details) and re.search(r'water_jacobian_relative_step\s*:\s*1e-08',details));unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**pp['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in pp['tracked_source_sha256'].items()) and sha256(binary)==pp['binary_sha256'] and sha256(registration)==provenance['registration_sha256'];criteria['inputs_unchanged']=unchanged;criteria={key:bool(value) for key,value in criteria.items()}
        result=dict(passed=all(criteria.values()),criteria=criteria,native_runs=1,independent_reference_roots=1,full_history_runs=0,seed_water_content_error=seed_error,replay_vs_original_water_content_error=replay_error,native_vs_local_BE_water_content_error=float(max(abs(native_x-x)/np.array(volume))),native_vs_local_BE_head_error_m=float(max(abs(native_head-h))),physical_BE_defect_m3_day=physical_defect,last_logged_argmaxF=fi,last_logged_F_physical_m3_day=logged_F*MU,last_logged_argmaxdx=di,last_logged_max_abs_dx=max_dx,min_accepted_eta=float(min(abs(eta))),all_components_small_by_maxdx_bound=bool(np.all(small_upper)),balanced_blocks=int(sum(balanced)),exit_allowed_blocks=int(sum(allowed)),global_logged_dx_relative=dxnorm/Xnorm,trace_residual_match_error_m3_day=logged_residual_error,last_NRLOG=last_log,last_NRVEC=last_vec,causal_exit_evidence_complete=all(criteria.values()),native_accuracy_qualified=False,scope='Actual accepted single-step native exit trace, not physical/history accuracy qualification');write_json(output/'state_residual_review.json',dict(initial_eta=initial.tolist(),accepted_eta=eta.tolist(),residual_normalized_day=residual.tolist(),throughput_normalized_day=Q.tolist(),balanced=balanced.tolist(),small_update_upper_bound=small_upper.tolist(),exit_allowed_upper_bound=allowed.tolist(),parsed_initial_water_content=parsed_wc,parsed_bulk_volume=volume));write_json(output/'summary.json',result)
        if not result['passed']:raise ValueError('Single-step diagnostic consistency incomplete; preserve evidence.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','registration','previous','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.registration,a.previous,a.output);print('Actual single-step Newton exit diagnostic passed:',r['passed'])


if __name__=='__main__':main()
