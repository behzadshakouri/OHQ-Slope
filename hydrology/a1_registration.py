"""Source-version-guarded A1 hydrology registration; no external code execution."""
import ast
import json
import math
from pathlib import Path

from hydrology.a1_material import DEFAULT,from_a1_parameters,reference
from validation.external_cases import A1_CASE
from validation.polygon_mesh import area_centroid,preflight,rectangle_clip
from validation.reference_history import sha256

AUDITED_SOLVER_SHA256='c64cedf2073d2e5d4f64959755e659999b2cbb8ea79bba62ebcc2bff7d74d623'
AUDITED_DRIVER_SHA256='0a716714a32b2fa8f08d12874439910d63fb4094faaf6487b3b79163565c501b'
GRIDS=((8,2),(16,3),(24,4))


def literal(node,env):
    if isinstance(node,ast.Constant):return node.value
    if isinstance(node,ast.Name) and node.id in env:return env[node.id]
    if isinstance(node,(ast.List,ast.Tuple)):
        return [literal(n,env) for n in node.elts]
    if isinstance(node,ast.Dict):return {literal(k,env):literal(v,env) for k,v in zip(node.keys,node.values)}
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
        value=literal(node.operand,env);return -value if isinstance(node.op,ast.USub) else value
    if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult,ast.Div)):
        a,b=literal(node.left,env),literal(node.right,env)
        if isinstance(node.op,ast.Add):return a+b
        if isinstance(node.op,ast.Sub):return a-b
        return a*b if isinstance(node.op,ast.Mult) else a/b
    raise ValueError('Unsupported nonliteral source metadata; no supplied code is executed.')


def metadata(source):
    source=Path(source).resolve()
    files={name:source/name for name in ('richards2d.py','validate.py','params_A1.json')}
    hashes={name:sha256(path) for name,path in files.items()}
    if hashes['richards2d.py']!=AUDITED_SOLVER_SHA256 or hashes['validate.py']!=AUDITED_DRIVER_SHA256:
        raise ValueError('Unaudited A1 source version: review the mapping before registering new code.')
    tree=ast.parse(files['richards2d.py'].read_text());env={}
    wanted={'H','XS','XR','gw','a_vg','n_vg','m_vg','xi','Sr','Ss_sat','SENS'}
    for stmt in tree.body:
        if not isinstance(stmt,ast.Assign) or len(stmt.targets)!=1:continue
        target=stmt.targets[0]
        if isinstance(target,ast.Name) and target.id in wanted:env[target.id]=literal(stmt.value,env)
        elif isinstance(target,ast.Tuple) and all(isinstance(v,ast.Name) for v in target.elts):
            names=[v.id for v in target.elts]
            if set(names)<=wanted:env.update(zip(names,literal(stmt.value,env)))
    if set(env)!=wanted:raise ValueError('Missing audited geometry/material metadata.')
    mesh=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='mesh')
    ranges=[]
    for n in ast.walk(mesh):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='linspace':
            ranges.append([literal(n.args[0],env),literal(n.args[1],env)])
    left=next(a for a,b in ranges if b==env['XS'] and 0<a<env['XS'])
    right=next(b for a,b in ranges if a==env['XS'] and env['XS']<b<env['XR'])
    solve=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='solve')
    defaults={arg.arg:node for arg,node in zip(solve.args.args[-len(solve.args.defaults):],solve.args.defaults)}
    env.update(x_min=left,x_max=right,Ss=literal(defaults['Ss'],env),yb=literal(defaults['yb'],env),duration_h=literal(defaults['T'],env))
    if not all(math.isclose(a,b,rel_tol=0,abs_tol=1e-12) for a,b in [
            (env['a_vg'],DEFAULT['alpha']),(env['n_vg'],DEFAULT['n']),
            (env['m_vg'],DEFAULT['m']),(env['xi'],DEFAULT['L']),
            (env['Sr'],DEFAULT['residual_saturation']),(env['Ss_sat'],DEFAULT['maximum_saturation']),
            (env['Ss'],DEFAULT['specific_storage'])]):
        raise ValueError('Source material constants do not match the verified native bridge.')
    parameters=json.loads(files['params_A1.json'].read_text())
    if set(parameters)!={'full','split'}:raise ValueError('Require explicit full/split fits.')
    for name,p in parameters.items():
        if set(p)!={'Ks','Ka','por','psi0','layers','hp'}:raise ValueError('Unexpected A1 calibrated parameter fields.')
        values=[p['Ks'],p['Ka'],p['por'],p['psi0'],p['hp'],*p['layers']]
        if (len(p['layers'])!=3 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values)
                or p['psi0']<=0 or p['hp']<0 or any(v<=0 for v in p['layers'])):
            raise ValueError('Invalid source parameter values.')
        from_a1_parameters(p)
    if any(sha256(files[name])!=digest for name,digest in hashes.items()):raise ValueError('Source changed during metadata read.')
    return env,parameters,hashes


def segment(a,b,n):return [a+(b-a)*i/n for i in range(n+1)]


def polygon(meta):
    h,xs,xr,left,right=[meta[k] for k in ('H','XS','XR','x_min','x_max')]
    return [[left,left*h/xr],[left,left*h/xs],[xs,h],[right,h],[right,right*h/xr]]


def boundary_role(face,m):
    a,b=face['endpoints_m'];tol=1e-9
    if all(abs(p[0]-m['x_min'])<tol for p in (a,b)):return 'left_truncated_seepage'
    if all(abs(p[0]-m['x_max'])<tol for p in (a,b)):return 'right_sealed'
    if all(abs(p[1]-m['H'])<tol and p[0]>=m['XS']-tol for p in (a,b)):return 'crest_rain_with_head_cap'
    if all(abs(p[1]-p[0]*m['H']/m['XS'])<tol and p[0]<=m['XS']+tol for p in (a,b)):return 'slope_seepage'
    if all(abs(p[1]-p[0]*m['H']/m['XR'])<tol for p in (a,b)):return 'inclined_base_sealed'
    raise ValueError('Unclassified physical boundary segment.')


def register(source):
    source=Path(source).resolve();m,parameters,hashes=metadata(source)
    domain=polygon(m);area=area_centroid(domain)[0];width=1.;rain=.030
    bottom=m['x_min']*m['H']/m['XR'];bands=[bottom,2.5,*m['yb'],m['H']]
    if any(b<=a for a,b in zip(bands,bands[1:])):raise ValueError('Invalid material-band geometry.')
    region_polygons=[rectangle_clip(domain,m['x_min'],m['x_max'],a,b) for a,b in zip(bands,bands[1:])]
    region_areas=[area_centroid(p)[0] for p in region_polygons]
    if abs(math.fsum(region_areas)-area)>1e-10:raise ValueError('Physical material regions do not partition the domain.')
    variants={}
    for name,p in parameters.items():
        initial_head=-p['psi0']/m['gw'];native=from_a1_parameters(p)
        w0=reference(initial_head,native)['water_content']
        variants[name]=dict(source_parameters=p,initial_pressure_head_m=initial_head,initial_water_content=w0,
            initial_storage_m3=area*width*w0,crest_pressure_cap_m=p['hp'],
            regions=[dict(id=j,z_bounds_m=[a,b],polygon_m=poly,area_m2=reg_area,
                          native_material=from_a1_parameters(p,mult))
                     for j,(a,b,poly,reg_area,mult) in enumerate(zip(bands,bands[1:],region_polygons,region_areas,[*p['layers'],1.]))])
    grids=[]
    for nx,sub in GRIDS:
        first=max(1,int(.4*nx));xe=segment(m['x_min'],m['XS'],first)[:-1]+segment(m['XS'],m['x_max'],nx-first)
        ze=[]
        for a,b in zip(bands,bands[1:]):ze.extend(segment(a,b,sub)[:-1])
        ze.append(bands[-1]);nz=len(ze)-1
        mesh=preflight(domain,nx,nz,m['SENS'],x_edges=xe,z_edges=ze,convex_cells=True)
        if not mesh['within_cell_budget']:raise ValueError('Registration grid exceeds unchanged 300-cell budget.')
        for cell in mesh['cells']:
            overlaps=[area_centroid(rectangle_clip(cell['polygon_m'],m['x_min'],m['x_max'],a,b))[0] for a,b in zip(bands,bands[1:])]
            owners=[j for j,v in enumerate(overlaps) if v>1e-11]
            if len(owners)!=1 or abs(math.fsum(overlaps)-cell['area_m2'])>1e-10:raise ValueError('Cell mixes or loses physical materials.')
            cell['material_region_id']=owners[0]
        budgets={role:0. for role in ('left_truncated_seepage','right_sealed','crest_rain_with_head_cap','slope_seepage','inclined_base_sealed')}
        for face in mesh['boundary_faces']:
            face['role']=boundary_role(face,m);budgets[face['role']]+=face['length_m']
        geometric_rain=rain*width*math.fsum(f['horizontal_projection_m'] for f in mesh['boundary_faces'] if f['role']=='crest_rain_with_head_cap')
        extra=rain*width*(m['XR']-m['x_max'])/2
        source_rain=rain*width*(m['XR']-m['XS']-(m['XR']-m['x_max'])/2)
        if abs(geometric_rain+extra-source_rain)>1e-12:raise ValueError('Source rain budget is not closed.')
        storage={}
        for name,v in variants.items():
            total=math.fsum(c['area_m2']*width*v['initial_water_content'] for c in mesh['cells'])
            if abs(total-v['initial_storage_m3'])>1e-10:raise ValueError('Partition initial storage differs from registered physical state.')
            storage[name]=total
        grids.append(dict(id=f'x{nx}_bands{sub}',mesh=mesh,boundary_lengths_m=budgets,
                          initial_storage_partition_m3=storage,geometric_crest_rain_m3_h=geometric_rain,
                          extra_corner_source_m3_h=extra,source_reference_rain_m3_h=source_rain))
    geometric=rain*width*(m['x_max']-m['XS']);extra=rain*width*(m['XR']-m['x_max'])/2
    result=dict(schema='ohq-slope.a1-registration.v1',case_id=A1_CASE,hydrology_only=True,
        preflight_only=True,ready_for_native_forward=False,source=str(source),source_sha256=hashes,
        source_metadata=m,unit_width_m=width,polygon_m=domain,physical_area_m2=area,
        ideal_untruncated_area_m2=m['H']*(m['XR']-m['XS'])/2,variants=variants,grids=grids,
        rainfall=dict(intensity_m_h=rain,intensity_m_day=24*rain,duration_h=m['duration_h'],
            default_comparison_convention='source_reference_geometric_crest_plus_lumped_corner_source',
            geometric_crest_only_m3_h=geometric,source_lumped_corner_m3_h=extra,
            corner_position_m=[m['x_max'],m['H']],source_reference_m3_h=geometric+extra,
            ideal_untruncated_crest_m3_h=rain*width*(m['XR']-m['XS']),
            interpretation='Extra is the audited FEM nodal truncated-wedge term; do not silently replace it with uniform physical rain.'),
        observations=dict(physical_sensors_m=m['SENS'],available_source_pressure_sensors=['P2','P3','P4','P5'],
            pressure_kpa_per_head_m=m['gw'],source_comparison_operator='max(raw_head_m*9.81,0)',
            keep_raw_pressures=True,owner_mapping_only=True,pressure_interpolation_defined=False,
            P1='Physical location registered; source A1 pressure observation unavailable'),
        open_gates=['Affine/skew and nonlinear transient flux/gradient qualification',
            'Crest head cap, rainfall, source corner load and one-way seepage implementation/accounting',
            'Probe interpolation/operator checks, distinct from containing-cell ownership',
            'Native/refinement pressure histories and explicit N2d temporal pressure uncertainty',
            'Independent scenario/physical validation before FS calibration or predictive claims'],
        registration_sha256=sha256(__file__),mesh_preflight_sha256=sha256(Path(__file__).parents[1]/'validation/polygon_mesh.py'))
    if any(sha256(source/name)!=digest for name,digest in hashes.items()):raise ValueError('Source changed during registration.')
    result['source_unchanged']=True
    return result
