"""Source-compatible element assessment; keeps stability/extremum gates distinct."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess

from hydrology.a1_elements import mesh,operator
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json

GRIDS=((8,4),(16,8),(24,10))


def audit(geometry,variant,source,fit,physical_area):
    import numpy as np
    assembled=operator(geometry,variant);s=np.array(assembled['stiffness_m2_day']);a=np.array(assembled['head_operator_per_day']);c=np.array(assembled['capacity_m2']);coords=np.array(geometry['nodes_m']);n=len(coords)
    ref=np.array(source['variants'][fit]['stiffness_m2_day']);reference_nodes=np.array(source['nodes_m'])
    if reference_nodes.shape!=coords.shape or source['triangles']!=[e['nodes'] for e in geometry['elements']]:raise ValueError('Source/independent element topology mismatch.')
    scale=float(np.max(np.sum(np.abs(s),axis=1)));ascale=float(np.max(np.sum(np.abs(a),axis=1)))
    errors=dict(coordinate_m=float(np.max(np.abs(coords-reference_nodes))),lumped_volume_m3=float(np.max(np.abs(np.array(geometry['lumped_volume_m3'])-source['lumped_volume_m3']))),
                source_stiffness=float(np.max(np.abs(s-ref))),gradient=float(max(np.max(np.abs(np.array([e['gradient_x'] for e in geometry['elements']])-source['gradient_x'])),np.max(np.abs(np.array([e['gradient_z'] for e in geometry['elements']])-source['gradient_z'])))),
                relative_symmetry=float(np.max(np.abs(s-s.T)))/scale,relative_constant_residual=max(abs(math.fsum(row)) for row in s)/scale,
                physical_area_m2=abs(math.fsum(geometry['lumped_volume_m3'])-physical_area),relative_energy_field=0.)
    for gx,gz,offset in ((1.,0.,10.),(0.,1.,10.),(.3,-.2,10.)):
        h=gx*coords[:,0]+gz*coords[:,1]+offset;expected=0.
        for e in geometry['elements']:
            p=variant['regions'][e['material_region_id']]['native_material'];ky=p['K_sat_original']*p['layer_multiplier']
            expected+=e['area_m2']*ky*(p['aniso_ratio']*gx*gx+gz*gz)
        errors['relative_energy_field']=max(errors['relative_energy_field'],abs(float(h@s@h)-expected)/max(1.,abs(expected)))
    eigs=np.linalg.eigvalsh(s)
    head_eigs=-np.linalg.eigvalsh(s/np.sqrt(c[:,None]*c[None,:]))
    limits=dict(coordinate_m=1e-12,lumped_volume_m3=1e-10,source_stiffness=1e-10,gradient=1e-10,relative_symmetry=1e-12,relative_constant_residual=1e-12,physical_area_m2=1e-10,relative_energy_field=1e-11)
    criteria={key:value<=limits[key] for key,value in errors.items()};criteria['nonnegative_stiffness_spectrum']=float(min(eigs))>=-1e-10*scale
    criteria['nonpositive_head_spectrum']=float(max(head_eigs))<=1e-10*ascale
    negative=[(float(a[i,j]),i,j) for i in range(n) for j in range(n) if i!=j and a[i,j]<-1e-12*ascale]
    worst=min(negative) if negative else None
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,
                nodes=n,elements=len(geometry['elements']),smallest_stiffness_eigenvalue=float(min(eigs)),largest_head_eigenvalue_real_per_day=float(max(head_eigs)),
                negative_head_off_diagonals=len(negative),monotonicity_passed=not negative,
                extremum_witness=None if worst is None else dict(receiver_node=worst[1],donor_node=worst[2],baseline_head_m=10.,donor_pulse_m=.001,initial_receiver_derivative_m_day=.001*worst[0]),
                numerical_material_area_difference_m2=assembled['region_area_difference_m2'],stiffness_infinity_norm=scale,head_operator_infinity_norm_per_day=ascale,
                **assembled,scope='Offline saturated source-compatible P1 geometry/operator parity; no native/transient/physical validation')


def study(registration,output,reference_python):
    registration,output=Path(registration).resolve(),Path(output).resolve();case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed registration required.')
    source=Path(case['source']);expected=case['source_sha256']
    if any(sha256(source/name)!=value for name,value in expected.items()):raise ValueError('Registered source inputs changed.')
    output.mkdir(parents=True,exist_ok=False)
    command=[str(reference_python),'-m','validation.a1_element_reference','--source',str(source),'--output',str(output/'source_reference')]
    with (output/'reference_worker.log').open('w') as log:subprocess.run(command,cwd=ROOT,env={**os.environ,'PYTHONNOUSERSITE':'1','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,check=True,timeout=125)
    records=[]
    for nx,nz in GRIDS:
        geometry=mesh(nx,nz,case['source_metadata']);write_json(output/f'mesh_x{nx}_z{nz}.json',geometry)
        source_result=json.loads((output/'source_reference'/f'x{nx}_z{nz}.json').read_text())
        for fit,variant in case['variants'].items():
            result=audit(geometry,variant,source_result,fit,case['physical_area_m2']);file=output/f'x{nx}_z{nz}_{fit}.json';write_json(file,result)
            records.append(dict(nx=nx,nz=nz,fit=fit,file=file.name,**{k:v for k,v in result.items() if k not in ('stiffness_m2_day','head_operator_per_day','capacity_m2','region_area_m2','region_area_difference_m2')}))
    unchanged=digest==sha256(registration) and all(sha256(source/name)==value for name,value in expected.items())
    summary=dict(passed=unchanged and all(x['passed'] for x in records),records=records,source_unchanged=unchanged,registration_sha256=digest,source_sha256=expected,
                 adapter_sha256=sha256(__file__),geometry_adapter_sha256=sha256(ROOT/'hydrology/a1_elements.py'),reference_worker_sha256=sha256(ROOT/'validation/a1_element_reference.py'),reference_command=command,
                 monotonicity_passed=all(x['monotonicity_passed'] for x in records),ready_for_native_forward=False,native_runs=0,
                 scope='Explicit spatial alternative assessment; energy/source parity cannot close the maximum-principle gate')
    write_json(output/'summary.json',summary);return summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registration',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--reference-python',type=Path,default=Path('/usr/bin/python3'))
    a=p.parse_args();r=study(a.registration,a.output,a.reference_python);print('Element assessments passed:',r['passed'],'cases:',len(r['records']),'monotonicity:',r['monotonicity_passed'])
    if not r['passed']:raise SystemExit('Element assessment failed; artifacts retained.')


if __name__=='__main__':main()
