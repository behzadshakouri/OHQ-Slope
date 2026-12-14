"""Offline candidate-engine replay. Never changes the production pin or runner.

Requires an explicit candidate binary/source and a NEW output folder. Copies the
archived native inputs, records all changes and source/binary hashes, runs at the
original 125-second process cap and audits using the existing rainfall ledger.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from hydrology.column import ROOT, parse_raw
from hydrology.polygon_rainfall import audit_rainfall, render_rainfall
from validation.polygon_stress import stress_summary


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def replay(archive, output, source, binary, name, assembly='Full', relative_step='1e-7', method=None, verify=False, reuse=False, details=False):
    original=archive/(name+'_files')
    folder=output/name;folder.mkdir()
    inputs=['polygon_rainfall.ohq','polygon_sealed_components.json','rainfall.csv']
    config=json.loads((archive/'Inputs'/(name+'.json')).read_text())
    nx,nz=map(int,name.rsplit('_',2)[1].split('x'))
    config['spec']['solver_step_h']=int(name.rsplit('_',1)[1][:-1])/3600
    model,mesh,roles,initial,spec=render_rainfall(folder,config['polygon_m'],nx,nz,spec=config['spec'],total_head_m=config.get('total_head_m'))
    text=model.read_text()
    archived=(original/'polygon_rainfall.ohq').read_text().replace(str(original),str(folder))
    if text!=archived or digest(folder/'polygon_sealed_components.json')!=digest(original/'polygon_sealed_components.json') or digest(folder/'rainfall.csv')!=digest(original/'rainfall.csv'):
        raise ValueError('Generated model differs from archived input; replay refused')
    text=text.replace(str(ROOT/'OpenHydroQual/resources'),str(source/'resources'))
    pattern=None
    if assembly=='Colored':
        from hydrology.polygon_sparsity import write_polygon_pattern
        # Guard the exact regenerated model before appending candidate settings.
        model.write_text(text)
        pattern=write_polygon_pattern(model,folder/'water_pattern.txt')
        text+='\nsetvalue;object=system,quantity=water_jacobian_pattern,value='+str(folder/'water_pattern.txt')+'\n'
        (folder/'pattern.json').write_text(json.dumps(pattern,indent=2)+'\n')
    text+='\nsetvalue;object=system,quantity=water_jacobian_assembly,value='+assembly+'\n'
    if verify:text+='setvalue;object=system,quantity=verify_jacobian,value=1\n'
    text+='setvalue;object=system,quantity=water_jacobian_relative_step,value='+relative_step+'\n'
    if details:text+='setvalue;object=system,quantity=write_solution_details,value=Yes\n'
    if reuse:text+='setvalue;object=system,quantity=update_jacobian_every_iteration,value=No\n'
    if method:text+='setvalue;object=system,quantity=jacobian_method,value='+method+'\n'
    model.write_text(text)
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')}
    result={'case':name,'assembly':assembly,'relative_step':relative_step,'method':method,
            'refresh_every_iteration':not reuse,'binary_sha256':digest(binary),'input_sha256':{f:digest(folder/f) for f in inputs},
            'original_input_sha256':{f:digest(original/f) for f in inputs}}
    started=time.monotonic()
    with (folder/'ohq.log').open('w') as log:
        try:
            process=subprocess.run([str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet'],
                                   cwd=folder,stdout=log,stderr=subprocess.STDOUT,env=env,timeout=125)
            result['exit_code']=process.returncode
        except subprocess.TimeoutExpired:result['exit_code']=None;result['process_cap_exceeded']=True
    if pattern:result.update(pattern_sha256=digest(folder/'water_pattern.txt'),groups=len(pattern['groups']),unknowns=len(pattern['rows']),verified_against_full=verify)
    result['elapsed_seconds']=time.monotonic()-started
    result['state']='failed'
    if result['exit_code']==0:
        try:
            raw=parse_raw(folder/'raw_observations.txt')
            audit=audit_rainfall(raw,mesh,spec,roles,initial,total_head_m=config.get('total_head_m'),model=model)
            trajectory=audit
            (folder/'trajectory.json').write_text(json.dumps(trajectory,indent=2)+'\n')
            result.update(state='completed',audit={k:audit[k] for k in ['passed','errors','criteria','internal_limiter']},stress=stress_summary(trajectory))
        except (ValueError,KeyError,TypeError) as error:result['error']=str(error)
    (folder/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ['archive','output','source','binary']:p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--case',action='append',required=True)
    p.add_argument('--assembly',choices=['Full','Endpoint','Colored'],default='Full')
    p.add_argument('--reuse-jacobian',action='store_true',help='Use the native modified-Newton refresh schedule; separate from exact-refresh replays')
    p.add_argument('--details',action='store_true',help='Write native effective settings, events and cost profile')
    p.add_argument('--verify',action='store_true',help='Compare every Colored matrix against Full (slow)')
    p.add_argument('--relative-step',default='1e-7')
    p.add_argument('--method',choices=['Direct','Sparse','Inverse Jacobian'])
    a=p.parse_args();a.output=a.output.resolve();a.source=a.source.resolve();a.binary=a.binary.resolve()
    a.output.mkdir(parents=True,exist_ok=False)
    provenance={'scope':'Isolated candidate engine; not production or physical validation',
        'source':str(a.source),'binary':str(a.binary),'binary_sha256':digest(a.binary),
        'source_head':subprocess.check_output(['git','-C',str(a.source),'rev-parse','HEAD'],text=True).strip(),
        'source_diff':subprocess.check_output(['git','-C',str(a.source),'diff','HEAD'],text=True),
        'tracked_source_sha256':{str(f):digest(a.source/f) for f in ['aquifolium/src/System.cpp','aquifolium/include/System.h','resources/settings.json']}}
    (a.output/'provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    results=[]
    for case in a.case:
        if digest(a.binary)!=provenance['binary_sha256'] or any(digest(a.source/f)!=sha for f,sha in provenance['tracked_source_sha256'].items()):
            raise ValueError('Candidate binary/source changed during the batch; replay refused')
        result=replay(a.archive,a.output,a.source,a.binary,case,a.assembly,a.relative_step,a.method,a.verify,a.reuse_jacobian,a.details)
        results.append(result);print(json.dumps(result),flush=True)
        (a.output/'results.json').write_text(json.dumps(results,indent=2)+'\n')

if __name__=='__main__':main()
