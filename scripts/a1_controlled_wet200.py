"""One isolated-candidate200-step retry with explicit tighter water stopping."""
import argparse
from datetime import datetime,timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess

from hydrology.a1_nodal_registration import register
from hydrology.a1_shifted_controller import ShiftedResidual,ORIGIN,RELATIVE_STEP
from hydrology.column import ROOT,parse_raw
from scripts.a1_wet_history import assess
from scripts.a1_wet_time_reference import compare
from scripts.a1_wet_grid_audit import audit as audit_grid
from validation.reference_history import sha256,write_json

TOLERANCE=1e-15
WALL=540


def study(source,build,registration,controls_dir,failed_parent,temporal_dir,coarse_dir,output,verification_nr_upper=None,policy_baseline=None,baseline_source=None):
    source,build,registration,controls_dir,failed_parent,temporal_dir,coarse_dir,output=[Path(p).resolve() for p in (source,build,registration,controls_dir,failed_parent,temporal_dir,coarse_dir,output)];p=json.loads((controls_dir/'provenance.json').read_text());qualified=json.loads((controls_dir/'summary.json').read_text());oldp=json.loads((failed_parent/'provenance.json').read_text());failed=failed_parent/'native_200';fine_ref=temporal_dir/'reference_200/history_partial.json';case=json.loads(registration.read_text())
    if not qualified['passed'] or not qualified['one_step_control_qualified'] or json.loads((failed/'summary.json').read_text())['passed'] or not json.loads((failed_parent/'native_100/summary.json').read_text())['passed'] or not json.loads((coarse_dir/'summary.json').read_text())['passed']:raise ValueError('Qualified controls/retained cases and exact failed200 required.')
    if sha256(registration)!=p['registration_sha256'] or str(source)!=p['source'] or subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=p['source_head'] or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():raise ValueError('Exact clean isolated candidate required.')
    for provenance in (p,oldp):
        if any(sha256(f)!=h for f,h in {**provenance['profile_sha256'],**provenance['retained_sha256'],**provenance['object_sha256']}.items()) or any(sha256(Path(provenance['source'])/f)!=h for f,h in provenance['tracked_source_sha256'].items()):raise ValueError('Candidate/original profile/source/object identity changed.')
    binary=Path(p['binary'])
    if sha256(binary)!=p['binary_sha256']:raise ValueError('Qualified stopping-control console changed.')
    files=set(p['profile_sha256'])|set(oldp['profile_sha256'])|{str(ROOT/'scripts/a1_controlled_wet200.py'),str(ROOT/'scripts/a1_wet_grid_audit.py')};hashes={f:sha256(f) for f in files};retained={str(folder/name):sha256(folder/name) for folder,names in ((controls_dir,('summary.json','provenance.json')),(failed,('summary.json','wet.ohq','wet_components.json','declared_initial.json','raw_observations.txt','comparison_partial.json','solution_details.txt')),(failed_parent,('provenance.json','native_100/summary.json','native_100/comparison_partial.json')),(temporal_dir,('summary.json','provenance.json','reference_200/history_partial.json')),(coarse_dir,('summary.json','comparison_partial.json'))) for name in names}
    if verification_nr_upper is not None:
        if verification_nr_upper!=100 or policy_baseline is None or baseline_source is None:raise ValueError('Explicit upper100 requires exact retained policy/source baseline.')
        policy_baseline=Path(policy_baseline).resolve();baseline_source=Path(baseline_source).resolve();bp=json.loads((policy_baseline/'provenance.json').read_text());key=str(ROOT/'scripts/a1_controlled_wet200.py')
        if sha256(baseline_source)!=bp['profile_sha256'][key]:raise ValueError('Before-policy source does not match executed baseline.')
        for f,h in bp['profile_sha256'].items():
            if sha256(baseline_source if f==key else f)!=h:raise ValueError('Executed baseline profile changed.')
        if any(sha256(f)!=h for f,h in {**bp['retained_sha256'],**bp['object_sha256']}.items()):raise ValueError('Baseline retained/object bytes changed.')
        retained[str(baseline_source)]=sha256(baseline_source)
        retained.update({str(policy_baseline/name):sha256(policy_baseline/name) for name in ('provenance.json','failure.json','wet.ohq','wet_components.json','raw_observations.txt','native.log','solution_details.txt')})
    output.mkdir(exist_ok=False)
    with (output/'make_check.log').open('w') as log:subprocess.run(['make','-q'],cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    provenance=dict(source=str(source),source_head=p['source_head'],tracked_source_sha256=p['tracked_source_sha256'],object_sha256=p['object_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),binary=str(binary),binary_sha256=p['binary_sha256'],old_candidate_provenance=str(failed_parent/'provenance.json'),numerical_water_state_tolerance=TOLERANCE,engine_wall_seconds=WALL,verification_nr_upper=verification_nr_upper,hard_NR_iteration_limit_unchanged=100,planned_native_runs=1);write_json(output/'provenance.json',provenance);current='prepare'
    try:
        original=(failed/'wet.ohq').read_text()
        if 'quantity=water_nr_state_tolerance,' in original:raise ValueError('Original failed200 unexpectedly already has new control.')
        text=original.replace(str(failed),str(output)).replace(str(Path(oldp['source'])),str(source));lines=text.splitlines();modified=[]
        for line in lines:
            if line.startswith('setvalue;') and 'quantity=maximum_time_allowed,' in line:line=f'setvalue;object=system,quantity=maximum_time_allowed,value={WALL}'
            modified.append(line)
        if sum(a!=b for a,b in zip(lines,modified))!=1:raise ValueError('Execution-only model override differs.')
        base='\n'.join(modified)+'\n';file=output/'wet.ohq';file.write_text(base+f'setvalue;object=system,quantity=water_nr_state_tolerance,value={TOLERANCE:.17g}\n');shutil.copy2(failed/'wet_components.json',output/'wet_components.json');shutil.copy2(failed/'declared_initial.json',output/'declared_initial.json')
        if verification_nr_upper is not None:
            expected=(policy_baseline/'wet.ohq').read_text().replace(str(policy_baseline),str(output))
            if file.read_text()!=expected or sha256(output/'wet_components.json')!=sha256(policy_baseline/'wet_components.json'):raise ValueError('Default model does not reproduce retained54 input exactly.')
            file.write_text(file.read_text()+f'setvalue;object=system,quantity=nr_niteration_upper,value={verification_nr_upper}\n')
            write_json(output/'verification_policy_proof.json',dict(passed=True,baseline=str(policy_baseline),only_new_quantity='nr_niteration_upper=100',hard_NR_iteration_limit_unchanged=100,convergence_and_physical_tolerances_unchanged=True))
        back=base.replace(str(output),str(failed)).replace(str(source),str(Path(oldp['source']))).replace(f'quantity=maximum_time_allowed,value={WALL}', 'quantity=maximum_time_allowed,value=240')
        if back!=original or sha256(output/'wet_components.json')!=sha256(failed/'wet_components.json'):raise ValueError('Physical input equivalence failed.')
        write_json(output/'physical_input_proof.json',dict(passed=True,only_changes=['resource/output paths','execution wall240->540','explicit water_nr_state_tolerance1e-15'],physical_components_identical=True,old_failed_model_sha256=sha256(failed/'wet.ohq')))
        if any(sha256(f)!=h for f,h in {**hashes,**retained,**p['object_sha256']}.items()) or sha256(binary)!=p['binary_sha256']:raise ValueError('Inputs changed before controlled retry.')
        current='native_controlled200';write_json(output/'Run_state.json',dict(status='running',pid=os.getpid(),started_utc=datetime.now(timezone.utc).isoformat(),native_runs_started=1,max_process_seconds=WALL+5,source_head=p['source_head']))
        with (output/'native.log').open('w') as log:process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=output,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(output/'raw_observations.txt'),'OHQ_NRLOG':'1','OHQ_NRVEC':'1',**({'OHQ_ITERLOG':'1'} if verification_nr_upper is not None else {})},timeout=WALL+5)
        if process.returncode:raise ValueError('Controlled200 execution failed; preserve NR diagnostics.')
        grid=None
        if verification_nr_upper is not None:
            grid=audit_grid(output,200,output/'grid_review.json')
            if not grid['expected_uniform_grid_passed']:raise ValueError('Explicit verification policy did not retain uniform200 grid; stop.')
        current='audit';v=case['variants']['full'];nodal=register(case,8,4,'full');model=ShiftedResidual(nodal,v);reference=json.loads(fine_ref.read_text());duration=reference[-1]['time_day'];declared=json.loads((output/'declared_initial.json').read_text());r=assess(output,nodal,v,model,declared,duration,reference,reaction_origin=ORIGIN,relative_step=RELATIVE_STEP,steps=200);details=(output/'solution_details.txt').read_text();setting=re.search(r'water_nr_state_tolerance\s*:\s*(\S+)',details);r['criteria']['effective_water_control']=bool(setting) and math.isclose(float(setting[1]),TOLERANCE,rel_tol=1e-12);
        if grid is not None:r['criteria']['verification_cost_policy_observed']=grid['expected_uniform_grid_passed'] and 40<grid['max_Newton_iterations']<=100
        r['passed']=all(r['criteria'].values());write_json(output/'numerical_review.json',r)
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**p['object_sha256'],**oldp['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in p['tracked_source_sha256'].items()) and all(sha256(Path(oldp['source'])/f)==h for f,h in oldp['tracked_source_sha256'].items()) and sha256(binary)==p['binary_sha256'] and sha256(registration)==provenance['registration_sha256'];r['criteria']['inputs_unchanged']=unchanged;r['passed']=all(r['criteria'].values());result=dict(passed=r['passed'],history=r,native_runs=1,new_reference_integrations=0,new_compilations=0,controlled200_qualified=r['passed'],verification_nr_upper=verification_nr_upper,grid_review=grid,physical_validation=False,full_temporal_convergence_qualified=False,original_failed200_preserved=True,scope='One explicit tighter-water-stop200retry; physical acceptance unchanged')
        if r['passed']:
            def native(folder):return [dict(time_day=row['time_day'],water_m3=row['native_water_m3'],pressure_m=row['native_pressure_m']) for row in json.loads((folder/'comparison_partial.json').read_text())[1:]]
            coarse=compare(native(coarse_dir),native(failed_parent/'native_100'),nodal['geometry']);fine=compare(native(failed_parent/'native_100'),native(output),nodal['geometry']);ratio=coarse['volumetric_water']/fine['volumetric_water'];reference_ratio=json.loads((temporal_dir/'summary.json').read_text())['temporal']['water_self_convergence_ratio'];result['mixed_settings_temporal']=dict(coarse_50_100=coarse,fine_100_200=fine,water_ratio=ratio,reference_water_ratio=reference_ratio,water_ratio_relative_error=abs(ratio-reference_ratio)/reference_ratio,water_self_convergence_gate=ratio>=1.6,reference_ratio_match=abs(ratio-reference_ratio)/reference_ratio<=1e-3,head_ratio=coarse['head_m']/fine['head_m'],provisional_head_1mm_gate=fine['head_m']<=1e-3,solver_versions_and_state_stop={50:dict(candidate=oldp['source_head'],state_stop=1e-10),100:dict(candidate=oldp['source_head'],state_stop=1e-10),200:dict(candidate=p['source_head'],state_stop=TOLERANCE)},uniform_configuration_qualified=False,scope='Qualified matched-BE grids with explicitly mixed numerical stopping controls; not a homogeneous-engine convergence proof')
        write_json(output/'summary.json',result);write_json(output/'Run_state.json',dict(status='completed',passed=result['passed'],finished_utc=datetime.now(timezone.utc).isoformat(),native_runs=1))
        if not result['passed']:raise ValueError('Controlled200 physical/numerical gate failed; stop before further work.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));write_json(output/'Run_state.json',dict(status='failed',finished_utc=datetime.now(timezone.utc).isoformat(),case=current,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','build','registration','controls-dir','failed-parent','temporal-dir','coarse-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--verification-nr-upper',type=int,choices=(100,));p.add_argument('--policy-baseline',type=Path);p.add_argument('--baseline-source',type=Path)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.controls_dir,a.failed_parent,a.temporal_dir,a.coarse_dir,a.output,a.verification_nr_upper,a.policy_baseline,a.baseline_source);print('Controlled wet200 retry passed:',r['passed'])


if __name__=='__main__':main()
