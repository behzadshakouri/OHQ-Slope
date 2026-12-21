"""Bounded synthetic coupled positive-cap activation study."""
import argparse
import json
from pathlib import Path

from hydrology.a1_nodal_registration import register
from hydrology.a1_coupled_cap import control,trial
from hydrology.a1_cap_reference import CapReference
from hydrology.column import ROOT
from scripts.a1_element_nonlinear import candidate
from validation.reference_history import sha256,write_json


def study(source,build,registration,output,balanced_constraint=False):
    import numpy as np
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    inputs={str(Path(case['source'])/f):h for f,h in case['source_sha256'].items()}
    if any(sha256(f)!=h for f,h in inputs.items()):raise ValueError('Registered source changed.')
    names=('hydrology/a1_coupled_cap.py','hydrology/a1_cap_reference.py','hydrology/a1_source_forced.py','hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_element_nonlinear.py','hydrology/a1_element_unsaturated.py','hydrology/a1_elements.py','hydrology/a1_nodal_registration.py','hydrology/a1_unsaturated.py','hydrology/a1_material.py','hydrology/a1_node_cap.py','components/a1_node_cap.json','components/a1_exchange_diagnostic.json','components/a1_reference_soil.json','components/a1_element_probe.json','scripts/a1_element_nonlinear.py')
    fingerprints={str(p):sha256(p) for p in [ROOT/f for f in names]+[Path(__file__)]};output.mkdir(parents=True,exist_ok=False);binary,provenance=candidate(source,build,output);provenance.update(profile_sha256=fingerprints,registration_sha256=digest,source_inputs_sha256=inputs);write_json(output/'provenance.json',provenance)
    records=[];refinement=[];current='references'
    try:
        for fit,variant in case['variants'].items():
            nodal=register(case,8,4,fit);assembled,duration,caps=control(nodal,variant);initial=np.zeros(len(assembled['capacity_m2']));coarse=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,2048);fine=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,4096)
            np.savez_compressed(output/f'reference_{fit}.npz',time_coarse_days=np.arange(2049)*coarse.dt,head_increment_coarse_m=np.array(coarse.values),reaction_coarse_m3_day=np.array(coarse.reactions),time_fine_days=np.arange(4097)*fine.dt,head_increment_fine_m=np.array(fine.values),reaction_fine_m3_day=np.array(fine.reactions))
            group=[]
            for steps in (50,100,200):
                current=f'{fit}_{steps}'
                if sha256(binary)!=provenance['binary_sha256'] or any(sha256(f)!=h for f,h in fingerprints.items()):raise ValueError('Candidate/profile changed.')
                folder=output/current;r=trial(folder,source,binary,nodal,variant,steps,coarse,fine,balanced_constraint=balanced_constraint);write_json(folder/'summary.json',r);row=dict(fit=fit,**r);records.append(row);group.append(row);write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
            errors=[r['errors']['fine_reference_head_m'] for r in group];ratios=[errors[i]/errors[i+1] for i in (0,1)];criteria=dict(finest_reference=errors[-1]<=1e-4,time_order=all(v>=1.5 for v in ratios),requested_steps=all(r['actual_steps']==r['steps'] for r in group));refinement.append(dict(fit=fit,continuous_errors_m=errors,ratios=ratios,criteria=criteria,passed=all(criteria.values())))
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise
    unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in fingerprints.items()) and all(sha256(f)==h for f,h in inputs.items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and sha256(binary)==provenance['binary_sha256']
    result=dict(passed=unchanged and all(r['passed'] for r in records) and all(r['passed'] for r in refinement),records=records,refinement=refinement,source_unchanged=unchanged,ready_for_native_forward=False,source_boundary_switching_qualified=False,synthetic_positive_cap_activation_qualified=unchanged and all(r['passed'] for r in records) and all(r['passed'] for r in refinement),scope='Synthetic positive saturated cap activation; not source boundary or physical validation');write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--balanced-constraint',action='store_true');a=p.parse_args();r=study(a.source,a.build,a.registration,a.output,a.balanced_constraint);print('Coupled cap activation passed:',r['passed'])
    if not r['passed']:raise SystemExit('Coupled cap activation gates failed; preserve artifacts.')


if __name__=='__main__':main()
