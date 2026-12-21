"""Finish only split activation cases, retaining three qualified full histories."""
import argparse
import json
from pathlib import Path

from hydrology.a1_cap_reference import CapReference
from hydrology.a1_coupled_cap import render as water_render,control
from hydrology.a1_centered_cap import render as centered_render,trial
from hydrology.a1_nodal_registration import register
from hydrology.column import ROOT
from scripts.a1_element_nonlinear import candidate
from validation.a1_cap_cache import load_cache
from validation.reference_history import sha256,write_json


def study(source,build,registration,research,output):
    import numpy as np
    source,build,registration,research,output=[Path(p).resolve() for p in (source,build,registration,research,output)];case=json.loads(registration.read_text());digest=sha256(registration);output.mkdir(exist_ok=False);binary,provenance=candidate(source,build,output)
    files=[ROOT/f for f in ('hydrology/a1_centered_cap.py','hydrology/a1_coupled_cap.py','hydrology/a1_node_cap.py','hydrology/a1_cap_reference.py','hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','hydrology/a1_nodal_registration.py','components/a1_reference_soil.json','components/a1_node_cap.json','components/a1_exchange_diagnostic.json','components/a1_element_probe.json','validation/a1_cap_cache.py')]+[Path(__file__)]
    provenance.update(profile_sha256={str(f):sha256(f) for f in files},registration_sha256=digest,source_input_sha256=case['source_sha256']);write_json(output/'provenance.json',provenance);records=[];reviews=[];refinement=[];current='retention'
    try:
        descriptors=[('33_A1_Coupled_Cap_Activation_2026-12-20','balanced_reaudit/summary.json','balanced_reaudit/full_50',50,False),('34_A1_Coupled_Activation_Refinement_2026-12-20','native/full_100/summary.json','native/full_100',100,False),('36_A1_Centered_Water_Controls_2026-12-21','native/full_200/summary.json','native/full_200',200,True)]
        nodal=register(case,8,4,'full')
        for phase,result_name,folder_name,steps,centered in descriptors:
            result_file=research/'Progress'/phase/result_name;original=research/'Progress'/phase/folder_name;r=json.loads(result_file.read_text())
            if not r['passed'] or not all(r['criteria'].values()) or r['steps']!=steps or r['actual_steps']!=steps or r['binary_sha256']!=sha256(binary) or sha256(original/'raw_observations.txt')!=r['execution']['raw_sha256'] or sha256(original/'element_soil.ohq')!=r['model_sha256']:raise ValueError('Qualified retained trajectory identity failed.')
            folder=output/f'retained_full_{steps}';folder.mkdir();settings=dict(balanced_constraint=True)
            if centered:settings.update(scaled_ledgers=True,constraint_steps=100,jacobian_relative_step=1e-8)
            model,*_=(centered_render if centered else water_render)(folder,source,nodal,case['variants']['full'],steps,**settings)
            names=['element_soil_components.json','initial.json','uncoupled_spatial_expected.txt','synthetic_cap_scope.json']+(['cap_ledger_components.json','centered_components.json','centered_scope.json'] if centered else [])
            if model.read_text()!=(original/'element_soil.ohq').read_text().replace(str(original),str(folder)) or any(sha256(folder/f)!=sha256(original/f) for f in names):raise ValueError('Retained native inputs differ.')
            proof=dict(passed=True,result=str(result_file),result_sha256=sha256(result_file),raw_sha256=sha256(original/'raw_observations.txt'),exact_native_input_match=True,new_native_solves=0,representation='centered water' if centered else 'physical water',auxiliary_settings=settings);write_json(folder/'retention_proof.json',proof);records.append(dict(fit='full',retained=True,representation=proof['representation'],**r))
        errors=[r['errors']['fine_reference_head_m'] for r in records];ratios=[errors[i]/errors[i+1] for i in (0,1)];criteria=dict(finest_reference=errors[-1]<=1e-4,time_order=all(v>=1.5 for v in ratios));refinement.append(dict(fit='full',passed=all(criteria.values()),criteria=criteria,errors_m=errors,ratios=ratios,mixed_auxiliary_representations_explicit=True));write_json(output/'partial.json',records)
        if not refinement[-1]['passed']:raise ValueError('Retained physical time-refinement gate failed.')
        current='split references';variant=case['variants']['split'];nodal=register(case,8,4,'split');assembled,duration,caps=control(nodal,variant);initial=np.zeros(len(assembled['capacity_m2']));coarse=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,2048);fine=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,4096);cache=output/'reference_split.npz'
        np.savez_compressed(cache,time_coarse_days=np.arange(2049)*coarse.dt,head_increment_coarse_m=np.array(coarse.values),reaction_coarse_m3_day=np.array(coarse.reactions),time_fine_days=np.arange(4097)*fine.dt,head_increment_fine_m=np.array(fine.values),reaction_fine_m3_day=np.array(fine.reactions));cache_sha=sha256(cache);refs=[]
        for panels in (2048,4096):
            ref,review=load_cache(cache,cache_sha,assembled,nodal['rain_total_m3_day'],caps,initial,duration,panels);refs.append(ref);reviews.append(review)
        write_json(output/'cache_reviews.json',reviews);group=[]
        for steps in (50,100,200):
            current=f'split_{steps}'
            if any(sha256(f)!=h for f,h in provenance['profile_sha256'].items()) or sha256(binary)!=provenance['binary_sha256']:raise ValueError('Profile/binary changed during study.')
            r=trial(output/current,source,binary,nodal,variant,steps,*refs);write_json(output/current/'summary.json',r);row=dict(fit='split',retained=False,representation='centered water',**r);records.append(row);group.append(row);write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
            if not r['passed']:raise ValueError('Original split trajectory gate failed; stop.')
        errors=[r['errors']['fine_reference_head_m'] for r in group];ratios=[errors[i]/errors[i+1] for i in (0,1)];criteria=dict(finest_reference=errors[-1]<=1e-4,time_order=all(v>=1.5 for v in ratios),requested_steps=[r['actual_steps'] for r in group]==[50,100,200]);refinement.append(dict(fit='split',passed=all(criteria.values()),criteria=criteria,errors_m=errors,ratios=ratios,mixed_auxiliary_representations_explicit=False))
        unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in provenance['profile_sha256'].items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and all(sha256(Path(case['source'])/f)==h for f,h in case['source_sha256'].items()) and sha256(cache)==cache_sha;result=dict(passed=unchanged and len(records)==6 and all(r['passed'] for r in records+refinement),records=records,refinement=refinement,new_native_histories=3,retained_histories=3,full_reference_reruns=0,source_unchanged=unchanged,positive_activation_qualified=True,source_saturation_qualified=False,ready_for_native_forward=False,scope='Synthetic saturated positive-cap activation/time controls; full cases use explicit auxiliary coordinate variants, no physical/source saturation qualification');result['positive_activation_qualified']=result['passed'];write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records,refinement=refinement));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','research','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.research,a.output);print('Positive activation completion passed:',r['passed'])
    if not r['passed']:raise SystemExit('Activation gate failed; artifacts retained.')


if __name__=='__main__':main()
