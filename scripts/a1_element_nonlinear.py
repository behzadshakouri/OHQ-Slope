"""Bounded explicit Full-candidate nonlinear Soil/element trajectories."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from hydrology.a1_elements import mesh
from hydrology.a1_element_nonlinear import WaterReference,control,trial
from hydrology.column import ROOT
from scripts.a1_water_jacobian import SOURCE_HEAD,object_names
from validation.reference_history import sha256,write_json


def candidate(source,build,output):
    if subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=SOURCE_HEAD or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():raise ValueError('Require clean reviewed isolated candidate.')
    if subprocess.check_output(['git','-C',str(source/'jsoncpp'),'rev-parse','HEAD'],text=True).strip()!='ca98c98457b1163cca1f7d8db62827c115fec6d1':raise ValueError('Candidate jsoncpp differs.')
    with (output/'make_check.log').open('w') as log:subprocess.run(['make','-q'],cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    console=build/'OpenHydroQual-Console'
    if not os.access(console,os.X_OK):raise ValueError('Candidate console unavailable.')
    digest=sha256(console);binary=output/f'candidate_console_{digest[:12]}';shutil.copy2(console,binary);binary.chmod(binary.stat().st_mode & ~0o222)
    tracked=subprocess.check_output(['git','-C',str(source),'ls-files','-z'],text=True).split('\0');objects=[build/name for name in object_names((build/'Makefile').read_text())]
    return binary,dict(source=str(source),source_head=SOURCE_HEAD,make_verified=True,console_original=str(console),console_sha256=digest,binary=str(binary),binary_sha256=sha256(binary),
                       tracked_source_sha256={f:sha256(source/f) for f in tracked if f and (source/f).is_file()},object_sha256={str(f):sha256(f) for f in objects})


def study(source,build,registration,output):
    import numpy as np
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    inputs={str(Path(case['source'])/f):h for f,h in case['source_sha256'].items()}
    if any(sha256(f)!=h for f,h in inputs.items()):raise ValueError('Registered source changed.')
    files=[ROOT/f for f in ('hydrology/a1_element_nonlinear.py','hydrology/a1_element_unsaturated.py','hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','components/a1_reference_soil.json','components/a1_element_probe.json')]+[Path(__file__)]
    fingerprints={str(f):sha256(f) for f in files};output.mkdir(parents=True,exist_ok=False);binary,provenance=candidate(source,build,output);provenance.update(profile_sha256=fingerprints,registration_sha256=digest,source_inputs_sha256=inputs);write_json(output/'provenance.json',provenance)
    geometry=mesh(8,4,case['source_metadata']);records=[];refinement=[];current='references'
    try:
        for fit,variant in case['variants'].items():
            _,duration=control(geometry,variant);coarse=WaterReference(geometry,variant,duration,2048);fine=WaterReference(geometry,variant,duration,4096)
            np.savez_compressed(output/f'reference_{fit}.npz',time_coarse_days=np.arange(2049)*coarse.dt,water_coarse_m3=np.array(coarse.water),time_fine_days=np.arange(4097)*fine.dt,water_fine_m3=np.array(fine.water))
            group=[]
            for steps in (50,100,200):
                current=f'{fit}_{steps}'
                if sha256(binary)!=provenance['binary_sha256'] or any(sha256(f)!=h for f,h in fingerprints.items()):raise ValueError('Candidate/profile changed mid-study.')
                folder=output/current;r=trial(folder,source,binary,geometry,variant,steps,coarse,fine);write_json(folder/'summary.json',r);row=dict(fit=fit,**{k:v for k,v in r.items() if k!='raw'});records.append(row);group.append(row);write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
            errors=[r['errors']['continuous_pressure_m'] for r in group];ratios=[errors[i]/errors[i+1] for i in (0,1)]
            criteria=dict(finest_continuous=errors[-1]<=5e-4,time_order=all(v>=1.6 for v in ratios),requested_steps=all(r['actual_steps']==r['steps'] for r in group))
            refinement.append(dict(fit=fit,continuous_errors_m=errors,refinement_ratios=ratios,criteria=criteria,passed=all(criteria.values())))
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise
    unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in fingerprints.items()) and all(sha256(f)==h for f,h in inputs.items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and sha256(binary)==provenance['binary_sha256']
    result=dict(passed=unchanged and all(r['passed'] for r in records) and all(r['passed'] for r in refinement),records=records,refinement=refinement,source_unchanged=unchanged,ready_for_native_forward=False,
                scope='Closed nonlinear unsaturated Full-candidate trajectories and water reference; no boundary/saturation/physical validation')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.output);print('Nonlinear element trajectories passed:',r['passed'])
    if not r['passed']:raise SystemExit('Nonlinear implementation/refinement gate failed; artifacts retained.')


if __name__=='__main__':main()
