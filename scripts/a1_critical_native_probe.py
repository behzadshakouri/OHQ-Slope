"""One static native critical-state probe, preserving original audit gates."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_nodal_registration import register
from hydrology.a1_shifted_controller import ShiftedResidual, RELATIVE_STEP, render
from hydrology.column import ROOT
from hydrology.a1_wet_probe_audit import audit
from scripts.a1_wet_native_probe import compile_probe
from validation.reference_history import sha256, write_json


def study(build, registration, failed_dir, references, diagnostic, output):
    build, registration, failed_dir, references, diagnostic, output = [Path(f).resolve() for f in
                                                                    (build, registration, failed_dir, references, diagnostic, output)]
    fp = json.loads((failed_dir/'provenance.json').read_text())
    dp = json.loads((diagnostic/'provenance.json').read_text())
    source = Path(fp['source'])
    if not json.loads((diagnostic/'summary.json').read_text())['passed'] or json.loads((failed_dir/'failure.json').read_text())['case'] != '400':
        raise ValueError('Qualified conditioning audit and failed400 are required.')
    fixed = {**fp['profile_sha256'], **fp['retained_sha256'], **fp['object_sha256'],
             **dp['profile_sha256'], **dp['retained_sha256']}
    if any(sha256(f) != h for f,h in fixed.items()) or sha256(registration) != fp['registration_sha256']:
        raise ValueError('Prerequisite profiles/caches changed.')
    if subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip() != fp['source_head'] or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip() or any(sha256(source/f) != h for f,h in fp['tracked_source_sha256'].items()) or sha256(fp['binary']) != fp['binary_sha256']:
        raise ValueError('Exact clean qualified isolated source/binary required.')
    retained = {str(folder/name):sha256(folder/name) for folder,names in
                ((diagnostic,('summary.json','provenance.json','state_31/summary.json')),
                 (references,('summary.json','provenance.json','reference_400/history.json')),
                 (failed_dir,('failure.json','provenance.json','native_400/native.log','native_400/solution_details.txt'))) for name in names}
    files = set(fixed) | {str(ROOT/f) for f in ('scripts/a1_critical_native_probe.py','scripts/native/a1_wet_probe.cpp','scripts/a1_wet_native_probe.py','hydrology/a1_wet_probe_audit.py')}
    hashes = {f:sha256(f) for f in files};output.mkdir(exist_ok=False)
    provenance = dict(source=str(source),source_head=fp['source_head'],tracked_source_sha256=fp['tracked_source_sha256'],
                      object_sha256=fp['object_sha256'],profile_sha256=hashes,retained_sha256=retained,
                      registration_sha256=sha256(registration),original_binary=fp['binary'],
                      original_binary_sha256=fp['binary_sha256'],planned_native_probes=1,planned_native_integrations=0)
    write_json(output/'provenance.json',provenance)
    current='compile'
    try:
        with (output/'make_check.log').open('w') as log:
            subprocess.run(['make','-q'],cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
        binary,commands=compile_probe(build,output)
        provenance.update(probe_binary=str(binary),probe_binary_sha256=sha256(binary),build_commands=commands)
        write_json(output/'provenance.json',provenance)
        case=json.loads(registration.read_text());variant=case['variants']['full'];nodal=register(case,8,4,'full')
        model=ShiftedResidual(nodal,variant);history=json.loads((references/'reference_400/history.json').read_text());row=history[30];dt=history[-1]['time_day']/400
        folder=output/'critical31';folder.mkdir();file=render(folder,source,nodal,variant,row['pressure_m'],row['reaction_m3_day'],dt)
        file.write_text(file.read_text()+'setvalue;object=system,quantity=water_nr_state_tolerance,value=1e-15\n')
        write_json(output/'scope_state.json',dict(cached_reference_state=31,time_day=row['time_day'],dt_day=dt,
                   pressure_m=row['pressure_m'],water_m3=row['water_m3'],reaction_m3_day=row['reaction_m3_day'],
                   static_past_equals_present=True,ledger_initial_water_m3=10,
                   effective_assembly='Full and relative1e-8 forced by unchanged inspected C++ harness',
                   refresh='Requested Yes in input; no Newton iterations in this static probe'))
        if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()):
            raise ValueError('Inputs changed before native static probe.')
        current='native_static'
        with (folder/'native.log').open('w') as log:
            process=subprocess.run([str(binary),str(source/'resources')+'/',str(folder)+'/',str(file),str(folder),str(RELATIVE_STEP)],
                         cwd=folder,stdout=log,stderr=subprocess.STDOUT,
                         env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},timeout=125)
        if process.returncode:
            raise ValueError('Critical static probe failed; preserve samples.')
        current='audit'
        result=audit(folder,folder/'review',model,variant,model.encode(row['water_m3'],row['reaction_m3_day']),row['pressure_m'],dt,relative_step=RELATIVE_STEP)
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**fp['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in fp['tracked_source_sha256'].items()) and sha256(binary)==provenance['probe_binary_sha256'] and sha256(registration)==provenance['registration_sha256']
        result['criteria']['inputs_unchanged']=unchanged;result['passed']=all(result['criteria'].values())
        summary=dict(passed=result['passed'],static_review=result,native_static_probes=1,native_integrations=0,
                     new_reference_integrations=0,inputs_unchanged=unchanged,
                     critical_native_static_qualified=result['passed'],native400_accuracy_qualified=False,
                     native_failure_causality_proven=False,
                     scope='One native static reference-state probe; past=current, not the failed transient iterate or history')
        write_json(output/'summary.json',summary)
        if not result['passed']:
            raise ValueError('Existing critical-state static residual/matrix/band gates failed; no further probe.')
        return summary
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)))
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('build','registration','failed-dir','references','diagnostic','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();result=study(args.build,args.registration,args.failed_dir,args.references,args.diagnostic,args.output)
    print('Critical native static probe:',result['passed'])


if __name__=='__main__':main()
