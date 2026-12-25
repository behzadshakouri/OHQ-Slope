"""One freshly manufactured crossing-positive mixed BE control with step-time retention scaling."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_mixed_pair import render
from hydrology.a1_nodal_registration import register
from hydrology.a1_precise_cap_reference import water_increment
from scripts.a1_mixed_pair_control import assess
from hydrology.column import ROOT,parse_raw
from validation.reference_history import sha256,write_json


def study(registration,references,failed,audit,output):
    registration,references,failed,audit,output=[Path(f).resolve() for f in (registration,references,failed,audit,output)]
    fp=json.loads((failed/'native/provenance.json').read_text());ap=json.loads((audit/'provenance.json').read_text());source=Path(fp['source']);binary=Path(fp['binary'])
    if not json.loads((audit/'summary.json').read_text())['passed'] or sha256(registration)!=fp['registration_sha256']:
        raise ValueError('Qualified row audit/exact registration required.')
    fixed={**fp['profile_sha256'],**fp['retained_sha256'],**fp['object_sha256'],**ap['profile_sha256'],**ap['retained_sha256']}
    if any(sha256(f)!=h for f,h in fixed.items()) or sha256(binary)!=fp['binary_sha256'] or any(sha256(source/f)!=h for f,h in fp['tracked_source_sha256'].items()) or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Exact immutable profile/source/binary required.')
    files={str(ROOT/f) for f in ('hydrology/a1_mixed_pair.py','scripts/a1_mixed_pair_control.py','scripts/a1_mixed_scaled_step_positive.py')}
    hashes={f:sha256(f) for f in set(fixed)|files}
    retained={str(folder/name):sha256(folder/name) for folder,names in ((failed,('native/provenance.json','native/negative_critical/manufactured.json')),(audit,('summary.json','provenance.json')),(references,('summary.json','reference_400/history.json'))) for name in names}
    old_manufactured=json.loads((failed/'native/negative_critical/manufactured.json').read_text())
    case=json.loads(registration.read_text());nodal=register(case,8,4,'full');p=nodal_material(case['variants']['full'])
    history=json.loads((references/'reference_400/history.json').read_text());dt=history[-1]['time_day']/400
    heads=[history[29]['pressure_m'][35],.005];volumes=[nodal['geometry']['lumped_volume_m3'][35],.2]
    if old_manufactured['dt_day']!=dt or old_manufactured['initial_head_m']!=heads or old_manufactured['volumes_m3']!=volumes:
        raise ValueError('Manufactured construction diverges from the qualified negative-critical case inputs.')
    targetA=history[31]['pressure_m'][35];delta=volumes[0]*water_increment(targetA,heads[0],p);targetB=heads[1]-delta/(volumes[1]*p['specific_storage']);conductance=delta/(dt*(targetB-targetA))
    if not delta>0 or not targetB>0 or not conductance>0:raise ValueError('Manufactured closed donor control invalid.')
    manufactured=dict(target_head_m=[targetA,targetB],stable_transferred_water_m3=delta,conductance_m2_day=conductance,initial_head_m=heads,volumes_m3=volumes,dt_day=dt,label='crossing_positive')
    if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()):raise ValueError('Inputs changed before native execution.')
    current='render'
    try:
        file=render(output,source,p,heads,volumes,dt,conductance)
        provenance=dict(source=str(source),source_head=fp['source_head'],tracked_source_sha256=fp['tracked_source_sha256'],object_sha256=fp['object_sha256'],binary=str(binary),binary_sha256=fp['binary_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),planned_native_integrations=1,planned_scalar_reference_roots=1)
        write_json(output/'provenance.json',provenance);write_json(output/'manufactured.json',manufactured)
        extra=[]
        for i in range(2):
            extra.append(f'setvalue;object=Head{i},quantity=retention_time,value={dt:.17g}')
            extra.append(f'create observation;type=Observation,name=row_time_{i},object=Head{i},expression=retention_time,observed_data=,error_structure=normal,error_standard_deviation=1')
        base=file.read_text();file.write_text(base+'\n'.join(extra)+'\n')
        write_json(output/'input_equivalence.json',dict(baseline_renderer='hydrology.a1_mixed_pair.render (unchanged)',extra_lines=extra,only_numerical_change='Head retention row time1day->nominaldt',physical_inputs_identical=True,manufactured_from_verification_plan=True))
        if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()) or sha256(binary)!=fp['binary_sha256']:raise ValueError('Inputs changed before native execution.')
        current='native_single_step'
        with (output/'native.log').open('w') as log:
            process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=output,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(output/'raw_observations.txt'),'OHQ_NRLOG':'1','OHQ_NRVEC':'1','OHQ_ITERLOG':'1','OHQ_XDUMP':str(output/'accepted_eta')},timeout=125)
        if process.returncode:raise ValueError('Step-scaled crossing-positive native control failed; preserve outputs.')
        current='audit';r=assess(output,p,dt,conductance,manufactured);raw=parse_raw(output/'raw_observations.txt')
        r['criteria']['effective_row_times']=all(raw[f'row_time_{i}'][-1][1]==dt for i in range(2))
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**fp['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in fp['tracked_source_sha256'].items()) and sha256(binary)==fp['binary_sha256'] and sha256(registration)==fp['registration_sha256']
        r['criteria']['inputs_unchanged']=unchanged;r['passed']=all(r['criteria'].values());write_json(output/'numerical_review.json',r)
        result=dict(passed=r['passed'],review=r,native_integrations=1,scalar_reference_roots=1,crossing_positive_scaled_control_qualified=r['passed'],negative_control_unchanged=True,full94_qualified=False,physical_validation=False)
        write_json(output/'summary.json',result)
        if not r['passed']:raise ValueError('Original physical/head/exit gate failed under row scaling; no further case.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','references','failed','audit','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.references,a.failed,a.audit,a.output);print('Step-scaled crossing-positive BE control:',r['passed'])


if __name__=='__main__':main()
