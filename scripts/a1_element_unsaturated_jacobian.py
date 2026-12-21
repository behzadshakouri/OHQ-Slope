"""Candidate Full derivatives vs analytic/five-point unsaturated element references."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess

from hydrology.a1_elements import mesh
from hydrology.a1_element_applied import render
from hydrology.a1_element_unsaturated import state,five_point
from hydrology.column import ROOT
from scripts.a1_water_jacobian import build_harness,read_matrix
from validation.reference_history import sha256,write_json


def reference_check(geometry,variant,pressure):
    payload=state(geometry,variant,[pressure]*len(geometry['nodes_m']));j=payload['spatial_water_jacobian_per_day'];finite=five_point(geometry,variant,payload['storage_m3'])
    scale=max(abs(v) for row in j for v in row);error=max(abs(a-b) for row,ref in zip(j,finite) for a,b in zip(row,ref))/scale
    conservation=max(abs(math.fsum(row[col] for row in j)) for col in range(len(j)))/scale
    return payload,dict(passed=error<=2e-6 and conservation<=1e-12,analytic_five_point_relative=error,column_conservation_relative=conservation,five_point_relative_step=2e-5)


def study(source,build,registration,output):
    import numpy as np
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    inputs={str(Path(case['source'])/name):value for name,value in case['source_sha256'].items()}
    if any(sha256(f)!=v for f,v in inputs.items()):raise ValueError('Registered source changed.')
    profile=[ROOT/f for f in ('hydrology/a1_element_applied.py','hydrology/a1_element_unsaturated.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','components/a1_reference_soil.json','components/a1_element_probe.json','scripts/native/a1_water_jacobian.cpp')]+[Path(__file__)]
    fingerprints={str(f):sha256(f) for f in profile};output.mkdir(parents=True,exist_ok=False);geometry=mesh(8,4,case['source_metadata']);references={}
    for fit,variant in case['variants'].items():
        for pressure in (-1.,-.1):
            payload,checks=reference_check(geometry,variant,pressure);references[(fit,pressure)]=(payload,checks);write_json(output/f'reference_{fit}_{abs(pressure):g}.json',dict(payload=payload,checks=checks))
            if not checks['passed']:raise ValueError('Independent unsaturated derivative/reference gate failed; no native runs.')
    binary,provenance=build_harness(source,build,output);provenance.update(scope='Explicit unsaturated element initial Full derivatives; no time integration',profile_sha256=fingerprints,source_input_sha256=inputs,registration_sha256=digest)
    write_json(output/'provenance.json',provenance);records=[]
    cases=[(fit,p,step) for fit in case['variants'] for p in (-1.,-.1) for step in (1e-6,1e-7)]+[('full',None,1e-7)]
    for fit,pressure,step in cases:
        name=f'{fit}_{abs(pressure):g}_{step:g}' if pressure is not None else 'legacy_positive';folder=output/name;folder.mkdir()
        if pressure is None:model=render(folder,source,geometry,case['variants'][fit]);checks=dict(passed=True,legacy_default_head=True)
        else:
            payload,checks=references[(fit,pressure)];model=render(folder,source,geometry,case['variants'][fit],heads=payload['head_m'],pressure_domain='unsaturated',derivative_reference=payload)
        if sha256(binary)!=provenance['binary_sha256'] or any(sha256(f)!=v for f,v in fingerprints.items()):raise ValueError('Candidate binary/profile changed.')
        command=[str(binary),str(source/'resources')+'/',str(folder)+'/',str(model),str(folder/'expected.txt'),str(folder/'matrix.txt'),str(step)]
        r=dict(case=name,fit=fit,pressure_m=pressure,relative_step=step,reference_checks=checks,command=command,model_sha256=sha256(model),component_sha256=sha256(folder/'element_soil_components.json'))
        try:
            with (folder/'native.log').open('w') as log:process=subprocess.run(command,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
            native=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')))
            full,dt=read_matrix(folder/'matrix.txt');endpoint,_=read_matrix(folder/'matrix.txt.endpoint')
            with (folder/'expected.txt').open() as f:
                n=int(f.readline());expected=np.array([list(map(float,f.readline().split())) for _ in range(n)])+np.eye(n)/dt
            scale=float(np.max(np.abs(expected)));ep_error=float(np.max(np.abs(endpoint-expected)))/scale
            r.update(exit_code=process.returncode,native=native,endpoint_reference_relative_error=ep_error,endpoint_passes_Full_tolerance=bool(ep_error<=2e-7),endpoint_full_max_difference=float(np.max(np.abs(endpoint-full))),passed=bool(process.returncode==0 and native['passed'] and checks['passed']))
        except (subprocess.TimeoutExpired,ValueError,StopIteration,OSError) as error:r.update(passed=False,error=str(error))
        records.append(r);write_json(folder/'result.json',r);write_json(output/'partial.json',records);print(name,r['passed'],flush=True)
    unchanged=digest==sha256(registration) and all(sha256(f)==v for f,v in fingerprints.items()) and all(sha256(f)==v for f,v in inputs.items()) and all(sha256(source/f)==v for f,v in provenance['source_sha256'].items())
    result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,ready_for_native_forward=False,
                scope='Initial strictly-unsaturated full residual derivatives and one legacy-positive fallback; no nonlinear transient or spatial/physical promotion')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.output)
    if not r['passed']:raise SystemExit('Unsaturated derivative gate failed; artifacts retained.')


if __name__=='__main__':main()
