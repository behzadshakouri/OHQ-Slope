"""Matched native100/200 wet controls; retain qualified50 without rerunning it."""
import argparse
import ast
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_nodal_registration import register
from hydrology.a1_wet_residual import AugmentedResidual
from hydrology.a1_shifted_controller import ShiftedResidual, ORIGIN, RELATIVE_STEP
from hydrology.column import ROOT
from scripts.a1_shifted_wet_history import prepare_shifted
from scripts.a1_wet_history import assess
from scripts.a1_wet_time_reference import compare
from validation.reference_history import sha256, write_json


def study(source,build,registration,previous,failed_dir,reference_dir,temporal_dir,history_baseline,output):
    source,build,registration,previous,failed_dir,reference_dir,temporal_dir,history_baseline,output=[Path(p).resolve() for p in (source,build,registration,previous,failed_dir,reference_dir,temporal_dir,history_baseline,output)];case=json.loads(registration.read_text());prior=json.loads((previous/'summary.json').read_text());pp=json.loads((previous/'provenance.json').read_text());tp=json.loads((temporal_dir/'provenance.json').read_text());time_ref=json.loads((temporal_dir/'summary.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text());script=str(ROOT/'scripts/a1_wet_history.py')
    if not prior['passed'] or not time_ref['passed'] or not time_ref['ready_for_matched_native_100_200'] or sha256(registration)!=pp['registration_sha256']:raise ValueError('Qualified50/native/reference prerequisites required.')
    baseline_sha=sha256(history_baseline)
    for provenance in (pp,tp):
        if provenance['profile_sha256'][script]!=baseline_sha:raise ValueError('Exact before-steps audit baseline required.')
        for f,h in provenance['profile_sha256'].items():
            if sha256(history_baseline if f==script else f)!=h:raise ValueError('Qualified profile changed: '+f)
        for key in ('retained_sha256','object_sha256'):
            if any(sha256(f)!=h for f,h in provenance.get(key,{}).items()):raise ValueError('Retained/object bytes changed.')
    if any(sha256(f)!=h for f,h in {**rp['profile_sha256'],**rp['original_source_sha256']}.items()) or any(sha256(source/f)!=h for f,h in pp['tracked_source_sha256'].items()):raise ValueError('Source/reference identity changed.')
    def definition(path,name):return ast.dump(next(node for node in ast.parse(path.read_text()).body if isinstance(node,ast.FunctionDef) and node.name==name),include_attributes=False)
    if definition(history_baseline,'prepare')!=definition(Path(script),'prepare'):raise ValueError('Original physical preparation changed.')
    if subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip() or subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=pp['source_head']:raise ValueError('Clean original candidate required.')
    binary=Path(pp['binary'])
    if sha256(binary)!=pp['binary_sha256']:raise ValueError('Qualified readonly console changed.')
    files=set(pp['profile_sha256'])|set(tp['profile_sha256'])|{str(ROOT/'scripts/a1_native_wet_time.py')};hashes={f:sha256(f) for f in files};retained={str(history_baseline):baseline_sha}
    for folder,names in ((previous,('summary.json','provenance.json','raw_observations.txt','declared_initial.json','solution_details.txt','comparison_partial.json')),(failed_dir,('summary.json','raw_observations.txt','declared_initial.json','solution_details.txt')),(reference_dir,('summary.json','provenance.json','wet_partial.json','wet_scope.json')),(temporal_dir,('summary.json','provenance.json','reference_100/history_partial.json','reference_200/history_partial.json'))):
        retained.update({str(folder/name):sha256(folder/name) for name in names})
    output.mkdir(exist_ok=False)
    with (output/'make_check.log').open('w') as log:subprocess.run(['make','-q'],cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    provenance=dict(source=str(source),source_head=pp['source_head'],tracked_source_sha256=pp['tracked_source_sha256'],object_sha256=pp['object_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),binary=str(binary),binary_sha256=pp['binary_sha256'],audit_evolution=dict(path=script,baseline=str(history_baseline),baseline_sha256=baseline_sha,current_sha256=sha256(script),prepare_AST_identical=True,change='assess steps default50; original criteria/default outputs checked'),planned_native_runs=2,new_compilations=0);write_json(output/'provenance.json',provenance);records=[];current='compatibility'
    try:
        v=case['variants']['full'];nodal=register(case,8,4,'full');duration=json.loads((reference_dir/'wet_scope.json').read_text())['duration_day'];history50=json.loads((reference_dir/'wet_partial.json').read_text());models={1.:AugmentedResidual(nodal,v),ORIGIN:ShiftedResidual(nodal,v)}
        for label,folder,origin,relative in [('passed50',previous,ORIGIN,RELATIVE_STEP),('failed50',failed_dir,1.,1e-6)]:
            target=output/('legacy_'+label);target.mkdir();declared=json.loads((folder/'declared_initial.json').read_text());old=assess(folder,nodal,v,models[origin],declared,duration,history50,reaction_origin=origin,relative_step=relative,audit_output=target);expected=json.loads((folder/'summary.json').read_text())['history']
            if old['passed']!=expected['passed'] or old['errors']!=expected['errors'] or any(old['criteria'].get(k)!=val for k,val in expected['criteria'].items() if k!='inputs_unchanged'):raise ValueError('Default50audit compatibility failed; no new native job.')
            write_json(target/'summary.json',old)
        write_json(output/'audit_compatibility.json',dict(passed=True,passed49_and_failed46_errors_and_criteria_identical=True,prepare_AST_identical=True));groups={50:json.loads((previous/'comparison_partial.json').read_text())[1:]}
        for panels,wall in ((100,150),(200,240)):
            current=str(panels);folder=output/f'native_{panels}';folder.mkdir();file,declared,model=prepare_shifted(folder,source,nodal,v,duration);before=file.read_text().splitlines();after=[]
            for line in before:
                if line.startswith('setvalue;') and 'quantity=initial_time_step,' in line:line=f'setvalue;object=system,quantity=initial_time_step,value={duration/panels:.17g}'
                if line.startswith('setvalue;') and 'quantity=maximum_time_allowed,' in line:line=f'setvalue;object=system,quantity=maximum_time_allowed,value={wall}'
                after.append(line)
            changes=[dict(before=a,after=b) for a,b in zip(before,after) if a!=b]
            if len(changes)!=2 or any(not any('quantity='+key+',' in row['before'] for key in ('initial_time_step','maximum_time_allowed')) for row in changes):raise ValueError('Unexpected physical model change in refinement.')
            file.write_text('\n'.join(after)+'\n');write_json(folder/'grid_execution_override_proof.json',dict(passed=True,changes=changes,numerical_tolerances_unchanged=True,physical_duration_unchanged=True))
            if any(sha256(f)!=h for f,h in {**hashes,**retained,**pp['object_sha256']}.items()) or sha256(binary)!=pp['binary_sha256']:raise ValueError('Inputs changed before native refinement.')
            with (folder/'native.log').open('w') as log:process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},timeout=wall+5)
            if process.returncode:raise ValueError('Native refinement execution failed; preserve logs.')
            cached=json.loads((temporal_dir/f'reference_{panels}/history_partial.json').read_text());r=assess(folder,nodal,v,model,declared,duration,cached,reaction_origin=ORIGIN,relative_step=RELATIVE_STEP,steps=panels);r.update(panels=panels,execution_wall_budget_seconds=wall);records.append(r);write_json(folder/'summary.json',r);write_json(output/'partial.json',records);print(panels,r['passed'],flush=True)
            if not r['passed']:raise ValueError('Matched native refinement numerical gate failed; stop before next job.')
            groups[panels]=json.loads((folder/'comparison_partial.json').read_text())[1:]
        def physical(rows):return [dict(time_day=r['time_day'],water_m3=r['native_water_m3'],pressure_m=r['native_pressure_m']) for r in rows]
        coarse=compare(physical(groups[50]),physical(groups[100]),nodal['geometry']);fine=compare(physical(groups[100]),physical(groups[200]),nodal['geometry']);ratio=coarse['volumetric_water']/fine['volumetric_water'];reference_ratio=time_ref['temporal']['water_self_convergence_ratio'];temporal=dict(coarse_50_100=coarse,fine_100_200=fine,water_self_convergence_ratio=ratio,reference_water_ratio=reference_ratio,water_ratio_relative_difference=abs(ratio-reference_ratio)/reference_ratio,head_self_convergence_ratio=coarse['head_m']/fine['head_m'],water_first_order_gate=ratio>=1.6,reference_ratio_match=abs(ratio-reference_ratio)/reference_ratio<=1e-3,provisional_head_1mm_gate=fine['head_m']<=1e-3)
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**pp['object_sha256'],**rp['original_source_sha256']}.items()) and all(sha256(source/f)==h for f,h in pp['tracked_source_sha256'].items()) and sha256(binary)==pp['binary_sha256'] and sha256(registration)==provenance['registration_sha256'];passed=unchanged and all(r['passed'] for r in records) and temporal['water_first_order_gate'] and temporal['reference_ratio_match'];result=dict(passed=passed,records=records,temporal=temporal,inputs_unchanged=unchanged,native_runs=2,reused_native_histories=1,new_reference_integrations=0,new_compilations=0,matched_native_full_fit_50_100_200_qualified=passed,pressure_time_resolution_qualified=passed and temporal['provisional_head_1mm_gate'],full_temporal_convergence_qualified=False,physical_validation=False,scope='Matched full-fit synthetic wet-start native100/200 and retained50; pressure1mm criterion separate');write_json(output/'summary.json',result)
        if not passed:raise ValueError('Native temporal water/identity gate failed; preserve evidence.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','build','registration','previous','failed-dir','reference-dir','temporal-dir','history-baseline','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.previous,a.failed_dir,a.reference_dir,a.temporal_dir,a.history_baseline,a.output);print('Matched native wet temporal controls passed:',r['passed'])


if __name__=='__main__':main()
