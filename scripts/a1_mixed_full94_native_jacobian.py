"""Native generic Full-Jacobian probe against the generic (uniform-pressure) full94
mixed-coordinate model, built on the real 'A1 Mixed Water' node type
(hydrology.a1_mixed_full94_water), not the original 'A1 Element Node'/'A1 Scaled
Reference Soil' type a first attempt wrongly used (diagnosed in
docs/a1_mixed_full94_native_attempt.md). Builds and compiles
scripts/native/a1_water_jacobian.cpp
(unchanged, dimension-generic) against the currently-pinned isolated source commit
(not the stale d6dc823 pin hardcoded in scripts/a1_water_jacobian.py's own
build_harness, which predates the water-state-update-tolerance patch), using the
persistent qmake build directory already generated for that commit. Supplies an
independent 94x94 expected matrix built the same way as the offline analytic check
(scripts/a1_mixed_full94_jacobian.py / phase69), reusing the unchanged 12-cap/2-
ledger block structure from the already-qualified N3g11b generic derivative check.
"""
import argparse
import json
import os
import subprocess
from pathlib import Path

from hydrology.a1_mixed_full94_water import render
from hydrology.a1_mixed_pressure_water import HEAD_ORIGIN,HEAD_SCALE,RETENTION_TIME
from hydrology.a1_nodal_registration import register
from hydrology.a1_precise_cap_reference import PreciseLaw
from hydrology.a1_scaled_water import MU,REACTION_SCALE
from hydrology.column import ROOT
from scripts.a1_water_jacobian import object_names
from validation.reference_history import sha256,write_json

CANDIDATE='15f2cd320ab5287f5b67e75a40d2fb90b02992a4'
BASE='d6dc823bdcbf4c5761b4541ac2992b3c8a522e1e'
JSONCPP='ca98c98457b1163cca1f7d8db62827c115fec6d1'


def build_current(source,build,output):
    """Compile the existing generic harness against the currently-pinned candidate
    commit (CANDIDATE, one reviewed commit ahead of BASE), not the stale BASE-only
    pin hardcoded in scripts/a1_water_jacobian.py's own build_harness."""
    if subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=CANDIDATE or subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD^'],text=True).strip()!=BASE or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Require the exact currently-pinned clean candidate commit.')
    if subprocess.check_output(['git','-C',str(source/'jsoncpp'),'rev-parse','HEAD'],text=True).strip()!=JSONCPP:raise ValueError('Candidate jsoncpp differs.')
    text=(build/'Makefile').read_text();lines=text.splitlines()
    keys=['DEFINES','CXXFLAGS','INCPATH','LFLAGS','LIBS','LINK','CXX']
    flags={k:next(s.split('=',1)[1].strip() for s in lines if s.startswith(k+' ')) for k in keys}
    objects=[(build/name).resolve() for name in object_names(text) if name!='main.o']
    import shlex
    compiler_flags=shlex.split(flags['CXXFLAGS'].replace('$(DEFINES)',flags['DEFINES'])+' '+flags['INCPATH'])
    from hydrology.column import ROOT
    obj=output/'a1_full94_harness.o';binary=output/'a1_full94_native_jacobian'
    commands=[[flags['CXX'],*compiler_flags,'-c',str(ROOT/'scripts/native/a1_water_jacobian.cpp'),'-o',str(obj)],
              [flags['LINK'],*shlex.split(flags['LFLAGS']),'-o',str(binary),str(obj),*[str(f) for f in objects],*shlex.split(flags['LIBS'].replace('$(SUBLIBS)',''))]]
    with (output/'build.log').open('w') as log:
        for command in commands:subprocess.run(command,cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    tracked=subprocess.check_output(['git','-C',str(source),'ls-files','-z'],text=True).split('\0')
    return binary,dict(source=str(source),source_head=CANDIDATE,source_base=BASE,jsoncpp_head=JSONCPP,
                        source_sha256={f:sha256(source/f) for f in tracked if f and (source/f).is_file()},
                        object_sha256={str(f):sha256(f) for f in objects},binary_sha256=sha256(binary),
                        harness_sha256=sha256(ROOT/'scripts/native/a1_water_jacobian.cpp'),build_commands=commands)


def study(source,build,registration,output,pressure=-.1,dt=.1,relative_step=1e-8):
    import numpy as np
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)]
    case=json.loads(registration.read_text());variant=case['variants']['full'];nodal=register(case,8,4,'full');g=nodal['geometry'];n=len(g['nodes_m']);p=variant
    if not -5<pressure<-.05:raise ValueError('Reference pressure must stay strictly unsaturated.')
    output.mkdir(exist_ok=False)
    binary,provenance=build_current(source,build,output)
    model,storage,caps=render(output,source,nodal,variant,pressure,dt=dt,relative_step=relative_step)
    storage_eta=[v/MU for v in storage];total_head_m=[pressure+z for _,z in g['nodes_m']]
    law=PreciseLaw(g,p);Jh,C=law.pressure_jacobian([pressure]*n)
    size=n+2+len(caps)+n
    expected=np.zeros((size,size))
    for local,i in enumerate(caps):
        k=n+2+local;expected[i,k]=REACTION_SCALE/MU;expected[k,k]=REACTION_SCALE/MU;expected[n+1,k]=-2*REACTION_SCALE/MU
    head_block=n+2+len(caps)
    expected[:n,head_block:head_block+n]=Jh/MU
    for i in range(n):expected[head_block+i,i]=-1/RETENTION_TIME;expected[head_block+i,head_block+i]=C[i]/(MU*RETENTION_TIME)
    tail=storage_eta+[10/MU,10/MU]+[1.]*len(caps)+[HEAD_ORIGIN+pressure/HEAD_SCALE]*n
    heads=total_head_m+[0.,0.]+[total_head_m[i] for i in caps]+[pressure]*n
    if len(tail)!=size or len(heads)!=size:raise ValueError('Reference length mismatch.')
    file=output/'expected.txt';file.write_text(str(size)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in expected)+'\n'+' '.join(format(v,'.17g') for v in tail)+'\n'+' '.join(format(v,'.17g') for v in heads)+'\n')
    tracked_files=[ROOT/f for f in ('hydrology/a1_mixed_full94_water.py','hydrology/a1_mixed_pressure_water.py','hydrology/a1_element_native.py','hydrology/a1_scaled_water.py','hydrology/a1_precise_cap_reference.py','scripts/a1_mixed_full94_native_jacobian.py')]
    provenance.update(profile_sha256={str(f):sha256(f) for f in tracked_files},registration_sha256=sha256(registration));write_json(output/'provenance.json',provenance)
    with (output/'native.log').open('w') as log:
        process=subprocess.run([str(binary),str(source/'resources')+'/',str(output)+'/',str(model),str(file),str(output/'matrix.txt'),str(relative_step)],
                                cwd=output,stdout=log,stderr=subprocess.STDOUT,timeout=125,
                                env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'})
    log_text=(output/'native.log').read_text();result_line=next((l for l in log_text.splitlines() if l.startswith('RESULT ')),None)
    native=json.loads(result_line[7:]) if result_line else None
    criteria=dict(native_ran=process.returncode==0,native_reported=native is not None,
                  native_passed=bool(native and native['passed']),
                  rigid_unknowns_52=bool(native and native['rigid_unknowns']==len(caps)+n),
                  unknowns_94=bool(native and native['unknowns']==size))
    result=dict(passed=all(criteria.values()),criteria=criteria,native=native,returncode=process.returncode,
                total_unknowns=size,n_soil=n,n_cap=len(caps),n_head=n,pressure_m=pressure,dt_day=dt,
                scope='Native generic Full-Jacobian probe against the generic uniform-pressure full94 model only; registered per-node/rain-forced source profile native check remains a separate later sub-step')
    write_json(output/'summary.json',result)
    if not result['passed']:raise ValueError('Native full94 Jacobian check failed; artifacts preserved for diagnosis.')
    return result


def main():
    a=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):a.add_argument('--'+key,type=Path,required=True)
    a.add_argument('--pressure',type=float,default=-.1);a.add_argument('--dt',type=float,default=.1);a.add_argument('--relative-step',type=float,default=1e-8)
    args=a.parse_args();r=study(args.source,args.build,args.registration,args.output,args.pressure,args.dt,args.relative_step)
    print('full94 native generic Jacobian check:',r['passed'])


if __name__=='__main__':main()
