"""Initial generic nonlinear Full derivatives, isolated from any forward solve."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import shutil

from hydrology.a1_scaled_element import render
from hydrology.a1_scaled_water import MU,REACTION_SCALE
from hydrology.a1_element_unsaturated import five_point
from hydrology.a1_nodal_registration import register
from hydrology.column import ROOT
from scripts.a1_water_jacobian import build_harness,read_matrix
from validation.reference_history import sha256,write_json


def study(source,build,registration,output,relative_step=1e-8,wet_dt=.1,reuse_full_source=None):
    import numpy as np
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1' or any(sha256(Path(case['source'])/f)!=h for f,h in case['source_sha256'].items()):raise ValueError('Exact reviewed source registration required.')
    output.mkdir(exist_ok=False);binary,provenance=build_harness(source,build,output);files=[ROOT/f for f in ('hydrology/a1_scaled_element.py','hydrology/a1_scaled_water.py','hydrology/a1_element_applied.py','hydrology/a1_element_unsaturated.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','hydrology/a1_nodal_registration.py','components/a1_reference_soil.json','components/a1_node_cap.json','components/a1_exchange_diagnostic.json','components/a1_element_probe.json')]+[Path(__file__)];provenance.update(profile_sha256={str(f):sha256(f) for f in files},registration_sha256=digest);write_json(output/'provenance.json',provenance);records=[];current='initial'
    try:
        for fit,variant in case['variants'].items():
            nodal=register(case,8,4,fit)
            for label,pressure in [('source',variant['initial_pressure_head_m']),('wet',-.1)]:
                current=f'{fit}_{label}';folder=output/current;folder.mkdir();model,payload,storage=render(folder,source,nodal,variant,pressure,dt=wet_dt if label=='wet' else .1,relative_step=relative_step);j=np.array(payload['spatial_water_jacobian_per_day']);reuse=Path(reuse_full_source).resolve() if reuse_full_source is not None and current=='full_source' else None
                scale=float(np.max(np.abs(j)))
                if reuse is not None:
                    prior=json.loads((reuse/'reference.json').read_text());checks=prior['checks']
                    if payload!=prior['payload'] or not checks['passed']:raise ValueError('Retained physical reference differs.')
                else:
                    finite=np.array(five_point(nodal['geometry'],variant,payload['storage_m3']));reference_error=float(np.max(np.abs(j-finite)))/scale;conservation=max(abs(math.fsum(row[col] for row in j)) for col in range(len(j)))/scale;checks=dict(analytic_fivepoint_relative=reference_error,column_conservation_relative=conservation,passed=reference_error<=2e-6 and conservation<=1e-12)
                write_json(folder/'reference.json',dict(payload=payload,checks=checks))
                if not checks['passed']:raise ValueError('Independent physical reference failed before native probe.')
                n=len(j);caps=list(map(int,nodal['pressure_caps']));size=n+2+len(caps);expected=np.zeros((size,size));expected[:n,:n]=j;tail=storage+[10/MU,10/MU];heads=payload['head_m']+[0.,0.]
                for local,i in enumerate(caps):
                    k=n+2+local;expected[i,k]=REACTION_SCALE/MU;expected[k,k]=REACTION_SCALE/MU;expected[n+1,k]=-2*REACTION_SCALE/MU;tail.append(1.);heads.append(payload['head_m'][i])
                file=folder/'expected_DAE.txt';file.write_text(str(size)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in expected)+'\n'+' '.join(format(v,'.17g') for v in tail)+'\n'+' '.join(format(v,'.17g') for v in heads)+'\n')
                if reuse is not None:
                    old_result=json.loads((reuse/'summary.json').read_text())
                    names=('element_soil_components.json','scaled_water_components.json','expected_DAE.txt','initial.json','physical_soil_expected.txt','nodal_registration.json')
                    if not old_result['passed'] or old_result['native']['relative_step']!=relative_step or model.read_text()!=(reuse/'element_soil.ohq').read_text().replace(str(reuse),str(folder)) or any(sha256(folder/name)!=sha256(reuse/name) for name in names):raise ValueError('Retained initial native inputs differ.')
                    for name in ('matrix.txt','matrix.txt.endpoint','native.log'):shutil.copy2(reuse/name,folder/name)
                    p=subprocess.CompletedProcess([],0);write_json(folder/'retention_proof.json',dict(passed=True,source=str(reuse),source_summary_sha256=sha256(reuse/'summary.json'),source_full_matrix_sha256=sha256(reuse/'matrix.txt'),new_native_probes=0))
                else:
                    with (folder/'native.log').open('w') as log:p=subprocess.run([str(binary),str(source/'resources')+'/',str(folder)+'/',str(model),str(file),str(folder/'matrix.txt'),str(relative_step)],cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
                native=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')));full,dt=read_matrix(folder/'matrix.txt');endpoint,_=read_matrix(folder/'matrix.txt.endpoint');soil=full[:n,:n]-np.eye(n)/dt;epsoil=endpoint[:n,:n]-np.eye(n)/dt;spatial_error=float(np.max(np.abs(soil-j)))/scale;endpoint_error=float(np.max(np.abs(epsoil-j)))/scale;full_spatial=full.copy()
                for i in range(n+2):full_spatial[i,i]-=1/dt
                mask=np.ones((size,size),dtype=bool);mask[:n,:n]=False;boundary_error=float(np.max(np.abs(full_spatial-expected)[mask]));criteria=dict(reference=checks['passed'],native_global=p.returncode==0 and native['passed'],soil_spatial=spatial_error<=2e-6,boundary=boundary_error<=1e-5,rigid_unknowns=native['rigid_unknowns']==12)
                r=dict(case=current,fit=fit,pressure_m=pressure,passed=all(criteria.values()),criteria=criteria,reference_checks=checks,native=native,native_soil_spatial_relative=spatial_error,native_boundary_absolute=boundary_error,endpoint_soil_spatial_relative=endpoint_error,endpoint_passes_spatial_gate=endpoint_error<=2e-6,physical_unknown_count=n,rigid_unknown_count=12,scope='Generic negative-domain initial derivatives only; no trajectory/saturation qualification');records.append(r);write_json(folder/'summary.json',r);write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
                if not r['passed']:raise ValueError('Generic initial derivative gate failed; stop.')
        unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in provenance['profile_sha256'].items()) and all(sha256(source/f)==h for f,h in provenance['source_sha256'].items()) and all(sha256(Path(case['source'])/f)==h for f,h in case['source_sha256'].items());result=dict(passed=unchanged and len(records)==4 and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,generic_spatial_initial_derivatives_qualified=unchanged and all(r['passed'] for r in records),ready_for_native_forward=False,scope='Four initial generic scaled-water source/wet negative-domain matrices, no time or physical/source saturation claim');write_json(output/'summary.json',result);return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--relative-step',type=float,choices=(1e-8,1e-6),default=1e-8);p.add_argument('--wet-dt',type=float,choices=(.1,.0001),default=.1);p.add_argument('--reuse-full-source',type=Path);a=p.parse_args();r=study(a.source,a.build,a.registration,a.output,a.relative_step,a.wet_dt,a.reuse_full_source);print('Generic element derivative gates passed:',r['passed'])
    if not r['passed']:raise SystemExit('Generic derivative gate failed; artifacts retained.')


if __name__=='__main__':main()
