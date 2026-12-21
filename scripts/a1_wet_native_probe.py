"""One complete native wet-initial static finite-radius probe; no integration."""
import argparse
import json
import math
import os
from pathlib import Path
import shlex
import subprocess

from hydrology.a1_material import reference
from hydrology.a1_nodal_registration import register
from hydrology.a1_scaled_water import MU
from hydrology.a1_source_forced import edges
from hydrology.a1_wet_native import render
from hydrology.a1_wet_residual import AugmentedResidual
from hydrology.column import ROOT
from scripts.a1_element_nonlinear import candidate
from scripts.a1_water_jacobian import object_names, read_matrix
from validation.reference_history import sha256, write_json


def compile_probe(build,output):
    lines=(build/'Makefile').read_text().splitlines();keys=('DEFINES','CXXFLAGS','INCPATH','LFLAGS','LIBS','LINK','CXX');flags={k:next(s.split('=',1)[1].strip() for s in lines if s.startswith(k+' ')) for k in keys}
    objects=[build/name for name in object_names((build/'Makefile').read_text()) if name!='main.o'];obj=output/'wet_probe.o';binary=output/'wet_probe'
    commands=[[flags['CXX'],*shlex.split(flags['CXXFLAGS'].replace('$(DEFINES)',flags['DEFINES'])+' '+flags['INCPATH']),'-c',str(ROOT/'scripts/native/a1_wet_probe.cpp'),'-o',str(obj)],[flags['LINK'],*shlex.split(flags['LFLAGS']),'-o',str(binary),str(obj),*map(str,objects),*shlex.split(flags['LIBS'].replace('$(SUBLIBS)',''))]]
    with (output/'build.log').open('w') as log:
        for command in commands:subprocess.run(command,cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    binary.chmod(binary.stat().st_mode & ~0o222);return binary,commands


def throughput(model,variant,eta):
    import numpy as np
    _,p=model.parts(eta);h=p['head_m'];g=model.law.geometry;total=[value+z for value,(_,z) in zip(h,g['nodes_m'])];k=[reference(value,model.law.material)['conductivity_y'] for value in h];q=np.zeros(len(eta))
    for e,local,a,b,shape,ids in edges(model.nodal,variant):
        flow=abs(shape*math.fsum(k[i] for i in ids)/3*(total[a]-total[b]))/MU;q[a]+=flow;q[b]+=flow
    for i,load in enumerate(model.nodal['rain_total_m3_day']):q[i]+=abs(load)/MU;q[model.n]+=abs(load)/MU
    for j,i in enumerate(model.caps):
        e=abs(p['reaction_m3_day'][i])/MU;closure=abs(p['reaction_m3_day'][i]+p['constraint_m3_day'][i])/MU;q[i]+=e;q[model.n+2+j]+=e+closure;q[model.n+1]+=closure
    return q


def study(source,build,registration,previous,reference_dir,output):
    import numpy as np
    source,build,registration,previous,reference_dir,output=[Path(p).resolve() for p in (source,build,registration,previous,reference_dir,output)];case=json.loads(registration.read_text());prior=json.loads((previous/'summary.json').read_text());pp=json.loads((previous/'provenance.json').read_text());rp=json.loads((reference_dir/'provenance.json').read_text())
    if not prior['passed'] or any(sha256(f)!=h for f,h in {**pp['profile_sha256'],**pp['retained_sha256'],**rp['profile_sha256'],**rp['original_source_sha256']}.items()) or sha256(registration)!=pp['registration_sha256']:raise ValueError('Qualified retained offline/reference identities required.')
    variant=case['variants']['full'];nodal=register(case,8,4,'full');model=AugmentedResidual(nodal,variant);pressure=[-.02]*model.n;water,_=model.law.evaluate(pressure);reaction=[0.]*model.n;planned=model.encode(water,reaction);dt=json.loads((reference_dir/'wet_scope.json').read_text())['duration_day']/50
    output.mkdir(exist_ok=False);_,provenance=candidate(source,build,output)
    files=set(pp['profile_sha256'])|set(rp['profile_sha256'])|{str(ROOT/f) for f in ('hydrology/a1_wet_native.py','hydrology/a1_source_forced.py','hydrology/a1_element_native.py','components/a1_element_probe.json','components/a1_reference_soil.json','components/a1_node_cap.json','components/a1_exchange_diagnostic.json','scripts/a1_wet_native_probe.py','scripts/native/a1_wet_probe.cpp','scripts/a1_water_jacobian.py','scripts/a1_element_nonlinear.py')}
    hashes={f:sha256(f) for f in files};retained={**pp['retained_sha256'],str(previous/'summary.json'):sha256(previous/'summary.json'),str(previous/'provenance.json'):sha256(previous/'provenance.json')};provenance.update(profile_sha256=hashes,retained_sha256=retained,registration_sha256=sha256(registration));write_json(output/'provenance.json',provenance)
    current='build'
    try:
        binary,commands=compile_probe(build,output);provenance.update(probe_binary=str(binary),probe_binary_sha256=sha256(binary),probe_build_commands=commands);write_json(output/'provenance.json',provenance);file=render(output,source,nodal,variant,pressure,reaction,dt);current='native_initial'
        with (output/'native.log').open('w') as log:process=subprocess.run([str(binary),str(source/'resources')+'/',str(output)+'/',str(file),str(output),'1e-6'],cwd=output,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},timeout=125)
        if process.returncode:raise ValueError('Native static probe failed; preserve complete logs.')
        data=np.loadtxt(output/'state.txt',skiprows=1);matrix,native_dt=read_matrix(output/'matrix.txt')
        if data.shape!=(54,8) or not np.all(np.isfinite(data)) or native_dt!=dt:raise ValueError('Native state/dt shape mismatch.')
        eta,past,baseline,native_q,limited,rigid,head,radius=data.T;expected_q=throughput(model,variant,eta);expected_radius=1e-6*np.maximum(1e-12,np.maximum(np.maximum(abs(eta),abs(past)),abs(dt)*expected_q));ref,parts=model.parts(eta);ref[:42]+=(eta[:42]-past[:42])/dt
        bands=model.bands(eta,pressure);native_head_bands=all(row['lower_head_m']<=head[i]-nodal['geometry']['nodes_m'][i][1]<=row['upper_head_m'] for i,row in enumerate(bands))
        residual_error=float(max(abs(ref-baseline)))*MU;expected=np.zeros((54,54));lines=(output/'samples.txt').read_text().splitlines()
        if int(lines[0])!=54 or len(lines)!=1+54*3:raise ValueError('Incomplete native FD samples.')
        for col in range(54):
            d,xp,xm=map(float,lines[1+3*col].split());plus=eta.copy();minus=eta.copy();plus[col]=xp;minus[col]=xm
            if d!=radius[col] or xp!=eta[col]+d or xm!=eta[col]-d:raise ValueError('Native FD radius/sample mismatch.')
            fp,_=model.parts(plus);fm,_=model.parts(minus);fp[:42]+=(plus[:42]-past[:42])/dt;fm[:42]+=(minus[:42]-past[:42])/dt
            native_fp=np.array(list(map(float,lines[2+3*col].split())));native_fm=np.array(list(map(float,lines[3+3*col].split())))
            if native_fp.shape!=(54,) or native_fm.shape!=(54,) or not np.all(np.isfinite(native_fp)) or not np.all(np.isfinite(native_fm)):raise ValueError('Incomplete/nonfinite native FD residuals.')
            residual_error=max(residual_error,float(max(abs(fp-native_fp)))*MU,float(max(abs(fm-native_fm)))*MU);expected[:,col]=(fp-fm)/(xp-xm)
        np.savetxt(output/'expected_matrix.txt',expected,fmt='%.17g');spatial=matrix.copy();independent=expected.copy()
        for i in range(42):spatial[i,i]-=1/dt;independent[i,i]-=1/dt
        mask=np.ones((54,54),dtype=bool);mask[:40,:40]=False;scale=float(np.max(abs(expected)));soil_scale=float(np.max(abs(independent[:40,:40])));boundary_expected=model.boundary(eta)
        errors=dict(initial_eta=float(max(abs(eta-planned))),initial_past=float(max(abs(eta-past))),initial_head_m=float(max(abs(head[:40]-np.array([z for x,z in nodal['geometry']['nodes_m']])+.02))),throughput_m3_day=float(max(abs(expected_q-native_q)))*MU,radius_relative=float(max(abs(radius-expected_radius)/expected_radius)),residual_physical_m3_day=residual_error,matrix_relative=float(np.max(abs(matrix-expected)))/scale,soil_spatial_relative=float(np.max(abs(spatial[:40,:40]-independent[:40,:40])))/soil_scale,boundary_absolute=float(np.max(abs((spatial-boundary_expected)[mask]))))
        restore=json.loads(next(line[7:] for line in (output/'native.log').read_text().splitlines() if line.startswith('RESULT ')));limits=dict(initial_eta=1e-12,initial_past=1e-12,initial_head_m=1e-8,throughput_m3_day=1e-8,radius_relative=1e-12,residual_physical_m3_day=1e-8,matrix_relative=2e-7,soil_spatial_relative=2e-6,boundary_absolute=1e-5);criteria={k:errors[k]<=v for k,v in limits.items()};criteria.update(native_head_bands=bool(native_head_bands),rigid_and_nonlimited=bool(np.count_nonzero(rigid)==12 and np.all(rigid[:42]==0) and np.all(rigid[42:]==1) and np.all(limited==0)),restore=restore['restore_residual']<=1e-14 and restore['restore_state']<=1e-14)
        unchanged=all(sha256(f)==h for f,h in {**hashes,**retained,**provenance['object_sha256']}.items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items()) and sha256(binary)==provenance['probe_binary_sha256'] and sha256(registration)==provenance['registration_sha256'];criteria['inputs_unchanged']=unchanged;result=dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,restore=restore,native_runs=1,new_history_integrations=0,static_dt_day=dt,physical_nodes=40,rigid_unknowns=12,wet_initial_finite_radius_qualified=all(criteria.values()),native_active_zero_qualified=False,native_switching_qualified=False,scope='One synthetic wet-initial native residual/finite-radius probe only; no active-zero/classical-zero derivative/history/physical-validation claim');write_json(output/'summary.json',result)
        if not result['passed']:raise ValueError('Native wet-initial static gate failed; stop.')
        return result
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error)));raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','build','registration','previous','reference-dir','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.previous,a.reference_dir,a.output);print('Native wet-initial probe passed:',r['passed'])


if __name__=='__main__':main()
