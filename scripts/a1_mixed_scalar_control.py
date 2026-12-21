"""One six-unknown native mixed JSON material/residual/matrix control."""
import argparse
import json
import math
import os
from pathlib import Path
import shlex
import subprocess

from hydrology.a1_material import reference
from hydrology.a1_mixed_pressure_water import TEMPLATE, MU, HEAD_ORIGIN, HEAD_SCALE, render_scalar, scalar_residual
from hydrology.a1_nodal_registration import register
from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_zero_cap import head_from_water, W_TOL
from hydrology.column import ROOT
from scripts.a1_water_jacobian import object_names, read_matrix
from validation.reference_history import sha256, write_json


def compile_probe(build,output):
    lines=(build/'Makefile').read_text().splitlines()
    keys=('DEFINES','CXXFLAGS','INCPATH','LFLAGS','LIBS','LINK','CXX')
    flags={k:next(s.split('=',1)[1].strip() for s in lines if s.startswith(k+' ')) for k in keys}
    objects=[build/name for name in object_names((build/'Makefile').read_text()) if name!='main.o']
    obj=output/'mixed_probe.o';binary=output/'mixed_probe'
    commands=[[flags['CXX'],*shlex.split(flags['CXXFLAGS'].replace('$(DEFINES)',flags['DEFINES'])+' '+flags['INCPATH']),'-c',str(ROOT/'scripts/native/a1_mixed_scalar_probe.cpp'),'-o',str(obj)],
              [flags['LINK'],*shlex.split(flags['LFLAGS']),'-o',str(binary),str(obj),*map(str,objects),*shlex.split(flags['LIBS'].replace('$(SUBLIBS)',''))]]
    with (output/'build.log').open('w') as log:
        for command in commands:subprocess.run(command,cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    binary.chmod(binary.stat().st_mode & ~0o222);return binary,commands


def review(folder,material,heads,volumes,dt):
    import numpy as np
    state=np.loadtxt(folder/'state.txt',skiprows=1);data=np.loadtxt(folder/'material.txt',skiprows=1)
    matrix,native_dt=read_matrix(folder/'matrix.txt')
    if state.shape!=(6,8) or data.shape!=(3,13) or native_dt!=dt or not np.all(np.isfinite(state)) or not np.all(np.isfinite(data)):
        raise ValueError('Expected complete finite6state/3material outputs.')
    eta,past,baseline,q,limited,rigid,native_head,radius=state.T
    residual_error=float(max(abs(scalar_residual(eta,past,volumes,material,dt)-baseline)))*MU
    expected=np.empty((6,6));lines=(folder/'samples.txt').read_text().splitlines()
    if int(lines[0])!=6 or len(lines)!=19:raise ValueError('Complete6column FD samples required.')
    for col in range(6):
        delta,xp,xm=map(float,lines[1+3*col].split());plus=eta.copy();minus=eta.copy();plus[col]=xp;minus[col]=xm
        if delta!=radius[col] or xp!=eta[col]+delta or xm!=eta[col]-delta:raise ValueError('Native FD state/radius sample mismatch.')
        fp=scalar_residual(plus,past,volumes,material,dt);fm=scalar_residual(minus,past,volumes,material,dt)
        native_fp=np.array(list(map(float,lines[2+3*col].split())));native_fm=np.array(list(map(float,lines[3+3*col].split())))
        if native_fp.shape!=(6,) or native_fm.shape!=(6,):raise ValueError('Native residual sample shape mismatch.')
        residual_error=max(residual_error,float(max(abs(fp-native_fp)))*MU,float(max(abs(fm-native_fm)))*MU)
        expected[:,col]=(fp-fm)/(xp-xm)
    planned=np.array([*(v*reference(h,material)['water_content']/MU for v,h in zip(volumes,heads)),*(HEAD_ORIGIN+h/HEAD_SCALE for h in heads)])
    expected_radius=1e-8*np.maximum(1e-12,np.maximum(np.maximum(abs(eta),abs(past)),dt*q))
    err=dict(initial_eta=float(max(abs(eta-planned))),initial_past=float(max(abs(eta-past))),
             residual_physical_m3_day=residual_error,matrix_relative=float(np.max(abs(matrix-expected))/np.max(abs(expected))),
             soil_spatial_difference=float(np.max(abs((matrix-expected)[:3,:]))),
             auxiliary_block_absolute=float(np.max(abs((matrix-expected)[3:,:]))),
             radius_relative=float(max(abs(radius-expected_radius)/expected_radius)))
    limits=dict(initial_eta=1e-12,initial_past=1e-12,residual_physical_m3_day=1e-8,matrix_relative=2e-7,
                soil_spatial_difference=0.,auxiliary_block_absolute=1e-5,radius_relative=1e-12)
    criteria={k:bool(err[k]<=v) for k,v in limits.items()};rows=[]
    for i,(h,v) in enumerate(zip(heads,volumes)):
        _,water,constitutive,pressure,se,theta,kx,ky,wc,u,flow,soil_probes,head_probes=data[i]
        target=reference(float(pressure),material);at_initial=reference(h,material)
        differences=dict(initial_head_m=abs(pressure-h),forward_water_content=abs(constitutive/v-target['water_content']),
                         conserved_water_content=abs(water/v-at_initial['water_content']),Se=abs(se-target['Se']),
                         theta=abs(theta-target['theta']),Kx_m_day=abs(kx-target['conductivity_x']),Ky_m_day=abs(ky-target['conductivity_y']),
                         retention_water_m3=abs(water-constitutive),retention_volumetric=abs(water-constitutive)/v,
                         coordinate_water_m3=abs(water-MU*eta[i]),direct_head_m=abs(pressure-HEAD_SCALE*(u-HEAD_ORIGIN)))
        tolerance=dict(initial_head_m=1e-10,forward_water_content=1e-11,conserved_water_content=1e-11,Se=1e-10,theta=1e-10,Kx_m_day=1e-10,Ky_m_day=1e-10,retention_water_m3=1e-14,retention_volumetric=1e-11,coordinate_water_m3=1e-14,direct_head_m=1e-10)
        passed={k:bool(differences[k]<=t) for k,t in tolerance.items()}
        lo=head_from_water(at_initial['water_content']-W_TOL,material);hi=head_from_water(at_initial['water_content']+W_TOL,material)
        passed.update(unique_probes=bool(soil_probes==head_probes==1),zero_physical_flow=bool(flow==0),head_band=bool(lo<=pressure<=hi),positive_coordinate=bool(u>0),same_conserved_wc=bool(abs(wc-water/v)<=1e-11))
        rows.append(dict(index=i,passed=all(passed.values()),criteria=passed,errors=differences,limits=tolerance,
                         pressure_m=float(pressure),initial_pressure_m=h,physical_water_m3=float(water),constitutive_water_m3=float(constitutive),
                         native_Se=float(se),native_Ky_m_day=float(ky),raw_head_band_m=[lo,hi],native_zero_flow=float(flow)))
    restore=json.loads(next(line[7:] for line in (folder/'native.log').read_text().splitlines() if line.startswith('RESULT ')))
    criteria.update(material=all(r['passed'] for r in rows),positive_nonlimited=bool(np.all(eta-radius>0) and np.all(limited==0)),
                    rigid_selection=bool(np.all(rigid[:3]==0) and np.all(rigid[3:]==1)),
                    restore=restore['restore_residual']<=1e-14 and restore['restore_state']<=1e-14)
    np.savetxt(folder/'independent_matrix.txt',expected,fmt='%.17g')
    return dict(passed=all(criteria.values()),criteria=criteria,errors=err,limits=limits,material_rows=rows,restore=restore,
                physical_inventory_m3=float(sum(data[:,1])),physical_indices=[0,1,2],excluded_rigid_head_indices=[3,4,5],
                finite_radius_only=True,scope='Three isolated mixed JSON pairs; static material/residual/matrix checks, no transient or physical validation')


def study(build,registration,previous,references,output):
    build,registration,previous,references,output=[Path(f).resolve() for f in (build,registration,previous,references,output)]
    p=json.loads((previous/'provenance.json').read_text());source=Path(p['source'])
    if not json.loads((previous/'summary.json').read_text())['critical_native_static_qualified'] or sha256(registration)!=p['registration_sha256']:
        raise ValueError('Qualified critical static profile and exact registration required.')
    fixed={**p['profile_sha256'],**p['retained_sha256'],**p['object_sha256']}
    if any(sha256(f)!=h for f,h in fixed.items()) or any(sha256(source/f)!=h for f,h in p['tracked_source_sha256'].items()) or subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=p['source_head'] or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Exact clean source/profile/object identity required.')
    files=set(fixed)|{str(ROOT/f) for f in ('components/a1_mixed_pressure_water.json','hydrology/a1_mixed_pressure_water.py','scripts/a1_mixed_scalar_control.py','scripts/native/a1_mixed_scalar_probe.cpp')}
    profiles={f:sha256(f) for f in files};retained={str(folder/name):sha256(folder/name) for folder,names in ((previous,('summary.json','provenance.json')),(references,('summary.json','reference_400/history.json'))) for name in names}
    output.mkdir(exist_ok=False);provenance=dict(source=str(source),source_head=p['source_head'],tracked_source_sha256=p['tracked_source_sha256'],object_sha256=p['object_sha256'],profile_sha256=profiles,retained_sha256=retained,registration_sha256=sha256(registration),planned_native_static_probes=1,native_integrations=0,new_reference_integrations=0)
    write_json(output/'provenance.json',provenance);current='compile'
    try:
        with (output/'make_check.log').open('w') as log:subprocess.run(['make','-q'],cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
        binary,commands=compile_probe(build,output);provenance.update(probe_binary=str(binary),probe_binary_sha256=sha256(binary),build_commands=commands);write_json(output/'provenance.json',provenance)
        case=json.loads(registration.read_text());nodal=register(case,8,4,'full');material=nodal_material(case['variants']['full']);history=json.loads((references/'reference_400/history.json').read_text())
        heads=[-.02,history[30]['pressure_m'][35],history[31]['pressure_m'][35]];volumes=[.2,nodal['geometry']['lumped_volume_m3'][35],.7];dt=history[-1]['time_day']/400
        folder=output/'scalar';file=render_scalar(folder,source,material,heads,volumes,dt)
        if any(sha256(f)!=h for f,h in {**profiles,**retained}.items()):raise ValueError('Inputs changed before static execution.')
        current='native_static'
        with (folder/'native.log').open('w') as log:
            process=subprocess.run([str(binary),str(source/'resources')+'/',str(folder)+'/',str(file),str(folder),'1e-8'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},timeout=125)
        if process.returncode:raise ValueError('Mixed scalar static execution failed; preserve artifacts.')
        current='audit';r=review(folder,material,heads,volumes,dt);write_json(folder/'review.json',r)
        unchanged=all(sha256(f)==h for f,h in {**profiles,**retained,**p['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in p['tracked_source_sha256'].items()) and sha256(binary)==provenance['probe_binary_sha256'] and sha256(registration)==p['registration_sha256']
        s=dict(passed=r['passed'] and unchanged,review=r,inputs_unchanged=unchanged,native_static_probes=1,native_integrations=0,new_reference_integrations=0,mixed_scalar_static_qualified=r['passed'] and unchanged,mixed_transient_qualified=False,full94_qualified=False,physical_validation=False)
        write_json(output/'summary.json',s)
        if not s['passed']:raise ValueError('Mixed scalar material/residual/matrix gate failed; no additional probe.')
        return s
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('build','registration','previous','references','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.build,a.registration,a.previous,a.references,a.output);print('Mixed scalar static control:',r['passed'])


if __name__=='__main__':main()
