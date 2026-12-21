"""Qualify an independent nonlinear BE cap reference before native switching jobs."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_cap_reference import quadratic_step
from hydrology.a1_coupled_cap import control as positive_control
from hydrology.a1_element_unsaturated import state
from hydrology.a1_nodal_registration import register
from hydrology.a1_nonlinear_cap_reference import ElementLaw, step
from hydrology.a1_material import reference
from hydrology.column import ROOT
from validation.reference_history import sha256, write_json


def study(registration, output):
    import numpy as np
    registration,output=Path(registration).resolve(),Path(output).resolve();case=json.loads(registration.read_text());variant=case['variants']['full'];nodal=register(case,8,4,'full');g=nodal['geometry'];n=len(g['nodes_m']);law=ElementLaw(g,variant);caps={int(i):v['head_cap_m'] for i,v in nodal['pressure_caps'].items()};q=np.array(nodal['rain_total_m3_day']);z=np.array([z for x,z in g['nodes_m']])
    names=('hydrology/a1_nonlinear_cap_reference.py','hydrology/a1_material.py','hydrology/a1_element_unsaturated.py','hydrology/a1_unsaturated.py','hydrology/a1_nodal_registration.py','hydrology/a1_elements.py','hydrology/a1_cap_reference.py','hydrology/a1_coupled_cap.py','scripts/a1_nonlinear_cap_reference.py')
    hashes={str(ROOT/f):sha256(ROOT/f) for f in names};inputs={str(Path(case['source'])/f):h for f,h in case['source_sha256'].items()}
    if any(sha256(f)!=h for f,h in inputs.items()):raise ValueError('Original source registration changed.')
    output.mkdir(exist_ok=False);provenance=dict(profile_sha256=hashes,registration_sha256=sha256(registration),original_source_sha256=inputs,native_runs=0);write_json(output/'provenance.json',provenance);records=[];current='residual'
    try:
        negative=state(g,variant,[-.1]*n);x,f=law.evaluate([-.1]*n);scale=max(abs(f));comparison=max(abs(f-np.array(negative['spatial_residual_m3_day'])));water=max(abs(x-np.array(negative['storage_m3'])));conservation=abs(math.fsum(f))/scale
        record=dict(case=current,spatial_error_m3_day=float(comparison),water_error_m3=float(water),conservation_relative=conservation,passed=bool(comparison<=1e-12 and water<=1e-12 and conservation<=1e-12));records.append(record);write_json(output/'partial.json',records)
        if not record['passed']:raise ValueError('Independent physical law comparison failed.')
        current='manufactured';old=np.full(n,-.1);target=np.full(n,-.08);target[0]=0.;target[5]=.05;expected_e=np.zeros(n);expected_e[0]=.1;dt=1e-4;x0,_=law.evaluate(old);xt,ft=law.evaluate(target);load=(xt-x0)/dt+ft+expected_e
        h,x,e,active,review=step(law,old,load,caps,dt);errors=dict(head_m=float(max(abs(h-target))),water_m3=float(max(abs(x-xt))),reaction_m3_day=float(max(abs(e-expected_e))))
        record=dict(case=current,errors=errors,review=review,active=sorted(active),passed=review['passed'] and errors['head_m']<=1e-8 and errors['water_m3']<=1e-10 and errors['reaction_m3_day']<=1e-8,scope='Manufactured forcing, not source rain');records.append(record);write_json(output/'partial.json',records)
        if not record['passed']:raise ValueError('Manufactured mixed-sign root failed.')
        current='positive_QP_limit';assembled,duration,increment_caps=positive_control(nodal,variant);c=np.array(assembled['capacity_m2']);s=np.array(assembled['stiffness_m2_day']);old=10-z;dt=duration
        v,expected_e,_,qp=quadratic_step(np.diag(c/dt)+s,q,np.zeros(n),increment_caps);positive_caps={i:10+vmax-z[i] for i,vmax in increment_caps.items()}
        h,x,e,active,review=step(law,old,q,positive_caps,dt);errors=dict(head_m=float(max(abs(h+z-10-v))),reaction_m3_day=float(max(abs(e-expected_e))))
        record=dict(case=current,errors=errors,review=review,QP=qp,active=sorted(active),passed=review['passed'] and errors['head_m']<=1e-8 and errors['reaction_m3_day']<=1e-8 and bool(min(h)>1.),scope='Positive-pressure synthetic cap limit only');records.append(record);write_json(output/'partial.json',records)
        if not record['passed']:raise ValueError('Positive saturated QP limit failed.')
        current='source_wet_control';h=np.full(n,-.02);x0,f0=law.evaluate(h);xcap={i:g['lumped_volume_m3'][i]*reference(cap,law.material)['water_content'] for i,cap in caps.items()};event=min((xcap[i]-x0[i])/(q[i]-f0[i]) for i in caps if q[i]-f0[i]>1e-12);duration=2*event;dt=duration/50;active=set();history=[];extracted=0.;max_global=0.;maxima={};first_active=None
        write_json(output/'wet_scope.json',dict(initial_pressure_m=-.02,initial_is_synthetic=True,original_rain_m3_day=q.tolist(),original_pressure_caps_m=caps,duration_day=duration,estimated_first_cap_day=event,steps=50,source_lagged_boundary_algorithm_used=False))
        for j in range(50):
            h,x,e,active,review=step(law,h,q,caps,dt,active);extracted+=dt*math.fsum(e);mass=abs(math.fsum(x)-math.fsum(x0)-dt*(j+1)*math.fsum(q)+extracted);max_global=max(max_global,mass)
            for key in review['limits']:maxima[key]=max(maxima.get(key,0.),review[key])
            if any(e[i]>1e-6 and caps[i]==0. for i in caps) and first_active is None:first_active=(j+1)*dt
            history.append(dict(time_day=(j+1)*dt,pressure_m=h.tolist(),water_m3=x.tolist(),reaction_m3_day=e.tolist(),active=sorted(active),review=review,global_mass_m3=mass));write_json(output/'wet_partial.json',history)
            if mass>1e-10:raise ValueError('Wet reference cumulative mass failed.')
        record=dict(case=current,steps=50,duration_day=duration,first_active_zero_cap_day=first_active,final_min_pressure_m=float(min(h)),final_max_pressure_m=float(max(h)),max_global_water_m3=max_global,maxima=maxima,passed=bool(first_active is not None and min(h)<-.001 and max_global<=1e-10),scope='Synthetic wet antecedent; actual source rainfall and original cap owners/values; no source fitted-initial or physical validation')
        records.append(record);write_json(output/'partial.json',records)
        if not record['passed']:raise ValueError('Wet control failed nontrivial switching/mixed-domain acceptance.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**inputs}.items()) and sha256(registration)==provenance['registration_sha256'];result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,native_runs=0,independent_nonlinear_reference_controls_qualified=unchanged and all(r['passed'] for r in records),native_switching_qualified=False,scope='Independent reference controls only, no native switching/time refinement/physical validation');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','output'):parser.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args();r=study(a.registration,a.output);print('Independent nonlinear cap reference passed:',r['passed'])
    if not r['passed']:raise SystemExit('Nonlinear reference gate failed; preserve artifacts.')


if __name__=='__main__':main()
