"""Two bounded manufactured mixed-coordinate one-step BE controls."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_material import reference
from hydrology.a1_mixed_pair import render,decimal_root
from hydrology.a1_mixed_pressure_water import MU,HEAD_ORIGIN,HEAD_SCALE
from hydrology.a1_nodal_registration import register
from hydrology.a1_precise_cap_reference import water_increment
from hydrology.column import ROOT,parse_raw
from validation.reference_history import sha256,write_json


def assess(folder,p,dt,conductance,manufactured):
    import numpy as np
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,x in raw['water_0']]
    if len(times)!=2 or abs(times[-1]-dt)>1e-15 or any([t/24 for t,x in rows]!=times for rows in raw.values()) or any(not math.isfinite(x) for rows in raw.values() for t,x in rows):
        raise ValueError('Exactlyone finite synchronized native step required.')
    last=lambda name:raw[name][-1][1]
    volume=[last(f'seed_volume_{i}') for i in range(2)];wc=[last(f'seed_wc_{i}') for i in range(2)]
    old_eta=[volume[i]*wc[i]/last(f'seed_scale_{i}') for i in range(2)]
    old_water=[MU*x for x in old_eta];water=[last(f'water_{i}') for i in range(2)];heads=[last(f'pressure_{i}') for i in range(2)]
    ref=decimal_root(p,volume,old_eta,dt,conductance);write_json(folder/'independent_reference.json',ref)
    dump=np.loadtxt(folder/'accepted_eta_sv0.txt',comments='#')
    if dump.shape!=(4,2) or not np.all(np.isfinite(dump)):raise ValueError('Complete4coordinate accepted-state dump required.')
    eta=dump[:,1];flow=last('physical_flow');headlaw=conductance*(heads[0]-heads[1]);local=[abs(water[i]-old_water[i]+(1 if i==0 else -1)*dt*flow) for i in range(2)]
    rate=[x/dt for x in local];errors=dict(volumetric_water=max(abs(water[i]-ref['water_m3'][i])/volume[i] for i in range(2)),
          point_head_m=max(abs(heads[i]-ref['pressure_m'][i]) for i in range(2)),global_water_m3=abs(math.fsum(water)-math.fsum(old_water)),
          local_water_m3=max(local),rate_BE_m3_day=max(rate),flow_law_m3_day=abs(flow-headlaw),
          retention_water_m3=max(abs(water[i]-last(f'constitutive_{i}')) for i in range(2)),
          retention_volumetric=max(abs(water[i]-last(f'constitutive_{i}'))/volume[i] for i in range(2)),
          forward_K_m_day=max(abs(last(f'Ky_{i}')-reference(heads[i],p)['conductivity_y']) for i in range(2)),
          zero_aux_flow=max(abs(last(f'zero_flow_{i}')) for i in range(2)),
          coordinate_water_m3=max(abs(water[i]-MU*eta[i]) for i in range(2)),
          direct_head_m=max(abs(heads[i]-HEAD_SCALE*(eta[i+2]-HEAD_ORIGIN)) for i in range(2)))
    limits=dict(volumetric_water=1e-11,point_head_m=1e-8,global_water_m3=1e-10,local_water_m3=1e-10,rate_BE_m3_day=1e-8,flow_law_m3_day=1e-8,retention_water_m3=1e-14,retention_volumetric=1e-11,forward_K_m_day=1e-10,zero_aux_flow=0.,coordinate_water_m3=1e-14,direct_head_m=1e-10)
    criteria={k:bool(errors[k]<=value) for k,value in limits.items()}
    details=(folder/'solution_details.txt').read_text();log=(folder/'native.log').read_text();iterations=[line for line in log.splitlines() if line.startswith('ITERLOG ')];nr=[line for line in log.splitlines() if line.startswith('NRLOG ')];vectors=[line for line in log.splitlines() if line.startswith('NRVEC ')]
    settings={}
    for key,value in dict(water_nr_state_tolerance=1e-15,water_jacobian_relative_step=1e-8,initial_time_step=dt,nr_tolerance=1e-12,nr_block_tolerance=1e-12).items():
        match=re.search(r'^\s*'+key+r'\s*:\s*(\S+)',details,re.M);settings[key]=bool(match) and math.isclose(float(match[1]),value,rel_tol=1e-12)
    settings['Full_refresh']=bool(re.search(r'water_jacobian_assembly\s*:\s*Full\b',details) and re.search(r'update_jacobian_every_iteration\s*:\s*Yes\b',details))
    criteria.update(effective_settings=all(settings.values()),positive_coordinates=bool(np.all(eta>0)),seed_scale=all(last(f'seed_scale_{i}')==MU for i in range(2)),
                    one_accepted_trace=len(iterations)==1 and bool(nr) and bool(vectors),completed='completed                          : yes' in details,
                    reference_accuracy=ref['bracket_width_m']<=2e-15 and ref['max_BE_residual_m3_day']<=1e-8)
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,reference=ref,manufactured=manufactured,
                seed_eta=old_eta,seed_water_m3=old_water,native_water_m3=water,native_head_m=heads,native_flow_m3_day=flow,
                accepted_eta=eta.tolist(),settings=settings,last_NRLOG=nr[-1] if nr else None,last_NRVEC=vectors[-1] if vectors else None,
                ITERLOG=iterations,Newton_iterations=len(nr),reference_head_offset_from_manufactured_m=[ref['pressure_m'][i]-manufactured['target_head_m'][i] for i in range(2)],
                native_integrations=1,independent_scalar_roots=1,scope='One closed two-cell mixed BE control; not temporal refinement, a full A1 case or physical validation')


def study(registration,qualified,references,engine_control,output):
    registration,qualified,references,engine_control,output=[Path(f).resolve() for f in (registration,qualified,references,engine_control,output)]
    qp=json.loads((qualified/'provenance.json').read_text());ep=json.loads((engine_control/'provenance.json').read_text());source=Path(qp['source']);binary=Path(ep['binary'])
    if not json.loads((qualified/'summary.json').read_text())['mixed_scalar_static_qualified'] or sha256(registration)!=qp['registration_sha256'] or qp['source_head']!=ep['source_head']:
        raise ValueError('Qualified mixed static/source/registration prerequisites required.')
    fixed={**qp['profile_sha256'],**qp['retained_sha256'],**qp['object_sha256']}
    if any(sha256(f)!=h for f,h in fixed.items()) or sha256(binary)!=ep['binary_sha256'] or any(sha256(source/f)!=h for f,h in qp['tracked_source_sha256'].items()) or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Exact qualified profile/source/console changed.')
    files=set(fixed)|{str(ROOT/f) for f in ('hydrology/a1_mixed_pair.py','scripts/a1_mixed_pair_control.py')};hashes={f:sha256(f) for f in files};retained={str(folder/name):sha256(folder/name) for folder,names in ((qualified,('summary.json','provenance.json')),(references,('summary.json','reference_400/history.json')),(engine_control,('summary.json','provenance.json'))) for name in names}
    output.mkdir(exist_ok=False);provenance=dict(source=str(source),source_head=qp['source_head'],tracked_source_sha256=qp['tracked_source_sha256'],object_sha256=qp['object_sha256'],binary=str(binary),binary_sha256=ep['binary_sha256'],profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration),planned_native_integrations=2,planned_scalar_reference_roots=2)
    write_json(output/'provenance.json',provenance);records=[];current='prepare'
    try:
        case=json.loads(registration.read_text());nodal=register(case,8,4,'full');p=nodal_material(case['variants']['full']);history=json.loads((references/'reference_400/history.json').read_text());dt=history[-1]['time_day']/400
        heads=[history[29]['pressure_m'][35],.005];volumes=[nodal['geometry']['lumped_volume_m3'][35],.2]
        for label,targetA in [('negative_critical',history[30]['pressure_m'][35]),('crossing_positive',history[31]['pressure_m'][35])]:
            current=label;delta=volumes[0]*water_increment(targetA,heads[0],p);targetB=heads[1]-delta/(volumes[1]*p['specific_storage']);conductance=delta/(dt*(targetB-targetA))
            if not delta>0 or not targetB>0 or not conductance>0:raise ValueError('Manufactured closed donor control invalid.')
            manufactured=dict(target_head_m=[targetA,targetB],stable_transferred_water_m3=delta,conductance_m2_day=conductance,initial_head_m=heads,volumes_m3=volumes,dt_day=dt)
            folder=output/label;file=render(folder,source,p,heads,volumes,dt,conductance);write_json(folder/'manufactured.json',manufactured)
            if any(sha256(f)!=h for f,h in {**hashes,**retained}.items()) or sha256(binary)!=ep['binary_sha256']:raise ValueError('Inputs changed before coupled native step.')
            with (folder/'native.log').open('w') as log:
                process=subprocess.run([str(binary),str(file),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt'),'OHQ_NRLOG':'1','OHQ_NRVEC':'1','OHQ_ITERLOG':'1','OHQ_XDUMP':str(folder/'accepted_eta')},timeout=125)
            if process.returncode:raise ValueError('Coupled native step failed; preserve artifacts.')
            r=assess(folder,p,dt,conductance,manufactured);r['label']=label;write_json(folder/'summary.json',r);records.append(r);write_json(output/'partial.json',records);print(label,r['passed'],flush=True)
            if not r['passed']:raise ValueError('Coupled mixed BE gate failed; stop before next control.')
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**qp['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in qp['tracked_source_sha256'].items()) and sha256(binary)==ep['binary_sha256'] and sha256(registration)==qp['registration_sha256']
        s=dict(passed=unchanged and len(records)==2 and all(r['passed'] for r in records),records=records,inputs_unchanged=unchanged,native_integrations=2,scalar_reference_roots=2,mixed_coupled_one_step_qualified=unchanged and len(records)==2 and all(r['passed'] for r in records),full94_qualified=False,temporal_refinement_qualified=False,physical_validation=False)
        write_json(output/'summary.json',s)
        if not s['passed']:raise ValueError('Coupled control identity/completion gate failed.')
        return s
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','qualified','references','engine-control','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.qualified,a.references,a.engine_control,a.output);print('Coupled mixed controls:',r['passed'])


if __name__=='__main__':main()
