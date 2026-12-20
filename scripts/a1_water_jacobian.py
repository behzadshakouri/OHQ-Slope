"""Explicit candidate-only A1 initial residual audit; no production engine edits."""
import argparse
import copy
import json
import os
from pathlib import Path
import shlex
import subprocess

from hydrology.column import ROOT
from hydrology.a1_material import reference
from hydrology.a1_tensor_frozen import prepare
from validation.a1_operator import assemble
from validation.reference_history import sha256, write_json

SOURCE_HEAD='d6dc823bdcbf4c5761b4541ac2992b3c8a522e1e'
TEMPLATES={'components/a1_reference_soil.json':'d12e7506f4b1074405e546e0c0d22c68dd04717aa6490c99cf21d4cb229621aa',
           'components/a1_tensor_frozen.json':'ae8fa5d7d81d9f8df7df59bb77f814d46c2cac322cd23e8bdaa53f50d74d5f8f'}


def render(folder, source, mesh, variant):
    """Use original Soil storage/head/K laws, plus reviewed dynamic LS quantities."""
    if any(sha256(ROOT/name)!=digest for name,digest in TEMPLATES.items()):
        raise ValueError('Unreviewed A1 template bytes; candidate profile refused.')
    soil=copy.deepcopy(json.loads((ROOT/'components/a1_reference_soil.json').read_text())['A1 Reference Soil'])
    probes=json.loads((ROOT/'components/a1_tensor_frozen.json').read_text())
    gradient=probes['A1 Layer Gradient Probe']
    for name,value in gradient.items():
        if name not in soil:soil[name]=copy.deepcopy(value)
    # One shared material profile drives both r(z) and actual conductivity.
    soil['layer_multiplier']=dict(type='expression',expression='material_multiplier',unit='')
    soil['description']='Offline applied A1 candidate derivative control; actual Soil storage law'
    link=copy.deepcopy(probes['A1 Layer Tensor Flux Probe'])
    link['flow']['expression']='darcy_flux'
    template=folder/'a1_applied_components.json'
    write_json(template,{'A1 Applied Soil':soil,'A1 Applied Tensor Flux':link})
    basis=prepare(mesh,variant)
    lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={template}']
    initial=[]
    for i,cell in enumerate(mesh['cells']):
        material=variant['regions'][cell['material_region_id']]['native_material']
        pressure=10-cell['centroid_m'][1]
        if pressure<=1:raise ValueError('Saturated derivative control must stay away from transition.')
        water=reference(pressure,material)['water_content'];initial.append(cell['area_m2']*water)
        values={k:v for k,v in material.items() if k!='layer_multiplier'}
        values.update(area=cell['area_m2'],depth=1,centroid_elevation=cell['centroid_m'][1],initial_water_content=water,x_coordinate=cell['centroid_m'][0])
        for j in range(4):values.update({f'material_{j}':basis['multipliers'][j],f'r_length_{j}':basis['lengths'][i][j],f'region_mask_{j}':int(cell['material_region_id']==j)})
        lines.append(f'create block;type=A1 Applied Soil,name=Cell{i},'+','.join(f'{key}={value:.17g}' for key,value in values.items()))
    for i,face in enumerate(basis['faces']):
        a,b=face['cells'];values={k:face[k] for k in ('direction_x','distance_s','distance_e','face_area','tangent_x','tangent_z')}
        lines.append(f'create link;type=A1 Applied Tensor Flux,name=Face{i},from=Cell{a},to=Cell{b},'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
    settings=dict(simulation_start_time=0,simulation_end_time=1/86400,initial_time_step=1/86400,
                  nr_tolerance=1e-12,n_threads=1,make_timeseries_uniform='No',record_results='No',
                  write_solution_details='No',water_jacobian_assembly='Full',maximum_time_allowed=120)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'a1_applied.ohq';model.write_text('\n'.join(lines)+'\n')
    a=assemble(mesh,variant);c=a['capacity_m2'];n=len(c)
    expected=[[-c[i]*a['operator_per_day'][i][j]/c[j] for j in range(n)] for i in range(n)]
    (folder/'expected.txt').write_text(str(n)+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in expected)+'\n'+' '.join(format(v,'.17g') for v in initial)+'\n')
    write_json(folder/'initial.json',dict(storage_m3=initial,head_m=10.,capacity_m2=c,operator_per_day=a['operator_per_day']))
    return model


def object_names(makefile):
    logical=makefile.replace('\\\n',' ').splitlines()
    assignment=next(line.split('=',1)[1] for line in logical if line.startswith('OBJECTS ') and '=' in line)
    names=shlex.split(assignment)
    if not names or any(not name.endswith('.o') for name in names):
        raise ValueError('Invalid candidate object assignment.')
    return names


def build_harness(source,build,output):
    if subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()!=SOURCE_HEAD or subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Require explicit clean reviewed candidate source.')
    jsoncpp=subprocess.check_output(['git','-C',str(source/'jsoncpp'),'rev-parse','HEAD'],text=True).strip()
    if jsoncpp!='ca98c98457b1163cca1f7d8db62827c115fec6d1':raise ValueError('Wrong candidate jsoncpp.')
    with (output/'make_check.log').open('w') as log:
        subprocess.run(['make','-q'],cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    text=(build/'Makefile').read_text();lines=text.splitlines()
    keys=['DEFINES','CXXFLAGS','INCPATH','LFLAGS','LIBS','LINK','CXX']
    flags={k:next(s.split('=',1)[1].strip() for s in lines if s.startswith(k+' ')) for k in keys}
    objects=[(build/name).resolve() for name in object_names(text) if name!='main.o']
    compiler_flags=shlex.split(flags['CXXFLAGS'].replace('$(DEFINES)',flags['DEFINES'])+' '+flags['INCPATH'])
    obj=output/'a1_harness.o';binary=output/'a1_native_jacobian'
    commands=[[flags['CXX'],*compiler_flags,'-c',str(ROOT/'scripts/native/a1_water_jacobian.cpp'),'-o',str(obj)],
              [flags['LINK'],*shlex.split(flags['LFLAGS']),'-o',str(binary),str(obj),*[str(f) for f in objects],*shlex.split(flags['LIBS'].replace('$(SUBLIBS)',''))]]
    with (output/'build.log').open('w') as log:
        for command in commands:subprocess.run(command,cwd=build,stdout=log,stderr=subprocess.STDOUT,check=True)
    tracked=subprocess.check_output(['git','-C',str(source),'ls-files','-z'],text=True).split('\0')
    return binary,dict(source=str(source),source_head=SOURCE_HEAD,jsoncpp_head=jsoncpp,make_up_to_date=True,
                       source_sha256={f:sha256(source/f) for f in tracked if f and (source/f).is_file()},
                       object_sha256={str(f):sha256(f) for f in objects},binary_sha256=sha256(binary),
                       harness_sha256=sha256(ROOT/'scripts/native/a1_water_jacobian.cpp'),runner_sha256=sha256(__file__),
                       template_sha256=TEMPLATES,build_commands=commands)


def read_matrix(path):
    import numpy as np
    with path.open() as f:
        n,dt=f.readline().split();matrix=np.loadtxt(f)
    if matrix.shape!=(int(n),int(n)) or not np.isfinite(matrix).all():raise ValueError('Invalid native matrix.')
    return matrix,float(dt)


def study(source,build,registration,derivative,output):
    import numpy as np
    source,build,registration,derivative,output=[Path(p).resolve() for p in (source,build,registration,derivative,output)]
    case=json.loads(registration.read_text());derived=json.loads(derivative.read_text())
    hashes=dict(registration=sha256(registration),derivative=sha256(derivative))
    if case.get('schema')!='ohq-slope.a1-registration.v1' or derived.get('schema')!='ohq-slope.a1-mesh-derivative.v1' or derived['source_registration_sha256']!=hashes['registration'] or not derived['passed']:
        raise ValueError('Matching reviewed registrations required.')
    output.mkdir(parents=True,exist_ok=False)
    binary,provenance=build_harness(source,build,output);provenance['inputs']=hashes
    write_json(output/'provenance.json',provenance);records=[]
    for family,grids in [('original',case['grids']),('agglomerated',derived['grids'])]:
        grid=next(g for g in grids if g.get('id',g.get('source_grid_id'))=='x24_bands4')
        for step in (1e-6,1e-7,1e-8):
            folder=output/f'{family}_{step:g}';folder.mkdir()
            model=render(folder,source,grid['mesh'],case['variants']['full'])
            if sha256(binary)!=provenance['binary_sha256']:raise ValueError('Candidate harness changed.')
            command=[str(binary),str(source/'resources')+'/',str(folder)+'/',str(model),str(folder/'expected.txt'),str(folder/'matrix.txt'),str(step)]
            result=dict(family=family,relative_step=step,command=command,model_sha256=sha256(model),component_sha256=sha256(folder/'a1_applied_components.json'))
            try:
                with (folder/'native.log').open('w') as log:
                    process=subprocess.run(command,cwd=folder,env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},stdout=log,stderr=subprocess.STDOUT,timeout=125)
                result['exit_code']=process.returncode
                lines=(folder/'native.log').read_text().splitlines()
                result['native']=json.loads(next(s[7:] for s in lines if s.startswith('RESULT ')))
                j,dt=read_matrix(folder/'matrix.txt');endpoint,_=read_matrix(folder/'matrix.txt.endpoint')
                initial=json.loads((folder/'initial.json').read_text());c=np.array(initial['capacity_m2']);a=np.array(initial['operator_per_day'])
                native_a=-(j-np.eye(len(c))/dt)*c[None,:]/c[:,None]
                eig=np.linalg.eigvals(native_a);scale=float(np.max(np.sum(np.abs(a),axis=1)))
                # Confirm the qualitative positive/nonpositive spectrum against the predeclared norm threshold.
                expected_positive=float(max(np.linalg.eigvals(a).real))>1e-10*scale
                native_positive=float(max(eig.real))>1e-10*scale
                result.update(native_operator_max_error_per_day=float(np.max(np.abs(native_a-a))),
                              native_largest_eigenvalue_real_per_day=float(max(eig.real)),
                              native_positive_mode=native_positive,expected_positive_mode=expected_positive,
                              endpoint_full_max_difference=float(np.max(np.abs(endpoint-j))),
                              passed=process.returncode==0 and result['native']['passed'] and native_positive==expected_positive)
            except (subprocess.TimeoutExpired,ValueError,StopIteration,OSError) as error:
                result.update(passed=False,error=str(error))
            records.append(result);write_json(folder/'result.json',result);write_json(output/'results.json',records)
            print(family,step,result.get('passed'),flush=True)
    unchanged=hashes==dict(registration=sha256(registration),derivative=sha256(derivative)) and all(sha256(source/f)==digest for f,digest in provenance['source_sha256'].items())
    summary=dict(passed=all(r['passed'] for r in records) and unchanged,source_unchanged=unchanged,records=records,
                 scope='Initial applied A1 Soil/tensor derivatives only; no time integration or physical validation',ready_for_native_forward=False)
    write_json(output/'summary.json',summary);return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','derivative','output'):parser.add_argument('--'+key,type=Path,required=True)
    args=parser.parse_args();r=study(args.source,args.build,args.registration,args.derivative,args.output)
    if not r['passed']:raise SystemExit('Native audit failed; artifacts retained.')


if __name__=='__main__':main()
