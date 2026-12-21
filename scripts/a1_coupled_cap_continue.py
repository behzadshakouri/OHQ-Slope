"""Finish five balanced activation cases, retaining the verified full50 pilot."""
import argparse
import json
from pathlib import Path

from hydrology.a1_cap_reference import CapReference
from hydrology.a1_coupled_cap import control,render,trial
from hydrology.a1_nodal_registration import register
from hydrology.column import ROOT
from scripts.a1_element_nonlinear import candidate
from validation.a1_cap_cache import load_cache
from validation.reference_history import sha256,write_json


def retain_pilot(prior,output,source,binary,case):
    prior,output=Path(prior),Path(output);result=json.loads((prior/'balanced_reaudit/summary.json').read_text());provenance=json.loads((prior/'balanced_reaudit/provenance.json').read_text());original=prior/'balanced_reaudit/full_50'
    if not result['passed'] or not all(result['criteria'].values()) or not result['balanced_constraint'] or result['steps']!=50 or result['actual_steps']!=50 or result['binary_sha256']!=sha256(binary):raise ValueError('Require exact verified balanced full50 pilot/profile/binary.')
    archived=prior/'Reviewed_code/hydrology/a1_coupled_cap.py'
    if result['adapter_sha256']!=sha256(ROOT/'hydrology/a1_coupled_cap.py') and (not archived.is_file() or sha256(archived)!=result['adapter_sha256']):raise ValueError('Original pilot audit profile must be present and hash-verified.')
    if sha256(original/'raw_observations.txt')!=result['execution']['raw_sha256'] or sha256(original/'element_soil.ohq')!=result['model_sha256'] or sha256(original/'element_soil_components.json')!=result['component_sha256']:raise ValueError('Preserved pilot artifact changed.')
    folder=output/'retained_full50';folder.mkdir();nodal=register(case,8,4,'full');model,*_=render(folder,source,nodal,case['variants']['full'],50,balanced_constraint=True)
    if model.read_text()!=(original/'element_soil.ohq').read_text().replace(str(original),str(folder)) or any(sha256(folder/f)!=sha256(original/f) for f in ('element_soil_components.json','initial.json','uncoupled_spatial_expected.txt','synthetic_cap_scope.json')):raise ValueError('Re-rendered pilot native inputs differ.')
    proof=dict(passed=True,source_result=str(prior/'balanced_reaudit/summary.json'),source_result_sha256=sha256(prior/'balanced_reaudit/summary.json'),source_raw=str(original/'raw_observations.txt'),raw_sha256=sha256(original/'raw_observations.txt'),identical_model_template_initial_caps=True,new_native_solves=0,repeated_audits=0,original_adapter_sha256=result['adapter_sha256'],current_adapter_sha256=sha256(ROOT/'hydrology/a1_coupled_cap.py'),original_provenance_sha256=sha256(prior/'balanced_reaudit/provenance.json'))
    write_json(folder/'retention_proof.json',proof);return dict(fit='full',retained_without_native_rerun=True,**result),provenance


def study(source,build,registration,prior,output):
    import numpy as np
    source,build,registration,prior,output=[Path(p).resolve() for p in (source,build,registration,prior,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed registration required.')
    inputs={str(Path(case['source'])/f):h for f,h in case['source_sha256'].items()}
    if any(sha256(f)!=h for f,h in inputs.items()):raise ValueError('Registered source changed.')
    names=('hydrology/a1_coupled_cap.py','hydrology/a1_cap_reference.py','hydrology/a1_source_forced.py','hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_element_nonlinear.py','hydrology/a1_element_unsaturated.py','hydrology/a1_elements.py','hydrology/a1_nodal_registration.py','hydrology/a1_unsaturated.py','hydrology/a1_material.py','hydrology/a1_node_cap.py','components/a1_node_cap.json','components/a1_exchange_diagnostic.json','components/a1_reference_soil.json','components/a1_element_probe.json','scripts/a1_element_nonlinear.py','validation/a1_cap_cache.py')
    fingerprints={str(p):sha256(p) for p in [ROOT/f for f in names]+[Path(__file__)]};output.mkdir(parents=True,exist_ok=False);binary,provenance=candidate(source,build,output);provenance.update(profile_sha256=fingerprints,registration_sha256=digest,source_inputs_sha256=inputs);write_json(output/'provenance.json',provenance)
    records=[];refinement=[];current='retained full50';new_solves=0;reference_reviews=[]
    try:
        retained,old=retain_pilot(prior,output,source,binary,case)
        if old['registration_sha256']!=digest:raise ValueError('Pilot registration differs.')
        records.append(retained);write_json(output/'partial.json',records)
        for fit,variant in case['variants'].items():
            nodal=register(case,8,4,fit);assembled,duration,caps=control(nodal,variant);initial=np.zeros(len(assembled['capacity_m2']))
            if fit=='full':cache=prior/'native/reference_full.npz';cache_sha=old['cache_sha256']
            else:
                current='split references';coarse=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,2048);fine=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,4096);cache=output/'reference_split.npz'
                np.savez_compressed(cache,time_coarse_days=np.arange(2049)*coarse.dt,head_increment_coarse_m=np.array(coarse.values),reaction_coarse_m3_day=np.array(coarse.reactions),time_fine_days=np.arange(4097)*fine.dt,head_increment_fine_m=np.array(fine.values),reaction_fine_m3_day=np.array(fine.reactions));cache_sha=sha256(cache)
            refs=[]
            for panels in (2048,4096):
                ref,review=load_cache(cache,cache_sha,assembled,nodal['rain_total_m3_day'],caps,initial,duration,panels);refs.append(ref);reference_reviews.append(dict(fit=fit,retained_from_previous_task=fit=='full',**review))
            write_json(output/'reference_reviews.json',reference_reviews);group=[retained] if fit=='full' else []
            for steps in ((100,200) if fit=='full' else (50,100,200)):
                current=f'{fit}_{steps}'
                if sha256(binary)!=provenance['binary_sha256'] or any(sha256(f)!=h for f,h in fingerprints.items()):raise ValueError('Candidate/profile changed.')
                new_solves+=1;folder=output/current;r=trial(folder,source,binary,nodal,variant,steps,*refs,balanced_constraint=True);write_json(folder/'summary.json',r);row=dict(fit=fit,retained_without_native_rerun=False,**r);records.append(row);group.append(row);write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
                if not r['passed']:raise ValueError('Original single-case gate failed; stop remaining native jobs.')
            errors=[r['errors']['fine_reference_head_m'] for r in group];ratios=[errors[i]/errors[i+1] for i in (0,1)];criteria=dict(finest_reference=errors[-1]<=1e-4,time_order=all(v>=1.5 for v in ratios),requested_steps=[r['actual_steps'] for r in group]==[50,100,200]);refinement.append(dict(fit=fit,fine_reference_errors_m=errors,ratios=ratios,criteria=criteria,passed=all(criteria.values())))
            if not refinement[-1]['passed']:raise ValueError('Original refinement gate failed; stop continuation.')
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),new_native_solves=new_solves,completed_records=records,refinement=refinement,reference_reviews=reference_reviews));raise
    unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in fingerprints.items()) and all(sha256(f)==h for f,h in inputs.items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and sha256(binary)==provenance['binary_sha256'] and all(sha256(r['cache'])==r['cache_sha256'] for r in reference_reviews)
    passed=unchanged and len(records)==6 and new_solves==5 and all(r['passed'] for r in records+refinement)
    result=dict(passed=passed,records=records,refinement=refinement,reference_reviews=reference_reviews,new_native_solves=new_solves,retained_native_results=1,full_reference_reruns=0,source_unchanged=unchanged,synthetic_positive_cap_activation_qualified=passed,source_boundary_switching_qualified=False,ready_for_native_forward=False,scope='Synthetic positive saturated cap activation and temporal refinement; no release, source zero-cap or physical qualification');write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','prior','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.prior,a.output);print('Activation continuation passed:',r['passed'])
    if not r['passed']:raise SystemExit('Activation continuation gate failed; artifacts retained.')


if __name__=='__main__':main()
