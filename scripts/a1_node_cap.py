"""Bounded positive nodal cap DAE controls in the isolated Full candidate."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from hydrology.a1_node_cap import render,run,MODES
from hydrology.column import ROOT
from scripts.a1_water_jacobian import build_harness
from validation.reference_history import sha256,write_json


def study(source,build,output):
    source,build,output=[Path(p).resolve() for p in (source,build,output)];output.mkdir(parents=True,exist_ok=False)
    files=[ROOT/f for f in ('hydrology/a1_node_cap.py','components/a1_node_cap.json','components/a1_reference_soil.json','components/a1_exchange_diagnostic.json','scripts/native/a1_water_jacobian.cpp')]+[Path(__file__)]
    fingerprints={str(f):sha256(f) for f in files};harness,provenance=build_harness(source,build,output);console=build/'OpenHydroQual-Console';binary=output/f'candidate_console_{sha256(console)[:12]}';shutil.copy2(console,binary);binary.chmod(binary.stat().st_mode & ~0o222)
    provenance.update(profile_sha256=fingerprints,trajectory_binary=str(binary),trajectory_binary_sha256=sha256(binary),main_object_sha256=sha256(build/'main.o'));write_json(output/'provenance.json',provenance);jacobian=[];records=[]
    try:
        for label,active in [('inactive',False),('active',True)]:
            folder=output/f'jacobian_{label}';folder.mkdir();model,s=render(folder,source,'activation' if active else 'below',50,active_initial=active)
            command=[str(harness),str(source/'resources')+'/',str(folder)+'/',str(model),str(folder/'expected.txt'),str(folder/'matrix.txt'),'1e-7']
            with (folder/'native.log').open('w') as log:p=subprocess.run(command,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
            native=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')));r=dict(branch=label,exit_code=p.returncode,native=native,passed=p.returncode==0 and native['passed'] and native['rigid_unknowns']==1);jacobian.append(r);write_json(folder/'result.json',r)
            if not r['passed']:raise ValueError('Rigid cap derivative gate failed before trajectories.')
        for mode in MODES:
            for steps in (50,100,200):
                if sha256(binary)!=provenance['trajectory_binary_sha256'] or any(sha256(f)!=h for f,h in fingerprints.items()):raise ValueError('Candidate/profile changed.')
                folder=output/f'{mode}_{steps}';r=run(folder,source,binary,mode,steps);write_json(folder/'summary.json',r);records.append({k:v for k,v in r.items() if k!='raw'});write_json(output/'partial.json',records);print(mode,steps,r['passed'],flush=True)
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,error_type=type(error).__name__,error=str(error),jacobian=jacobian,completed_records=records));raise
    unchanged=all(sha256(f)==h for f,h in fingerprints.items()) and all(sha256(source/f)==h for f,h in provenance['source_sha256'].items())
    result=dict(passed=unchanged and all(x['passed'] for x in jacobian+records),jacobian=jacobian,records=records,source_unchanged=unchanged,ready_for_native_forward=False,
                scope='Positive water-cap normalized rigid controller only; no zero-pressure/source-mesh/physical validation')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.output);print('Positive nodal cap passed:',r['passed'])
    if not r['passed']:raise SystemExit('Controller gate failed; artifacts retained.')


if __name__=='__main__':main()
