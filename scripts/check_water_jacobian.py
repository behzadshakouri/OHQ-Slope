"""Build and run native candidate Jacobian checks against independent operators.

Run after building the isolated candidate console with Qt6 qmake. This links its
object files (except main) into the upstream regression test. No engine pin edits.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess

from hydrology.column import ROOT
from validation.polygon_mesh import preflight
from validation.polygon_stress import operator_audit


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ['source','build','archive','output']:p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--initial-rainfall',type=Path,help='Additional initial Full/Colored comparison on a frozen rainfall model')
    a=p.parse_args();a.source=a.source.resolve();a.build=a.build.resolve();a.output=a.output.resolve()
    a.output.mkdir(parents=True,exist_ok=False)
    lines=(a.build/'Makefile').read_text().splitlines()
    keys=['DEFINES','CXXFLAGS','INCPATH','LFLAGS','LIBS','LINK','CXX']
    d={k:next(s.split('=',1)[1].strip() for s in lines if s.startswith(k+' ')) for k in keys}
    flags=shlex.split(d['CXXFLAGS'].replace('$(DEFINES)',d['DEFINES'])+' '+d['INCPATH'])
    test=a.build/'water_full_jacobian_test'
    commands=[[d['CXX'],*flags,'-c',str(a.source/'tests/water_full_jacobian.cpp'),'-o',str(test)+'.o'],
       [d['LINK'],*shlex.split(d['LFLAGS']),'-o',str(test),str(test)+'.o',
        *[str(f) for f in sorted(a.build.glob('*.o')) if f.name not in ['main.o',test.name+'.o']],
        *shlex.split(d['LIBS'].replace('$(SUBLIBS)',''))]]
    with (a.output/'build.log').open('w') as log:
        for cmd in commands:subprocess.run(cmd,cwd=a.build,stdout=log,stderr=subprocess.STDOUT,check=True)
    outcomes=[]
    for shape,poly,nx,nz in [('skew',[(0,0),(0,1.4),(.5,1.4),(1.6,.3),(2,.3),(2,0)],4,7),
                              ('rectangle',[(0,0),(0,1),(1,1),(1,0)],2,2)]:
        mesh=preflight(poly,nx,nz,convex_cells=True);operator=operator_audit(mesh)
        src=a.archive/'Final_controls'/f'native_{shape}_30s_files'
        for rigid in [False,True]:
            folder=a.output/(shape+('_rigid' if rigid else ''));folder.mkdir()
            template=json.loads((src/'linear_groundwater_components.json').read_text())
            if rigid:template['Polygon Linear Groundwater']['Storage']['rigid']='true'
            (folder/'components.json').write_text(json.dumps(template,indent=2)+'\n')
            text=(src/'linear_extremum.ohq').read_text().replace(str(src/'linear_groundwater_components.json'),str(folder/'components.json'))
            text=text.replace(str(ROOT/'OpenHydroQual/resources'),str(a.source/'resources'))
            (folder/'control.ohq').write_text(text)
            volumes=[c['area_m2'] for c in mesh['cells']];n=len(volumes)
            J=[[(1/(30/86400) if i==j and not rigid else 0)-volumes[i]*operator['operator_per_day'][i][j]/volumes[j] for j in range(n)] for i in range(n)]
            (folder/'expected.txt').write_text(str(n)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in J)+'\n')
            cmd=[str(test),str(a.source/'resources')+'/',str(folder)+'/',str(folder/'control.ohq'),str(folder/'expected.txt')]
            with (folder/'test.log').open('w') as log:
                result=subprocess.run(cmd,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT)
            outcomes.append(dict(control=folder.name,exit_code=result.returncode,command=cmd))
            print(folder.name,result.returncode,flush=True)
    for case in ['near_sat_pulse_4x7_30s','compressed_dry_4x7_30s','near_sat_pulse_16x28_30s']:
        folder=a.output/('nonlinear_'+case);folder.mkdir()
        src=a.archive/(case+'_files')
        text=(src/'polygon_sealed.ohq').read_text().replace(str(ROOT/'OpenHydroQual/resources'),str(a.source/'resources'))
        (folder/'control.ohq').write_text(text)
        cmd=[str(test),str(a.source/'resources')+'/',str(folder)+'/',str(folder/'control.ohq'),'-']
        with (folder/'test.log').open('w') as log:
            result=subprocess.run(cmd,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT)
        outcomes.append(dict(control=folder.name,exit_code=result.returncode,command=cmd))
        print(folder.name,result.returncode,flush=True)
    if a.initial_rainfall:
        folder=a.output/'rainfall_initial';folder.mkdir()
        text=a.initial_rainfall.read_text()
        (folder/'control.ohq').write_text(text)
        (folder/'rainfall.csv').write_bytes((a.initial_rainfall.parent/'rainfall.csv').read_bytes())
        cmd=[str(test),str(a.source/'resources')+'/',str(folder)+'/',str(folder/'control.ohq'),'--initial']
        with (folder/'test.log').open('w') as log:
            result=subprocess.run(cmd,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT)
        outcomes.append(dict(control=folder.name,exit_code=result.returncode,command=cmd))
        print(folder.name,result.returncode,flush=True)
    (a.output/'results.json').write_text(json.dumps(dict(build_commands=commands,outcomes=outcomes),indent=2)+'\n')
    if any(x['exit_code'] for x in outcomes):raise SystemExit('Native derivative checks failed; see test logs.')

if __name__=='__main__':main()
