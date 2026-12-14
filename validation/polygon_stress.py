"""Offline stress audits; no replacement Python production flow solver."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path

from hydrology.column import DEFAULT, ENGINE, ROOT, BINARY, initial_pressure, native_settings, run_engine
from hydrology.polygon_flux import reconstruction


def operator_audit(mesh):
    """Assemble constant-K=1, unit volumetric capacity dH/dt=A H for sign checks.

    Negative off-diagonal A_ij is a constructive positivity counterexample:
    H=e_j has H_i=0 but dH_i/dt=A_ij<0. No time integration is done here.
    """
    geometry=reconstruction(mesh);n=len(mesh['cells'])
    gradients=[[[0.]*n for _ in range(2)] for _ in range(n)]
    for face in geometry['faces']:
        a,b=face['cells']
        for k in (a,b):
            cell=geometry['cells'][k];degree=cell['degree']
            for axis,(xx,xz) in enumerate([(cell['ls_xx'],cell['ls_xz']),
                                           (cell['ls_xz'],cell['ls_zz'])]):
                value=(xx*face['ls_dx']+xz*face['ls_dz'])/degree
                gradients[k][axis][b]+=value;gradients[k][axis][a]-=value
    operator=[[0.]*n for _ in range(n)]
    for face in geometry['faces']:
        a,b=face['cells'];scale=face['face_area']/face['normal_distance']
        flux=[scale*(face['tangent_x']*(gradients[a][0][j]+gradients[b][0][j])/2+
                     face['tangent_z']*(gradients[a][1][j]+gradients[b][1][j])/2) for j in range(n)]
        flux[a]+=scale;flux[b]-=scale
        for j,value in enumerate(flux):
            operator[a][j]-=value/mesh['cells'][a]['area_m2']
            operator[b][j]+=value/mesh['cells'][b]['area_m2']
    negative=[(v,i,j) for i,row in enumerate(operator) for j,v in enumerate(row) if i!=j and v< -1e-9]
    neighbours=[{k} for k in range(n)]
    for face in geometry['faces']:
        a,b=face['cells'];neighbours[a].add(b);neighbours[b].add(a)
    nonlocal_entries=[(i,j,v) for i,row in enumerate(operator) for j,v in enumerate(row)
                      if j not in neighbours[i] and abs(v)>1e-9]
    witness=min(negative) if negative else None
    constant_error=max(abs(math.fsum(row)) for row in operator)
    conservation_error=max(abs(math.fsum(mesh['cells'][i]['area_m2']*operator[i][j]
                                         for i in range(n))) for j in range(n))
    return dict(scope='Constant-K sealed linear operator, no rainfall, unit volumetric head capacity',
                operator_per_day=operator,negative_off_diagonals=len(negative),
                nonnegative_off_diagonals=not negative,
                constant_head_residual_per_day=constant_error,
                volume_weighted_conservation_residual=conservation_error,
                outside_one_hop_entries=len(nonlocal_entries),
                maximum_outside_one_hop_coefficient_per_day=max((abs(v) for _,_,v in nonlocal_entries),default=0.),
                witness=None if witness is None else dict(receiver_cell=witness[1],donor_cell=witness[2],
                                                         initial_receiver_head_derivative_per_day=witness[0]))


def native_extremum_check(folder,mesh,audit=None,*,step_seconds=15):
    """Stock linear Groundwater storage + corrected JSON links, sealed spike test."""
    audit=operator_audit(mesh) if audit is None else audit
    if step_seconds not in (15,30):raise ValueError('Use a 15- or 30-second linear benchmark step.')
    # Orthogonal meshes supply a positive control with a pulse in cell zero.
    donor=audit['witness']['donor_cell'] if audit['witness'] is not None else 0
    receiver=audit['witness']['receiver_cell'] if audit['witness'] is not None else None
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    soil=copy.deepcopy(json.loads((ENGINE/'resources/groundwater.json').read_text())['Groundwater cell'])
    components=json.loads((ROOT/'components/polygon_flux.json').read_text())
    for name in ['ls_xx','ls_xz','ls_zz','gradient_x','gradient_z']:
        soil[name]=copy.deepcopy(components['Polygon Gradient Probe'][name])
    link=copy.deepcopy(components['Polygon Corrected Flux Probe'])
    link['flow']['expression']='darcy_flux';link['flow']['applylimit']='true'
    template=folder/'linear_groundwater_components.json'
    template.write_text(json.dumps({'Polygon Linear Groundwater':soil,'Polygon Linear Flux':link},indent=2)+'\n')
    geometry=reconstruction(mesh)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',f'addtemplate;filename={template}']
    baseline=1.;spike=.001;initial_storage=[]
    for k,cell in enumerate(mesh['cells']):
        height=max(p[1] for p in cell['polygon_m'])-min(p[1] for p in cell['polygon_m'])
        moisture=.4+(spike if k==donor else 0.)
        initial_storage.append(moisture*cell['area_m2'])
        fields=','.join(f'{key}={geometry["cells"][k][key]:.17g}' for key in ['ls_xx','ls_xz','ls_zz'])
        lines.append(f'create block;type=Polygon Linear Groundwater,name=Cell{k},area={cell["area_m2"]/height:.17g},'
                     f'depth={height:.17g},bottom_elevation={baseline-height:.17g},specific_storage=1,'
                     f'porosity=0.4,hydraulic_conductivity=1,moisture_content={moisture:.17g},{fields}')
        for name,quantity in [('head','head'),('storage','Storage')]:
            lines.append(f'create observation;type=Observation,name={name}_{k},object=Cell{k},expression={quantity},'
                         'observed_data=,error_structure=normal,error_standard_deviation=1')
    for k,face in enumerate(geometry['faces']):
        a,b=face['cells'];fields=','.join(f'{key}={face[key]:.17g}' for key in
            ['ls_dx','ls_dz','tangent_x','tangent_z','normal_distance','face_area'])
        lines.append(f'create link;type=Polygon Linear Flux,name=Face{k},from=Cell{a},to=Cell{b},conductivity=1,{fields}')
        for name,quantity in [('flow','flow'),('unlimited','darcy_flux')]:
            lines.append(f'create observation;type=Observation,name={name}_{k},object=Face{k},expression={quantity},'
                         'observed_data=,error_structure=normal,error_standard_deviation=1')
    # Specialized one-minute linear benchmark; 15-second maximum steps.
    spec=dict(DEFAULT,duration_h=1/60,solver_step_h=step_seconds/3600)
    lines.extend(native_settings(spec,centred=True))
    lines.extend(['setvalue;object=system,quantity=jacobian_assembly,value=Full',
                  'setvalue;object=system,quantity=update_jacobian_every_iteration,value=Yes',
                  'setvalue;object=system,quantity=nr_tolerance,value=1e-12'])
    model=folder/'linear_extremum.ohq';model.write_text('\n'.join(lines)+'\n')
    raw=run_engine(folder,model);times=[t for t,_ in raw.get('head_0',[])]
    if (len(times)<2 or abs(times[-1]-1/60)>1e-8 or any(b<=a for a,b in zip(times,times[1:])) or
            any([t for t,_ in values]!=times for values in raw.values()) or
            any(not math.isfinite(v) for values in raw.values() for _,v in values)):
        raise ValueError('Incomplete/non-finite linear benchmark output.')
    placeholders=all(abs(values[0][1])<1e-14 for values in raw.values())
    for k in range(len(mesh['cells'])):
        for name,value in [('head',baseline+(spike if k==donor else 0.)),('storage',initial_storage[k])]:
            if not placeholders and abs(raw[f'{name}_{k}'][0][1]-value)>1e-8:raise ValueError('Unexpected initial linear state.')
            raw[f'{name}_{k}'][0]=(0.,value)
    minimum=min(v for name,values in raw.items() if name.startswith('head_') for _,v in values)
    initial_total=math.fsum(initial_storage)
    balance=max(abs(math.fsum(raw[f'storage_{k}'][i][1] for k in range(len(mesh['cells'])))-initial_total) for i in range(len(times)))
    limiter=max(abs(v-raw[f'flow_{k}'][i][1]) for k in range(len(geometry['faces']))
                for i,(_,v) in enumerate(raw[f'unlimited_{k}']) if i)
    be_head_error=0.
    for i in range(1,len(times)):
        dt=(times[i]-times[i-1])/24
        heads=[raw[f'head_{k}'][i][1] for k in range(len(mesh['cells']))]
        for k,row in enumerate(audit['operator_per_day']):
            change=heads[k]-raw[f'head_{k}'][i-1][1]
            be_head_error=max(be_head_error,abs(change-dt*math.fsum(a*h for a,h in zip(row,heads))))
    return dict(scope='Native stock Groundwater linear-diffusion counterexample; not a Richards/rainfall experiment',
                donor_cell=donor,receiver_cell=receiver,baseline_head_m=baseline,spike_m=spike,
                maximum_step_seconds=step_seconds,
                minimum_head_m=minimum,undershoot_m=baseline-minimum,
                lower_bound_violated=minimum<baseline-1e-9,water_balance_residual_m3=balance,
                maximum_limiter_rate_change_m3_day=limiter,raw=raw,
                maximum_independent_BE_head_residual_m=be_head_error,
                model_sha256=hashlib.sha256(model.read_bytes()).hexdigest())


def stress_summary(result):
    """Separate completion/accounting, constitutive checks and extremum screens."""
    if result.get('state')=='failed' or 'raw' not in result:
        return dict(state='failed',accounting_passed=False,error=result.get('error','No native state history.'))
    raw=result['raw'];spec=result['spec'];mesh=result['mesh']
    try:
        times=[t for t,_ in raw['storage_0']]
        valid=(len(times)>1 and abs(times[0])<1e-10 and abs(times[-1]-spec['duration_h'])<1e-7 and
               all(b>a for a,b in zip(times,times[1:])) and
               all([t for t,_ in values]==times for values in raw.values()) and
               all(math.isfinite(t) and math.isfinite(v) for values in raw.values() for t,v in values))
    except (KeyError,TypeError,ValueError):valid=False
    if not valid:
        return dict(state='failed',accounting_passed=False,error='Non-finite, incomplete or misaligned native history.')
    retention_error=0.;storage_error=0.;head_error=0.;compression_count=0;count=0
    pressures=[];heads=[]
    smallest=min(mesh['cells'],key=lambda c:c['area_m2'])['id']
    for c in mesh['cells']:
        k=c['id']
        for i,(_,theta) in enumerate(raw[f'theta_{k}']):
            pressure=raw[f'pressure_{k}'][i][1];head=raw[f'head_{k}'][i][1]
            retention_error=max(retention_error,abs(pressure-initial_pressure(dict(spec,initial_theta=theta))))
            head_error=max(head_error,abs(head-c['centroid_m'][1]-pressure))
            storage_error=max(storage_error,abs(raw[f'storage_{k}'][i][1]-c['area_m2']*theta))
            compression_count+=((theta-spec['theta_res'])/(spec['theta_sat']-spec['theta_res'])>.999)
            count+=1;pressures.append(pressure);heads.append(head)
    initial_heads=[raw[f'head_{c["id"]}'][0][1] for c in mesh['cells']]
    boundary_heads=[f['face_z'] for f in result['boundary_roles'] if f['role']=='reviewed_rainfall']
    lo=min(initial_heads+boundary_heads);hi=max(initial_heads+boundary_heads)
    checks=dict(storage_volume_theta=storage_error<1e-10,head_decomposition=head_error<1e-8,
                native_retention=retention_error<1e-8)
    return dict(state='completed',accounting_passed=result['passed'],constitutive_checks=checks,
                constitutive_checks_passed=all(checks.values()),pressure_range_m=[min(pressures),max(pressures)],
                total_head_range_m=[min(heads),max(heads)],compressed_cell_states=compression_count,
                cell_states_checked=count,retention_max_error_m=retention_error,
                storage_max_error_m3=storage_error,head_decomposition_error_m=head_error,
                global_head_screen=dict(scope='Advisory envelope of initial heads and zero-pressure surface elevations',
                    reference_bounds_m=[lo,hi],lower_excursion_m=max(0.,lo-min(heads)),upper_excursion_m=max(0.,max(heads)-hi)),
                smallest_cell=dict(cell=smallest,area_m2=mesh['cells'][smallest]['area_m2'],
                                   box_fraction=mesh['cells'][smallest]['box_fraction'],
                                   theta_range=[min(v for _,v in raw[f'theta_{smallest}']),max(v for _,v in raw[f'theta_{smallest}'])]),
                limiter=result.get('internal_limiter',{'observed':False}))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result',type=Path)
    parser.add_argument('--operator',action='store_true',help='Audit constant-K geometry operator instead of a saved trajectory')
    parser.add_argument('--native-witness',action='store_true',help='Also run the sealed linear native counterexample')
    parser.add_argument('--columns',type=int,default=4)
    parser.add_argument('--layers',type=int,default=7)
    parser.add_argument('--step-seconds',type=int,choices=[15,30],default=15)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    folder=args.output.parent/(args.output.stem+'_files')
    if args.output.exists() or folder.exists():parser.error('Choose a new output path; prior results are preserved.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    try:
        source=args.result.read_bytes();payload=json.loads(source)
        if args.operator or args.native_witness:
            from validation.polygon_mesh import preflight
            mesh=payload.get('mesh') or preflight(payload['polygon_m'],args.columns,args.layers,convex_cells=True)
            result=operator_audit(mesh)
            if args.native_witness:result['native_witness']=native_extremum_check(folder,mesh,result,step_seconds=args.step_seconds)
        else:result=stress_summary(payload)
        result.update(source_sha256=hashlib.sha256(source).hexdigest(),
                      audit_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        if args.native_witness:
            paths=['validation/polygon_stress.py','hydrology/polygon_flux.py','validation/polygon_mesh.py',
                   'hydrology/column.py','components/polygon_flux.json','OpenHydroQual/resources/groundwater.json']
            result['provenance']=dict(binary_sha256=hashlib.sha256(BINARY.read_bytes()).hexdigest(),
                build=json.loads((BINARY.parent/'build.json').read_text()),
                source_sha256={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in paths})
    except Exception as error:
        args.output.write_text(json.dumps(dict(state='failed',error=str(error)),indent=2)+'\n')
        raise
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':main()
