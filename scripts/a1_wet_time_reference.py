"""Reference-only50/100/200 wet-state temporal study, retaining qualified50."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_nonlinear_cap_reference import ElementLaw,step
from hydrology.a1_nodal_registration import register
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json


def compare(a,b,geometry):
    ratio=len(b)//len(a)
    if len(b)!=ratio*len(a):raise ValueError('Nested temporal grids required.')
    water=pressure=0.;worst_water=worst_head=None
    for j,left in enumerate(a):
        right=b[(j+1)*ratio-1]
        if abs(left['time_day']-right['time_day'])>1e-12:raise ValueError('Retained nested times differ.')
        for i,volume in enumerate(geometry['lumped_volume_m3']):
            dw=abs(left['water_m3'][i]-right['water_m3'][i])/volume;dh=abs(left['pressure_m'][i]-right['pressure_m'][i])
            if dw>water:water=dw;worst_water=dict(node=i,time_day=left['time_day'])
            if dh>pressure:pressure=dh;worst_head=dict(node=i,time_day=left['time_day'])
    return dict(volumetric_water=water,head_m=pressure,worst_water=worst_water,worst_head=worst_head)


def study(registration,previous,reference_dir,output):
    import numpy as np
    registration,previous,reference_dir,output=[Path(p).resolve() for p in (registration,previous,reference_dir,output)];case=json.loads(registration.read_text());prior=json.loads((previous/'summary.json').read_text());pp=json.loads((previous/'provenance.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text())
    if not prior['passed'] or not prior['synthetic_wet_start_discrete_history_qualified'] or sha256(registration)!=pp['registration_sha256'] or any(sha256(f)!=h for f,h in {**pp['profile_sha256'],**pp['retained_sha256'],**rp['profile_sha256'],**rp['original_source_sha256']}.items()):raise ValueError('Qualified exact native/reference prerequisites required.')
    files=set(pp['profile_sha256'])|set(rp['profile_sha256'])|{str(ROOT/'scripts/a1_wet_time_reference.py')};hashes={f:sha256(f) for f in files};retained={str(folder/name):sha256(folder/name) for folder,names in ((previous,('summary.json','provenance.json')),(reference_dir,('summary.json','provenance.json','wet_partial.json','wet_scope.json'))) for name in names};output.mkdir(exist_ok=False);provenance=dict(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),native_runs=0,reused_reference_steps=50);write_json(output/'provenance.json',provenance)
    variant=case['variants']['full'];nodal=register(case,8,4,'full');law=ElementLaw(nodal['geometry'],variant);caps={int(i):r['head_cap_m'] for i,r in nodal['pressure_caps'].items()};q=np.array(nodal['rain_total_m3_day']);duration=json.loads((reference_dir/'wet_scope.json').read_text())['duration_day'];base=json.loads((reference_dir/'wet_partial.json').read_text());groups={50:base};records=[];current='initial'
    if len(base)!=50 or not all(r['review']['passed'] for r in base):raise ValueError('Retained50reference invalid.')
    try:
        for panels in (100,200):
            current=str(panels);folder=output/f'reference_{panels}';folder.mkdir();h=np.full(40,-.02);x0,_=law.evaluate(h);dt=duration/panels;working=set();extracted=0.;max_global=0.;maxima={};history=[];first=None;maximum_newton=0
            for j in range(panels):
                h,x,e,working,review=step(law,h,q,caps,dt,working);extracted+=dt*math.fsum(e);mass=abs(math.fsum(x)-math.fsum(x0)-dt*(j+1)*math.fsum(q)+extracted);max_global=max(max_global,mass);maximum_newton=max(maximum_newton,review['newton_iterations'])
                for key in review['limits']:maxima[key]=max(maxima.get(key,0.),review[key])
                if any(e[i]>1e-6 and caps[i]==0. for i in caps) and first is None:first=(j+1)*dt
                row=dict(time_day=(j+1)*dt,pressure_m=h.tolist(),water_m3=x.tolist(),reaction_m3_day=e.tolist(),active=sorted(working),review=review,global_mass_m3=mass);history.append(row);write_json(folder/'history_partial.json',history)
                if not review['passed'] or mass>1e-10:raise ValueError('Refined reference balance/mass gate failed; stop.')
            initial_first=next(row['time_day'] for row in base if row['reaction_m3_day'][0]>1e-6);criteria=dict(complete=len(history)==panels,global_mass=max_global<=1e-10,active_zero=first is not None,mixed_domain=min(h)<-.001 and max(h)>0,activation_bracket=first is not None and abs(first-initial_first)<=duration/50+1e-15)
            record=dict(panels=panels,passed=bool(all(criteria.values())),criteria={k:bool(v) for k,v in criteria.items()},maxima=maxima,max_global_water_m3=max_global,first_active_zero_day=first,final_pressure_range_m=[float(min(h)),float(max(h))],maximum_newton_iterations=maximum_newton);records.append(record);write_json(folder/'summary.json',record);write_json(output/'partial.json',records);print(panels,record['passed'],flush=True)
            if not record['passed']:raise ValueError('Refined reference history gate failed; stop.')
            groups[panels]=history
        coarse=compare(groups[50],groups[100],nodal['geometry']);fine=compare(groups[100],groups[200],nodal['geometry']);water_ratio=coarse['volumetric_water']/fine['volumetric_water'];head_ratio=coarse['head_m']/fine['head_m'];time=dict(coarse_50_100=coarse,fine_100_200=fine,water_self_convergence_ratio=water_ratio,head_self_convergence_ratio=head_ratio,water_first_order_gate=water_ratio>=1.6,provisional_head_resolution_target_m=1e-3,provisional_head_resolution_gate=fine['head_m']<=1e-3,scope='Self-convergence at nested times; not a continuous exact reference or physical validation')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained}.items()) and sha256(registration)==provenance['registration_sha256'];passed=unchanged and all(r['passed'] for r in records) and time['water_first_order_gate'];result=dict(passed=passed,records=records,temporal=time,inputs_unchanged=unchanged,reused_reference_steps=50,new_reference_steps=300,native_runs=0,ready_for_matched_native_100_200=passed,pressure_time_resolution_qualified=passed and time['provisional_head_resolution_gate'],full_temporal_convergence_qualified=False,physical_validation=False,scope='Full-fit synthetic wet-start nonlinear BE temporal references100/200 with retained50');write_json(output/'summary.json',result)
        if not result['passed']:raise ValueError('Reference water temporal gate failed; stop before native refinement.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','previous','reference-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.previous,a.reference_dir,a.output);print('Reference temporal controls passed:',r['passed'])


if __name__=='__main__':main()
