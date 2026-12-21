"""Explicit applied-element candidate initial derivatives; no simulation/pin update."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_elements import mesh
from hydrology.a1_element_applied import render
from hydrology.column import ROOT
from scripts.a1_water_jacobian import build_harness,read_matrix
from validation.reference_history import sha256,write_json


def study(source,build,registration,output):
    import numpy as np
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 case registration required.')
    source_inputs={str(Path(case['source'])/name):value for name,value in case['source_sha256'].items()}
    if any(sha256(f)!=value for f,value in source_inputs.items()):raise ValueError('Registered A1 inputs changed.')
    profile_files=[ROOT/f for f in ('hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','components/a1_reference_soil.json','components/a1_element_probe.json','scripts/native/a1_water_jacobian.cpp')]+[Path(__file__)]
    fingerprints={str(f):sha256(f) for f in profile_files};output.mkdir(parents=True,exist_ok=False)
    binary,provenance=build_harness(source,build,output);provenance.update(scope='Explicit real-Soil element initial derivative profile; no production change',profile_sha256=fingerprints,source_inputs_sha256=source_inputs,registration_sha256=digest)
    write_json(output/'provenance.json',provenance);records=[]
    for name,nx,nz,fit in [('coarse_full',8,4,'full'),('coarse_split',8,4,'split'),('fine_full',24,10,'full')]:
        geometry=mesh(nx,nz,case['source_metadata'])
        for step in (1e-6,1e-7):
            folder=output/f'{name}_{step:g}';folder.mkdir();model=render(folder,source,geometry,case['variants'][fit])
            if sha256(binary)!=provenance['binary_sha256'] or any(sha256(f)!=value for f,value in fingerprints.items()):raise ValueError('Candidate profile or binary changed.')
            command=[str(binary),str(source/'resources')+'/',str(folder)+'/',str(model),str(folder/'expected.txt'),str(folder/'matrix.txt'),str(step)]
            result=dict(case=name,fit=fit,nodes=len(geometry['nodes_m']),relative_step=step,command=command,model_sha256=sha256(model),component_sha256=sha256(folder/'element_soil_components.json'))
            try:
                with (folder/'native.log').open('w') as log:process=subprocess.run(command,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
                lines=(folder/'native.log').read_text().splitlines();native=json.loads(next(s[7:] for s in lines if s.startswith('RESULT ')));j,dt=read_matrix(folder/'matrix.txt');endpoint,_=read_matrix(folder/'matrix.txt.endpoint')
                initial=json.loads((folder/'initial.json').read_text());c=np.array(initial['capacity_m2']);a=np.array(initial['head_operator_per_day']);native_a=-(j-np.eye(len(c))/dt)*c[None,:]/c[:,None];largest=float(max(np.linalg.eigvals(native_a).real));scale=float(np.max(np.sum(np.abs(a),axis=1)))
                result.update(exit_code=process.returncode,native=native,native_operator_max_error_per_day=float(np.max(np.abs(native_a-a))),native_largest_head_eigenvalue_per_day=largest,endpoint_full_max_difference=float(np.max(np.abs(j-endpoint))),passed=process.returncode==0 and native['passed'] and largest<=1e-10*scale)
            except (subprocess.TimeoutExpired,ValueError,StopIteration,OSError) as error:result.update(passed=False,error=str(error))
            records.append(result);write_json(folder/'result.json',result);write_json(output/'partial.json',records);print(name,step,result['passed'],flush=True)
    unchanged=digest==sha256(registration) and all(sha256(f)==value for f,value in fingerprints.items()) and all(sha256(source/f)==value for f,value in provenance['source_sha256'].items()) and all(sha256(f)==value for f,value in source_inputs.items())
    summary=dict(passed=unchanged and all(x['passed'] for x in records),records=records,source_unchanged=unchanged,ready_for_native_forward=False,
                 scope='Initial saturated physical Soil/element Full-water derivatives; no time integration or unsaturated derivative/physical validation')
    write_json(output/'summary.json',summary);return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.output)
    if not r['passed']:raise SystemExit('Applied element derivative gate failed; evidence retained.')


if __name__=='__main__':main()
