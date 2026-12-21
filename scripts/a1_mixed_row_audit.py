"""Bounded row-scaling/Schur/roundoff diagnostics on two retained declared states."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_material import reference
from hydrology.a1_mixed_pressure_water import MU, HEAD_ORIGIN, HEAD_SCALE
from hydrology.a1_unsaturated import capacity
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json


def study(registration,failed,output):
    import numpy as np
    registration,failed,output=[Path(f).resolve() for f in (registration,failed,output)]
    p=json.loads((failed/'native/provenance.json').read_text())
    fixed={**p['profile_sha256'],**p['retained_sha256'],**p['object_sha256']}
    if any(sha256(f)!=h for f,h in fixed.items()) or sha256(registration)!=p['registration_sha256']:
        raise ValueError('Failed-control source/profile/registration changed.')
    retained={str(failed/f):sha256(failed/f) for f in ('native/failure.json','Failure_review.json','declared_intended_step_reference.json','native/negative_critical/manufactured.json','native/negative_critical/pair.ohq','native/negative_critical/native.log','native/negative_critical/solution_details.txt','native/negative_critical/raw_observations.txt')}
    profiles={f:sha256(f) for f in set(fixed)|{str(ROOT/'scripts/a1_mixed_row_audit.py')}}
    output.mkdir(exist_ok=False);write_json(output/'provenance.json',dict(profile_sha256=profiles,retained_sha256=retained,registration_sha256=sha256(registration),native_runs=0,new_reference_roots=0))
    material=nodal_material(json.loads(registration.read_text())['variants']['full'])
    m=json.loads((failed/'native/negative_critical/manufactured.json').read_text());ref=json.loads((failed/'declared_intended_step_reference.json').read_text());v=np.array(m['volumes_m3']);dt=m['dt_day'];g=m['conductance_m2_day'];old=[]
    for line in (failed/'native/negative_critical/pair.ohq').read_text().splitlines():
        if line.startswith('create block;type=A1 Mixed Water,'):
            fields=dict(t.split('=',1) for t in line.split(';')[1].split(','));old.append(float(fields['area'])*float(fields['depth'])*float(fields['initial_water_content'])/float(fields['water_scale']))
    past=np.array(old);jf=g*np.array([[1.,-1.],[-1.,1.]])
    def residual(x,tau):
        h=HEAD_SCALE*(x[2:]-HEAD_ORIGIN);w=np.array([vv*reference(float(hh),material)['water_content'] for vv,hh in zip(v,h)])
        return np.r_[(x[:2]-past)/dt+jf@h/MU,(w/MU-x[:2])/tau]
    records=[]
    try:
        for label,heads,waters in [('declared_seed',m['initial_head_m'],[MU*x for x in past]),('declared_reference',ref['pressure_m'],ref['water_m3'])]:
            x=np.r_[past if label=='declared_seed' else np.array(waters)/MU,HEAD_ORIGIN+np.array(heads)/HEAD_SCALE]
            h=HEAD_SCALE*(x[2:]-HEAD_ORIGIN);c=np.array([vv*(capacity(float(hh),material) if hh<0 else material['specific_storage']) for vv,hh in zip(v,h)])
            canonical=np.diag(c/dt)+jf;matrices=[]
            folder=output/label;folder.mkdir()
            for tau in (1.,dt):
                a=np.block([[np.eye(2)/dt,jf*HEAD_SCALE/MU],[-np.eye(2)/tau,np.diag(c*HEAD_SCALE/(MU*tau))]])
                fd=np.empty((4,4))
                for col in range(4):
                    radius=1e-8*max(abs(float(x[col])),abs(float(past[col])) if col<2 else 0.,1e-12)
                    plus=x.copy();minus=x.copy();plus[col]+=radius;minus[col]-=radius
                    fd[:,col]=(residual(plus,tau)-residual(minus,tau))/(plus[col]-minus[col])
                schur=(a[2:,2:]-a[2:,:2]@np.linalg.solve(a[:2,:2],a[:2,2:]))*(MU*tau/(HEAD_SCALE*dt))
                error=float(np.max(abs(schur-canonical))/np.max(abs(canonical)))
                values=residual(x,tau)
                matrices.append(dict(tau_day=tau,analytic_condition=float(np.linalg.cond(a)),FD_condition=float(np.linalg.cond(fd)),
                                     analytic_singular_values=np.linalg.svd(a,compute_uv=False).tolist(),
                                     canonical_Schur_relative_error=error,soil_physical_residual_m3_day=float(MU*max(abs(values[:2]))),
                                     retention_physical_rate_m3_day=float(MU*max(abs(values[2:]))),
                                     retention_physical_water_error_m3=float(MU*tau*max(abs(values[2:]))),
                                     analytic=a,FD=fd))
                tag='unit_day' if tau==1 else 'step_time'
                np.savetxt(folder/f'{tag}_analytic.txt',a,fmt='%.17g');np.savetxt(folder/f'{tag}_FD.txt',fd,fmt='%.17g')
            d=np.array([1.,1.,1/dt,1/dt])[:,None]
            row_error=lambda left,right:float(max(np.max(abs(left-right),axis=1)/np.maximum(np.max(abs(right),axis=1),1e-300)))
            analytic_error=row_error(matrices[1]['analytic'],d*matrices[0]['analytic']);fd_error=row_error(matrices[1]['FD'],d*matrices[0]['FD'])
            criteria=dict(analytic_row_identity=analytic_error<=1e-12,FD_row_identity=fd_error<=1e-12,Schur_identity=all(t['canonical_Schur_relative_error']<=1e-12 for t in matrices))
            spacing=[dict(cell=i,eta=float(x[i]),eta_ulp=math.ulp(float(x[i])),physical_water_step_m3=MU*math.ulp(float(x[i])),
                          flux_equivalent_head_step_m=MU*math.ulp(float(x[i]))/(dt*g),head_coordinate_step_m=HEAD_SCALE*math.ulp(float(x[i+2]))) for i in range(2)]
            for t in matrices:t.pop('analytic');t.pop('FD')
            row=dict(state=label,passed=all(criteria.values()),criteria=criteria,head_m=h.tolist(),capacities_m2=c.tolist(),
                     analytic_row_relative_error=analytic_error,FD_row_relative_error=fd_error,normalizations=matrices,spacing=spacing,
                     condition_improvement=matrices[0]['analytic_condition']/matrices[1]['analytic_condition'],
                     limitation='Declared seed/reference, not failed native iterate; ULP/(dt*G) is a diagnostic spacing, not an unavoidable global head-error bound')
            records.append(row);write_json(folder/'summary.json',row);write_json(output/'partial.json',records)
            if not row['passed']:raise ValueError('Row-scaling/Schur algebraic gate failed; stop.')
        unchanged=all(sha256(f)==h for f,h in {**profiles,**retained}.items())
        result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,native_runs=0,new_reference_roots=0,
                    row_scaling_equivalence_qualified=True,native_convergence_qualified=False,physical_validation=False,
                    scope='Two states x two analytically chosen row normalizations; matrix/roundoff assessment only, no parameter search or physical accuracy qualification')
        write_json(output/'summary.json',result)
        if not result['passed']:raise ValueError('Row diagnostic integrity failed.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','failed','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.failed,a.output);print('Mixed-row audit:',r['passed'])


if __name__=='__main__':main()
