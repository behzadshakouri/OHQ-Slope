"""Bounded reference increment/head-Jacobian/root controls; no native histories."""
import argparse
from decimal import Decimal,localcontext
import json
import math
from pathlib import Path

from hydrology.a1_cap_reference import quadratic_step
from hydrology.a1_coupled_cap import control as positive_control
from hydrology.a1_element_unsaturated import state
from hydrology.a1_elements import operator
from hydrology.a1_nodal_registration import register
from hydrology.a1_material import reference
from hydrology.a1_precise_cap_reference import PreciseLaw,water_increment,step,INTERNAL_STOP
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json


def decimal_increment(head,old,p):
    with localcontext() as context:
        context.prec=80
        d=lambda value:Decimal.from_float(float(value))
        def water(h):
            h=d(h);s=max(-h,Decimal(0));a=(d(p['alpha'])*s)**d(p['n']) if s else Decimal(0);se=(-d(p['m'])*(1+a).ln()).exp()
            return d(p['porosity'])*(d(p['residual_saturation'])+(d(p['maximum_saturation'])-d(p['residual_saturation']))*se)+d(p['specific_storage'])*max(h,Decimal(0))
        return float(water(head)-water(old))


def finite_head(law,h,delta=2e-7):
    import numpy as np
    n=len(h);j=np.empty((n,n))
    for col in range(n):
        samples=[]
        for multiple in (2,1,-1,-2):
            value=h.copy();value[col]+=multiple*delta;samples.append(law.evaluate(value)[1])
        j[:,col]=(-samples[0]+8*samples[1]-8*samples[2]+samples[3])/(12*delta)
    return j


def study(registration,qualified_dir,legacy_dir,temporal_dir,output):
    import numpy as np
    registration,qualified_dir,legacy_dir,temporal_dir,output=[Path(p).resolve() for p in (registration,qualified_dir,legacy_dir,temporal_dir,output)];case=json.loads(registration.read_text());qp=json.loads((qualified_dir/'provenance.json').read_text());rp=json.loads((legacy_dir/'provenance.json').read_text())
    if not json.loads((qualified_dir/'summary.json').read_text())['passed'] or sha256(registration)!=qp['registration_sha256'] or any(sha256(f)!=h for f,h in {**qp['profile_sha256'],**qp['retained_sha256'],**rp['profile_sha256'],**rp['original_source_sha256']}.items()):raise ValueError('Exact qualified/legacy physical inputs required.')
    files=set(qp['profile_sha256'])|set(rp['profile_sha256'])|{str(ROOT/f) for f in ('hydrology/a1_precise_cap_reference.py','scripts/a1_precise_reference_controls.py')};hashes={f:sha256(f) for f in files};retained={str(folder/name):sha256(folder/name) for folder,names in ((qualified_dir,('summary.json','provenance.json')),(legacy_dir,('summary.json','provenance.json','wet_partial.json','wet_scope.json')),(temporal_dir,('summary.json','provenance.json','reference_100/history_partial.json','reference_200/history_partial.json'))) for name in names};output.mkdir(exist_ok=False);write_json(output/'provenance.json',dict(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),native_runs=0,new_reference_roots=2,new_reference_histories=0,internal_stop=INTERNAL_STOP));current='scalar';records=[]
    try:
        pairs=[(-1.8,math.nextafter(-1.8,0)),(-.1,-.1+1e-12),(-.02,-.02+1e-12),(-1e-4,-1e-4+1e-12),(-1e-8,0.),(.1,math.nextafter(.1,math.inf)),(.1,.1+1e-12),(1e-5,-1e-5),(0.,-1e-8),(0.,.1),(-.02,-.03),(-.1,.1),(-.1,-.1)];scalar=[];jacobians=[]
        for fit,v in case['variants'].items():
            nodal=register(case,8,4,fit);law=PreciseLaw(nodal['geometry'],v);p=law.material
            for old,h in pairs:
                precise=water_increment(h,old,p);high=decimal_increment(h,old,p);naive=reference(h,p)['water_content']-reference(old,p)['water_content'];relative=abs(precise-high)/abs(high) if high else 0.;scalar.append(dict(fit=fit,old_head=old,new_head=h,stable=precise,decimal80=high,naive=naive,stable_relative=relative,naive_absolute_error=abs(naive-high),naive_lost_nonzero=bool(naive==0 and high!=0),passed=bool(relative<=1e-10 if high else precise==0)))
            write_json(output/'scalar.json',scalar)
            if not all(r['passed'] for r in scalar):raise ValueError('Stable scalar increment high-precision gate failed.')
            current='Jacobian_'+fit
            for pressure in (-.1,-.02,-.001,.1):
                h=np.full(40,pressure);j,c=law.pressure_jacobian(h);fd=finite_head(law,h);scale=float(np.max(abs(j)));error=float(np.max(abs(j-fd)))/scale;conservation=max(abs(math.fsum(j[:,i])) for i in range(40))/scale;criteria=dict(fivepoint=error<=2e-6,column_conservation=conservation<=1e-12);legacy_error=None
                if pressure==-.1:
                    legacy=state(nodal['geometry'],v,[pressure]*40);expected=np.array(legacy['spatial_water_jacobian_per_day'])*np.array(legacy['capacity_m2'])[None,:];legacy_error=float(np.max(abs(j-expected)))/scale;criteria['legacy_negative']=legacy_error<=1e-12
                if pressure==.1:
                    expected=np.array(operator(nodal['geometry'],v)['stiffness_m2_day']);legacy_error=float(np.max(abs(j-expected)))/scale;criteria['legacy_positive']=legacy_error<=1e-12
                row=dict(fit=fit,pressure=pressure,fivepoint_relative=error,column_sum_relative=conservation,legacy_relative=legacy_error,criteria=criteria,passed=all(criteria.values()));jacobians.append(row);write_json(output/'Jacobians.json',jacobians)
                if not row['passed']:raise ValueError('Analytic pressure Jacobian gate failed; stop.')
        current='roots';v=case['variants']['full'];nodal=register(case,8,4,'full');law=PreciseLaw(nodal['geometry'],v);caps={int(i):a['head_cap_m'] for i,a in nodal['pressure_caps'].items()};old=np.full(40,-.1);target=np.full(40,-.08);target[0]=0.;target[5]=.05;expected_e=np.zeros(40);expected_e[0]=.1;dt=1e-4;xold,_=law.evaluate(old);xt,ft=law.evaluate(target);rain=(xt-xold)/dt+ft+expected_e;h,x,e,active,review=step(law,old,rain,caps,dt);errors=dict(head_m=float(max(abs(h-target))),water_m3=float(max(abs(x-xt))),reaction_m3_day=float(max(abs(e-expected_e))));records.append(dict(case='manufactured',errors=errors,review=review,active=sorted(active),passed=review['passed'] and errors['head_m']<=1e-8 and errors['water_m3']<=1e-10 and errors['reaction_m3_day']<=1e-8));write_json(output/'roots.json',records)
        if not records[-1]['passed']:raise ValueError('Precise manufactured root failed.')
        assembled,duration,increment_caps=positive_control(nodal,v);c=np.array(assembled['capacity_m2']);s=np.array(assembled['stiffness_m2_day']);rain=np.array(nodal['rain_total_m3_day']);z=np.array([z for x,z in nodal['geometry']['nodes_m']]);old=10-z;delta,expected_e,_,qpreview=quadratic_step(np.diag(c/duration)+s,rain,np.zeros(40),increment_caps);pcaps={i:10+cap-z[i] for i,cap in increment_caps.items()};h,x,e,active,review=step(law,old,rain,pcaps,duration);errors=dict(head_m=float(max(abs(h+z-10-delta))),reaction_m3_day=float(max(abs(e-expected_e))));records.append(dict(case='positive_QP',errors=errors,review=review,QP=qpreview,passed=review['passed'] and errors['head_m']<=1e-8 and errors['reaction_m3_day']<=1e-8));write_json(output/'roots.json',records)
        if not records[-1]['passed']:raise ValueError('Precise positive QP limit failed.')
        current='cached_balance';cached=[]
        for panels,path in [(50,legacy_dir/'wet_partial.json'),(100,temporal_dir/'reference_100/history_partial.json'),(200,temporal_dir/'reference_200/history_partial.json')]:
            rows=json.loads(path.read_text());old=np.full(40,-.02);oldwater,_=law.evaluate(old);t0=0.;maximum=difference=naive_max=0.
            for row in rows:
                h=np.array(row['pressure_m']);x=np.array(row['water_m3']);e=np.array(row['reaction_m3_day']);dt=row['time_day']-t0;_,f=law.evaluate(h);stable=law.increment(h,old)/dt+f-rain+e;naive=(x-oldwater)/dt+f-rain+e;maximum=max(maximum,float(max(abs(stable))));naive_max=max(naive_max,float(max(abs(naive))));difference=max(difference,float(max(abs(stable-naive))));old=h;oldwater=x;t0=row['time_day']
            r=dict(panels=panels,passed=maximum<=1e-8,max_stable_balance_m3_day=maximum,max_naive_balance_m3_day=naive_max,max_subtraction_rate_difference_m3_day=difference,below_new_internal_stop=maximum<=INTERNAL_STOP,old_roots_not_resolved_again=True);cached.append(r);write_json(output/'cached_balance.json',cached)
            if not r['passed']:raise ValueError('Cached old root physical-equation equivalence exceeds original gate.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained}.items()) and sha256(registration)==qp['registration_sha256'];result=dict(passed=unchanged and all(r['passed'] for r in scalar+jacobians+records+cached),scalar_count=len(scalar),max_scalar_relative=max(r['stable_relative'] for r in scalar),naive_lost_nonzero_count=sum(r['naive_lost_nonzero'] for r in scalar),Jacobian_count=len(jacobians),max_Jacobian_fivepoint_relative=max(r['fivepoint_relative'] for r in jacobians),root_controls=records,cached_balance=cached,inputs_unchanged=unchanged,native_runs=0,new_reference_roots=2,new_reference_histories=0,precise_reference_functional_controls_qualified=unchanged and all(r['passed'] for r in scalar+jacobians+records+cached),finer_pressure_resolution_qualified=False,physical_validation=False,scope='Stable-increment/head-Jacobian reference functional controls, old roots retained');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_roots=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','qualified-dir','legacy-dir','temporal-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.qualified_dir,a.legacy_dir,a.temporal_dir,a.output);print('Precise reference functional controls passed:',r['passed'])
    if not r['passed']:raise SystemExit('Precise reference control failed; preserve artifacts.')


if __name__=='__main__':main()
