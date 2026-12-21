"""Offline local/history and finite-radius stopping attribution, no native runs."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_nodal_registration import register
from hydrology.a1_scaled_water import MU, REACTION_SCALE
from hydrology.a1_source_forced import edges
from hydrology.a1_unsaturated import capacity
from hydrology.a1_wet_residual import AugmentedResidual
from hydrology.column import ROOT, parse_raw
from scripts.a1_wet_native_probe import throughput
from validation.reference_history import sha256, write_json


def tangent(model,head,dt,relative):
    import numpy as np
    n=model.n;a=np.empty((n,n));c=np.array([v*(capacity(float(h),model.law.material) if h<0 else model.law.material['specific_storage']) for h,v in zip(head,model.law.geometry['lumped_volume_m3'])])
    for col in range(n):
        d=relative*max(1.,abs(head[col]));plus=head.copy();minus=head.copy();plus[col]+=d;minus[col]-=d;_,fp=model.law.evaluate(plus);_,fm=model.law.evaluate(minus);a[:,col]=(fp-fm)/(plus[col]-minus[col])
    a+=np.diag(c/dt);return a,c


def correction(a,c,residual,head,caps,active):
    import numpy as np
    dh=np.zeros(len(head));free=[i for i in range(len(head)) if i not in active]
    for i in active:dh[i]=caps[i]-head[i]
    rhs=-residual[free]-a[np.ix_(free,list(active))]@dh[list(active)]
    dh[free]=np.linalg.solve(a[np.ix_(free,free)],rhs);de=np.zeros(len(head))
    for i in active:de[i]=-residual[i]-a[i]@dh
    defect=a@dh+de+residual
    return dh,c*dh,de,float(max(abs(defect)))/max(float(max(abs(residual))),1e-30)


def study(registration,previous,reference_dir,output):
    import numpy as np
    registration,previous,reference_dir,output=[Path(p).resolve() for p in (registration,previous,reference_dir,output)];prior=json.loads((previous/'summary.json').read_text());pp=json.loads((previous/'provenance.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text());case=json.loads(registration.read_text())
    if prior['passed'] or sha256(registration)!=pp['registration_sha256'] or any(sha256(f)!=h for f,h in {**pp['profile_sha256'],**pp['retained_sha256'],**pp['object_sha256'],**rp['profile_sha256'],**rp['original_source_sha256']}.items()):raise ValueError('Exact preserved failed/reference identities required.')
    files=set(pp['profile_sha256'])|{str(ROOT/'scripts/a1_wet_stop_diagnostic.py')};hashes={f:sha256(f) for f in files};retained={str(previous/name):sha256(previous/name) for name in ('summary.json','provenance.json','raw_observations.txt','declared_initial.json','solution_details.txt')};retained.update({str(reference_dir/name):sha256(reference_dir/name) for name in ('wet_partial.json','summary.json','provenance.json')});output.mkdir(exist_ok=False);write_json(output/'provenance.json',dict(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),native_runs=0,new_history_integrations=0))
    v=case['variants']['full'];nodal=register(case,8,4,'full');model=AugmentedResidual(nodal,v);raw=parse_raw(previous/'raw_observations.txt');declared=json.loads((previous/'declared_initial.json').read_text());history=json.loads((reference_dir/'wet_partial.json').read_text());times=[t/24 for t,value in raw['water_0']]
    for name,value in declared.items():raw[name][0]=(0.,value)
    records=[];current='initial'
    try:
        for j in (4,31,33):
            current=str(j);folder=output/f'step_{j}';folder.mkdir();dt=times[j]-times[j-1];head=np.array([raw[f'pressure_{i}'][j][1] for i in range(40)]);x=np.array([raw[f'water_{i}'][j][1] for i in range(40)]);old=np.array([raw[f'water_{i}'][j-1][1] for i in range(40)]);e=np.array([raw[f'reaction_{i}'][j][1] if i in model.caps else 0. for i in range(40)]);ep=np.array([raw[f'reaction_{i}'][j-1][1] if i in model.caps else 0. for i in range(40)]);eta=model.encode(x,e);past=model.encode(old,ep)
            for offset,name in enumerate(('Rain','Collector')):eta[40+offset]=raw[name+'_water'][j][1]/MU;past[40+offset]=raw[name+'_water'][j-1][1]/MU
            q=np.array(nodal['rain_total_m3_day']);_,f=model.law.evaluate(head);local=(x-old)/dt+f-q+e;refold=np.array(history[j-2]['water_m3']);target=(x-refold)/dt+f-q+e;forcing=(old-refold)/dt;active={i for i in model.caps if e[i]>1e-6};caps={i:nodal['pressure_caps'][str(i)]['head_cap_m'] for i in model.caps};expected_dh=np.array(history[j-1]['pressure_m'])-head;expected_de=np.array(history[j-1]['reaction_m3_day'])-e;analyses=[]
            for relative in (1e-6,1e-7):
                a,c=tangent(model,head,dt,relative);dh,dx,de,defect=correction(a,c,local,head,caps,active);th,tx,te,tdefect=correction(a,c,target,head,caps,active)
                analyses.append(dict(relative=relative,local_dh_m=dh.tolist(),local_dx_m3=dx.tolist(),local_de_m3_day=de.tolist(),target_dh_m=th.tolist(),target_dx_m3=tx.tolist(),target_de_m3_day=te.tolist(),local_linear_relative=defect,target_linear_relative=tdefect,max_local_water_relative=float(max(abs(dx/x))),max_target_water_relative=float(max(abs(tx/x))),condition_free=float(np.linalg.cond(a[np.ix_([i for i in range(40) if i not in active],[i for i in range(40) if i not in active])]))))
            R,parts=model.parts(eta);R[:42]+=(eta[:42]-past[:42])/dt;links=throughput(model,v,eta);scales=np.maximum(1e-12,np.maximum(np.maximum(abs(eta),abs(past)),dt*links));radii=1e-6*scales;J=np.empty((54,54))
            for col in range(54):
                plus=eta.copy();minus=eta.copy();plus[col]+=radii[col];minus[col]-=radii[col];fp,_=model.parts(plus);fm,_=model.parts(minus);fp[:42]+=(plus[:42]-past[:42])/dt;fm[:42]+=(minus[:42]-past[:42])/dt;J[:,col]=(fp-fm)/(plus[col]-minus[col])
            delta=np.linalg.solve(J,-R);qfull=links.copy();qfull[:42]+=abs((eta[:42]-past[:42])/dt);balanced=abs(R)<=1e-12*(qfull+.001*max(qfull))+1e-12;stopped=abs(delta)<=1e-10*abs(eta);allowed=balanced|stopped;fd_linear=float(max(abs(J@delta+R)))/max(float(max(abs(R))),1e-30)
            net=np.zeros(40)
            for eidx,l,aidx,bidx,shape,ids in edges(nodal,v):fl=raw[f'flow_{eidx}_{l}'][j][1];net[aidx]-=fl;net[bidx]+=fl
            for i,load in enumerate(q):
                if load:net[i]+=raw[f'rain_{i}'][j][1]
            for i in model.caps:net[i]-=raw[f'reaction_flow_{i}'][j][1]
            observed=(x-old)/dt-net;pressure_agreement=float(max(abs(np.array(analyses[0]['target_dh_m'])-np.array(analyses[1]['target_dh_m']))));pred_h=float(max(abs(np.array(analyses[-1]['target_dh_m'])-expected_dh)));pred_e=float(max(abs(np.array(analyses[-1]['target_de_m3_day'])-expected_de)))
            criteria=dict(physical_residual=float(max(abs(local-observed)))<=1e-8,linear=fd_linear<=1e-10 and all(a['local_linear_relative']<=1e-10 and a['target_linear_relative']<=1e-10 for a in analyses),tangent_radius_agreement=pressure_agreement<=max(1e-10,.001*float(max(abs(expected_dh)))),target_head_prediction=pred_h<=max(1e-10,.01*float(max(abs(expected_dh)))),target_reaction_prediction=pred_e<=1e-8,finite=bool(np.all(np.isfinite(J)) and np.all(np.isfinite(delta))),state_dominated=bool(np.all(scales==np.maximum(abs(eta),abs(past)))))
            record=dict(step=j,passed=all(criteria.values()),criteria=criteria,active=sorted(active),physical_local_residual_max=float(max(abs(local))),history_forcing_max=float(max(abs(forcing))),local_residual_vs_observed_error_m3_day=float(max(abs(local-observed))),target_head_prediction_error_m=pred_h,target_reaction_prediction_error_m3_day=pred_e,head_tangent_radius_difference_m=pressure_agreement,true_tangent_analyses=analyses,FD_delta_eta=delta.tolist(),FD_max_relative_update=float(max(abs(delta/eta))),FD_global_relative_update=float(np.linalg.norm(delta)/np.linalg.norm(eta)),hypothetical_next_step_blocks_balanced=int(sum(balanced)),hypothetical_next_step_blocks_stopped=int(sum(stopped)),hypothetical_next_step_all_blocks_allowed=bool(np.all(allowed)),hypothetical_next_step_global_small=float(np.linalg.norm(delta)/np.linalg.norm(eta))<=1e-10,FD_linear_relative=fd_linear,FD_matrix_condition=float(np.linalg.cond(J)),scope='Reconstructed correction at saved state; not the recorded final native Newton matrix/update')
            write_json(folder/'summary.json',record);write_json(folder/'state_residuals.json',dict(eta=eta.tolist(),past=past.tolist(),physical_local=local.tolist(),physical_target=target.tolist(),history_forcing=forcing.tolist(),expected_head_correction=expected_dh.tolist(),expected_reaction_correction=expected_de.tolist(),normalized_R=R.tolist(),native_style_radii=radii.tolist(),block_residual_balanced=balanced.tolist(),block_small_update=stopped.tolist()));np.savetxt(folder/'native_style_FD_matrix.txt',J,fmt='%.17g');records.append(record);write_json(output/'partial.json',records)
            if not record['passed']:raise ValueError('Offline diagnostic consistency gate failed; stop.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained}.items()) and sha256(registration)==pp['registration_sha256'];result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,native_runs=0,new_history_integrations=0,wet_history_qualified=False,scope='Offline local/history and finite-radius stopping attribution only');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','previous','reference-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.previous,a.reference_dir,a.output);print('Offline wet stopping diagnostic consistency passed:',r['passed'])
    if not r['passed']:raise SystemExit('Diagnostic consistency failed; preserve artifacts.')


if __name__=='__main__':main()
