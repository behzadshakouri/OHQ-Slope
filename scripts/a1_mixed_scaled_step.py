"""One exact-input negative mixed BE control with step-time retention scaling."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.column import ROOT,parse_raw
from scripts.a1_mixed_pair_control import assess
from validation.reference_history import sha256,write_json


def study(registration,failed,audit,output):
    registration,failed,audit,output=[Path(f).resolve() for f in (registration,failed,audit,output)]
    fp=json.loads((failed/'native/provenance.json').read_text());ap=json.loads((audit/'provenance.json').read_text());source=Path(fp['source']);binary=Path(fp['binary']);old=failed/'native/negative_critical'
    if not json.loads((audit/'summary.json').read_text())['passed'] or sha256(registration)!=fp['registration_sha256']:
        raise ValueError('Qualified row audit/exact registration required.')
    fixed={**fp['profile_sha256'],**fp['retained_sha256'],**fp['object_sha256'],**ap['profile_sha256'],**ap['retained_sha256']}
    if any(sha256(f)!=h for f,h in fixed.items()) or sha256(binary)!=fp['binary_sha256'] or any(sha256(source/f)!=h for f,h in fp['tracked_source_sha256'].items()) or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Exact immutable profile/source/binary required.')
    hashes={f:sha256(f) for f in set(fixed)|{str(ROOT/'scripts/a1_mixed_scaled_step.py')}}
    retained={str(folder/name):sha256(folder/name) for folder,names in ((old,('pair.ohq','mixed_pair.json','manufactured.json','native.log','solution_details.txt','raw_observations.txt')),(failed,('native/provenance.json','native/failure.json','Failure_review.json')),(audit,('summary.json','provenance.json'))) for name in names}
    output.mkdir(exist_ok=False);provenance=dict(source=str(source),source_head=fp['source_head'],tracked_source_sha256=fp['tracked_source_sha256'],object_sha256=fp['object_sha256'],binary=str(binary),binary_sha256=fp['binary_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),planned_native_integrations=1,planned_scalar_reference_roots=1)
    write_json(output/'provenance.json',provenance);current='prepare'
    try:
        manufactured=json.loads((old/'manufactured.json').read_text());dt=manufactured['dt_day'];original=(old/'pair.ohq').read_text();base=original.replace(str(old),str(output));extra=[]
        for i in range(2):
            extra.append(f'setvalue;object=Head{i},quantity=retention_time,value={dt:.17g}')
            extra.append(f'create observation;type=Observation,name=row_time_{i},object=Head{i},expression=retention_time,observed_data=,error_structure=normal,error_standard_deviation=1')
        file=output/'pair.ohq';file.write_text(base+'\n'.join(extra)+'\n')
        for name in ('mixed_pair.json','manufactured.json'):shutil.copy2(old/name,output/name)
        if file.read_text()[:len(base)].replace(str(output),str(old))!=original or sha256(output/'mixed_pair.json')!=sha256(old/'mixed_pair.json'):
            raise ValueError('Input equivalence failed.')
        write_json(output/'input_equivalence.json',dict(passed=True,baseline=str(old),unchanged_template_sha256=sha256(output/'mixed_pair.json'),extra_lines=extra,physical_inputs_identical=True,only_numerical_change='Head retention row time1day->nominaldt'))
        if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()):raise ValueError('Inputs changed before native execution.')
        current='native_single_step'
        with (output/'native.log').open('w') as log:
            process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=output,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(output/'raw_observations.txt'),'OHQ_NRLOG':'1','OHQ_NRVEC':'1','OHQ_ITERLOG':'1','OHQ_XDUMP':str(output/'accepted_eta')},timeout=125)
        if process.returncode:raise ValueError('Step-scaled single native control failed; preserve outputs.')
        current='audit';p=nodal_material(json.loads(registration.read_text())['variants']['full']);r=assess(output,p,dt,manufactured['conductance_m2_day'],manufactured);raw=parse_raw(output/'raw_observations.txt')
        r['criteria']['effective_row_times']=all(raw[f'row_time_{i}'][-1][1]==dt for i in range(2))
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**fp['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in fp['tracked_source_sha256'].items()) and sha256(binary)==fp['binary_sha256'] and sha256(registration)==fp['registration_sha256']
        r['criteria']['inputs_unchanged']=unchanged;r['passed']=all(r['criteria'].values());write_json(output/'numerical_review.json',r)
        result=dict(passed=r['passed'],review=r,native_integrations=1,scalar_reference_roots=1,inputs_unchanged=unchanged,negative_scaled_control_qualified=r['passed'],positive_case_qualified=False,full94_qualified=False,physical_validation=False)
        write_json(output/'summary.json',result)
        if not r['passed']:raise ValueError('Original physical/head/exit gate failed under row scaling; no further case.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','failed','audit','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.failed,a.audit,a.output);print('Step-scaled negative BE control:',r['passed'])


if __name__=='__main__':main()
