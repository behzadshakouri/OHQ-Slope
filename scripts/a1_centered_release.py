"""Gated positive spatial release restarts; retained activation seeds only."""
import argparse
from functools import partial
import json
import os
from pathlib import Path
import shutil
import subprocess

from hydrology.a1_centered_release import prepare,render,trial,REACTION_SCALE
from hydrology.a1_centered_cap import MU
from hydrology.a1_coupled_cap import control,BASE
from hydrology.a1_cap_reference import CapReference
from hydrology.a1_nodal_registration import register
from hydrology.column import ROOT
from scripts.a1_water_jacobian import build_harness,read_matrix
from validation.a1_cap_cache import load_cache
from validation.reference_history import sha256,write_json


def study(source,build,registration,research,output):
    import numpy as np
    source,build,registration,research,output=[Path(p).resolve() for p in (source,build,registration,research,output)];case=json.loads(registration.read_text());digest=sha256(registration);output.mkdir(exist_ok=False);harness,provenance=build_harness(source,build,output);console=build/'OpenHydroQual-Console';binary=output/f'candidate_console_{sha256(console)[:12]}';shutil.copy2(console,binary);binary.chmod(binary.stat().st_mode & ~0o222)
    files=[ROOT/f for f in ('hydrology/a1_centered_release.py','hydrology/a1_centered_cap.py','hydrology/a1_coupled_cap.py','hydrology/a1_cap_reference.py','hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','hydrology/a1_nodal_registration.py','components/a1_reference_soil.json','components/a1_node_cap.json','components/a1_exchange_diagnostic.json','components/a1_element_probe.json','validation/a1_cap_cache.py')]+[Path(__file__)]
    provenance.update(profile_sha256={str(f):sha256(f) for f in files},registration_sha256=digest,trajectory_binary_sha256=sha256(binary));write_json(output/'provenance.json',provenance);records=[];matrices=[];refinement=[];seeds=[];current='seeds'
    try:
        for fit,variant in case['variants'].items():
            seed_file=research/'Progress'/('36_A1_Centered_Water_Controls_2026-12-21/native/full_200/state_final.json' if fit=='full' else '37_A1_Centered_Activation_Completion_2026-12-21/native/split_200/state_final.json');nodal,seed=prepare(register(case,8,4,fit),variant,seed_file);seed['auxiliary_ledgers_reinitialized']=True;seeds.append(seed);write_json(output/'seeds.json',seeds);assembled,duration,caps=control(nodal,variant);initial=np.array(seed['initial_head_m'])-BASE;n=len(initial);current=fit+' initial matrix';folder=output/(fit+'_matrix');folder.mkdir();model,declared,*_=render(folder,source,nodal,variant,200,initial_heads=seed['initial_head_m'],seed_sha256=seed['seed_sha256'],balanced_constraint=True,scaled_ledgers=True,constraint_steps=100,jacobian_relative_step=1e-8)
            centers=json.loads((folder/'centered_scope.json').read_text());tied={int(name[3:]) for name,value in centers['cap_coordinates'].items() if abs(value-1)<=1e-12};size=n+2+len(caps);a=np.zeros((size,size));a[:n,:n]=np.array(assembled['stiffness_m2_day'])/np.array(assembled['capacity_m2'])[None,:];stock=[declared[f'state_Node{i}'] for i in range(n)]+[declared['state_Rain'],declared['state_Collector']];heads=seed['initial_head_m']+[0.,0.];tau=100*duration/200
            for local,i in enumerate(caps):
                j=n+2+local;stock.append(1.);heads.append(seed['initial_head_m'][i]);a[i,j]=REACTION_SCALE/MU
                if i in tied:a[j,i]=-.5/tau;a[j,j]=.5*REACTION_SCALE/MU;a[n+1,i]=.5/tau;a[n+1,j]=-1.5*REACTION_SCALE/MU
                else:a[j,j]=REACTION_SCALE/MU;a[n+1,j]=-2*REACTION_SCALE/MU
            expected=folder/'expected_DAE.txt';expected.write_text(str(size)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in a)+'\n'+' '.join(format(v,'.17g') for v in stock)+'\n'+' '.join(format(v,'.17g') for v in heads)+'\n')
            with (folder/'native.log').open('w') as log:p=subprocess.run([str(harness),str(source/'resources')+'/',str(folder)+'/',str(model),str(expected),str(folder/'matrix.txt'),'1e-8'],cwd=folder,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
            native=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')));matrix,dt=read_matrix(folder/'matrix.txt');condition=float(np.linalg.cond(matrix,np.inf));review=dict(fit=fit,passed=p.returncode==0 and native['passed'] and native['rigid_unknowns']==12 and condition<=1e14,native=native,tied_cap_nodes=sorted(tied),condition_inf=condition,generalized_derivative='Central half-gap/half-E at exact min ties');matrices.append(review);write_json(folder/'summary.json',review)
            if not review['passed']:raise ValueError('Release initial matrix gate failed; stop histories.')
            current=fit+' references';coarse=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,2048);fine=CapReference(assembled['stiffness_m2_day'],assembled['capacity_m2'],nodal['rain_total_m3_day'],caps,initial,duration,4096);cache=output/f'reference_{fit}.npz';np.savez_compressed(cache,time_coarse_days=np.arange(2049)*coarse.dt,head_increment_coarse_m=np.array(coarse.values),reaction_coarse_m3_day=np.array(coarse.reactions),time_fine_days=np.arange(4097)*fine.dt,head_increment_fine_m=np.array(fine.values),reaction_fine_m3_day=np.array(fine.reactions));cache_sha=sha256(cache);refs=[];cache_reviews=[]
            for panels in (2048,4096):
                ref,review=load_cache(cache,cache_sha,assembled,nodal['rain_total_m3_day'],caps,initial,duration,panels);refs.append(ref);cache_reviews.append(review)
            write_json(output/f'cache_review_{fit}.json',cache_reviews);group=[]
            for steps in (50,100,200):
                current=f'{fit}_{steps}'
                if any(sha256(f)!=h for f,h in provenance['profile_sha256'].items()) or sha256(binary)!=provenance['trajectory_binary_sha256']:raise ValueError('Profile/binary changed during release study.')
                r=trial(output/current,source,binary,nodal,variant,steps,*refs,seed);write_json(output/current/'summary.json',r);row=dict(fit=fit,**r);records.append(row);group.append(row);write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
                if not r['passed']:raise ValueError('Original release trajectory gate failed; stop.')
            errors=[r['errors']['fine_reference_head_m'] for r in group];ratios=[errors[i]/errors[i+1] for i in (0,1)];criteria=dict(finest_reference=errors[-1]<=1e-4,time_order=all(v>=1.5 for v in ratios),requested_steps=[r['actual_steps'] for r in group]==[50,100,200]);refinement.append(dict(fit=fit,passed=all(criteria.values()),criteria=criteria,errors_m=errors,ratios=ratios))
            if not refinement[-1]['passed']:raise ValueError('Release time-refinement gate failed.')
        unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in provenance['profile_sha256'].items()) and all(sha256(source/f)==h for f,h in provenance['source_sha256'].items()) and all(sha256(Path(case['source'])/f)==h for f,h in case['source_sha256'].items()) and all(sha256(seed['seed'])==seed['seed_sha256'] for seed in seeds);passed=unchanged and len(records)==6 and all(r['passed'] for r in records+matrices+refinement);result=dict(passed=passed,records=records,matrices=matrices,refinement=refinement,seeds=seeds,source_unchanged=unchanged,positive_coupled_release_qualified=passed,source_saturation_qualified=False,ready_for_native_forward=False,scope='Synthetic positive withdrawal release restart; physical Soil seed continuous, auxiliary ledgers reset, not actual rainfall/physical validation');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records,matrices=matrices,seeds=seeds,refinement=refinement));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','research','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.research,a.output);print('Coupled release passed:',r['passed'])
    if not r['passed']:raise SystemExit('Release gate failed; artifacts retained.')


if __name__=='__main__':main()
