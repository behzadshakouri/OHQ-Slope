"""One shifted JSON wet-history retry with unchanged physical accuracy gates."""
import argparse
import ast
import json
import os
from pathlib import Path
import subprocess

from hydrology.a1_nodal_registration import register
from hydrology.a1_shifted_controller import ShiftedResidual, ORIGIN, RELATIVE_STEP, shift_template
from hydrology.a1_wet_residual import AugmentedResidual
from hydrology.column import ROOT
from scripts.a1_element_nonlinear import candidate
from scripts.a1_wet_history import prepare, assess
from validation.reference_history import sha256, write_json


def prepare_shifted(folder,source,nodal,variant,duration):
    file,declared,_=prepare(folder,source,nodal,variant,duration);template=folder/'wet_components.json';before=json.loads(template.read_text());write_json(template,shift_template(before));write_json(folder/'shifted_template_reuse_proof.json',dict(passed=True,baseline_components=before,changes='Only rigid reaction origin/default/expression; physical components and observation quantities identical'))
    lines=[]
    for line in file.read_text().splitlines():
        if line.startswith('create block;type=A1 Scaled Reaction Controller,'):
            fields=dict(v.split('=',1) for v in line.split(';',1)[1].split(','));fields['reaction_origin']=format(ORIGIN,'.17g');fields['initial_coordinate']=format(ORIGIN,'.17g');line='create block;'+','.join(f'{k}={v}' for k,v in fields.items())
        if line.startswith('setvalue;') and 'quantity=water_jacobian_relative_step,' in line:line=f'setvalue;object=system,quantity=water_jacobian_relative_step,value={RELATIVE_STEP:.17g}'
        lines.append(line)
    file.write_text('\n'.join(lines)+'\n')
    for name in declared:
        if name.startswith('coordinate_'):declared[name]=ORIGIN
    write_json(folder/'declared_initial.json',declared);return file,declared,ShiftedResidual(nodal,variant)


def study(source,build,registration,previous,failed_dir,reference_dir,history_baseline,output):
    source,build,registration,previous,failed_dir,reference_dir,history_baseline,output=[Path(p).resolve() for p in (source,build,registration,previous,failed_dir,reference_dir,history_baseline,output)];case=json.loads(registration.read_text());pp=json.loads((previous/'provenance.json').read_text());qualified=json.loads((previous/'summary.json').read_text());failed=json.loads((failed_dir/'summary.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text());history_file=str(ROOT/'scripts/a1_wet_history.py')
    if not qualified['passed'] or not qualified['shifted_static_profile_qualified'] or failed['passed'] or sha256(registration)!=pp['registration_sha256']:raise ValueError('Qualified shifted statics and original failure required.')
    if sha256(history_baseline)!=pp['profile_sha256'][history_file]:raise ValueError('Exact before-history-audit source required.')
    for f,h in pp['profile_sha256'].items():
        if sha256(history_baseline if f==history_file else f)!=h:raise ValueError('Qualified profile changed: '+f)
    for key in ('retained_sha256','object_sha256'):
        if any(sha256(f)!=h for f,h in pp[key].items()):raise ValueError('Qualified retained/object bytes changed.')
    if any(sha256(f)!=h for f,h in {**rp['profile_sha256'],**rp['original_source_sha256']}.items()) or any(sha256(source/f)!=h for f,h in pp['tracked_source_sha256'].items()):raise ValueError('Reference/engine source changed.')
    def definition(path,name):return ast.dump(next(node for node in ast.parse(path.read_text()).body if isinstance(node,ast.FunctionDef) and node.name==name),include_attributes=False)
    if definition(history_baseline,'prepare')!=definition(Path(history_file),'prepare'):raise ValueError('Original prepare changed during audit parameterization.')
    output.mkdir(exist_ok=False);binary,provenance=candidate(source,build,output);files=set(pp['profile_sha256'])|{str(ROOT/'scripts/a1_shifted_wet_history.py')};hashes={f:sha256(f) for f in files};retained={**pp['retained_sha256'],str(history_baseline):sha256(history_baseline)};retained.update({str(folder/name):sha256(folder/name) for folder,names in ((previous,('summary.json','provenance.json')),(failed_dir,('summary.json','provenance.json','raw_observations.txt','declared_initial.json','solution_details.txt')),(reference_dir,('summary.json','provenance.json','wet_partial.json','wet_scope.json'))) for name in names});provenance.update(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),audit_evolution=dict(path=history_file,baseline=str(history_baseline),baseline_sha256=sha256(history_baseline),current_sha256=sha256(history_file),prepare_AST_identical=True,change='assess optional origin/FD/output; original physical gates unchanged'));write_json(output/'provenance.json',provenance);current='compatibility'
    try:
        v=case['variants']['full'];nodal=register(case,8,4,'full');duration=json.loads((reference_dir/'wet_scope.json').read_text())['duration_day'];history=json.loads((reference_dir/'wet_partial.json').read_text());legacy=output/'legacy_failed_review';legacy.mkdir();declared=json.loads((failed_dir/'declared_initial.json').read_text());old=assess(failed_dir,nodal,v,AugmentedResidual(nodal,v),declared,duration,history,audit_output=legacy);expected=failed['history']
        if old['passed'] or old['errors']!=expected['errors'] or any(old['criteria'].get(k)!=value for k,value in expected['criteria'].items() if k!='inputs_unchanged'):raise ValueError('Default history audit did not reproduce original failure exactly; no native job.')
        write_json(legacy/'summary.json',old);write_json(output/'audit_compatibility.json',dict(passed=True,errors_identical=True,criteria_identical=True,prepare_AST_identical=True,source= str(failed_dir)))
        file,declared,model=prepare_shifted(output,source,nodal,v,duration);current='native_retry'
        if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()) or sha256(binary)!=provenance['binary_sha256']:raise ValueError('Inputs changed before retry.')
        with (output/'native.log').open('w') as log:process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=output,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(output/'raw_observations.txt')},timeout=125)
        if process.returncode:raise ValueError('Shifted native wet history failed execution; preserve logs.')
        current='audit';r=assess(output,nodal,v,model,declared,duration,history,reaction_origin=ORIGIN,relative_step=RELATIVE_STEP);write_json(output/'numerical_review.json',r);unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**provenance['object_sha256'],**rp['original_source_sha256']}.items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and sha256(binary)==provenance['binary_sha256'] and sha256(registration)==provenance['registration_sha256'];r['criteria']['inputs_unchanged']=unchanged;r['passed']=all(r['criteria'].values());result=dict(passed=r['passed'],history=r,native_runs=1,new_reference_integrations=0,legacy_failed_audit_compatibility=True,origin=ORIGIN,relative_step=RELATIVE_STEP,synthetic_wet_start_discrete_history_qualified=r['passed'],time_refinement_qualified=False,physical_validation=False,original_failed_history_preserved=True,scope='One shifted-profile50step retry of synthetic wet start, no temporal refinement/full-duration/source-initial/physical validation');write_json(output/'summary.json',result)
        if not result['passed']:raise ValueError('Shifted native history numerical gate failed; stop before refinement.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','build','registration','previous','failed-dir','reference-dir','history-baseline','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.previous,a.failed_dir,a.reference_dir,a.history_baseline,a.output);print('Shifted native wet history passed:',r['passed'])


if __name__=='__main__':main()
