"""Native JSON layer-compatible LS gradients/tensor fluxes; applied flow disabled."""
import copy
import json
import math
from pathlib import Path

from hydrology.column import ROOT,ENGINE,BINARY,run_engine
from hydrology.polygon_flux import reconstruction
from validation.reference_history import sha256

TEMPLATE=ROOT/'components/a1_tensor_frozen.json'
FIELDS=dict(constant=(0.,0.,10.),horizontal=(1.,0.,10.),layer_vertical=(0.,1.,10.),mixed=(.3,-.2,10.))


def region_lengths(z,regions):
    if not math.isfinite(z) or not regions[0]['z_bounds_m'][0]-1e-10<=z<=regions[-1]['z_bounds_m'][1]+1e-10:
        raise ValueError('Centroid outside registered material bands.')
    return [max(0.,min(z,r['z_bounds_m'][1])-r['z_bounds_m'][0]) for r in regions]


def prepare(mesh,variant):
    regions=variant['regions']
    if len(regions)!=4 or [r['id'] for r in regions]!=list(range(4)):
        raise ValueError('Require four registered horizontal material bands.')
    materials=[r['native_material'] for r in regions]
    multipliers=[p['layer_multiplier'] for p in materials]
    base=materials[0]['K_sat_original'];aniso=materials[0]['aniso_ratio']
    if (any(v<=0 or not math.isfinite(v) for v in [*multipliers,base,aniso])
            or any(p['K_sat_original']!=base or p['aniso_ratio']!=aniso for p in materials)):
        raise ValueError('Unsupported tensor profile; require common positive Ks and Ka with layer multipliers.')
    lengths=[region_lengths(c['centroid_m'][1],regions) for c in mesh['cells']]
    coordinates=[[c['centroid_m'][0],sum(l/m for l,m in zip(ls,multipliers))] for c,ls in zip(mesh['cells'],lengths)]
    warped=copy.deepcopy(mesh)
    for cell,point in zip(warped['cells'],coordinates):cell['centroid_m']=point
    for face in warped['internal_faces']:
        face['endpoints_m']=[[x,sum(l/m for l,m in zip(region_lengths(z,regions),multipliers))] for x,z in face['endpoints_m']]
    # Reuse the geometry rank check only. Its transformed face areas/normals
    # are deliberately NOT used to construct physical tensor fluxes.
    reconstruction(warped)
    faces=[]
    for face in mesh['internal_faces']:
        a,b=face['cells'];u,v=[mesh['cells'][i]['centroid_m'] for i in (a,b)]
        p,q=face['endpoints_m'];length=math.dist(p,q);normal=[(q[1]-p[1])/length,-(q[0]-p[0])/length]
        delta=[v[i]-u[i] for i in (0,1)]
        if sum(n*d for n,d in zip(normal,delta))<0:normal=[-n for n in normal]
        if not (min(abs(normal[0]),abs(normal[1]))<1e-10 and max(abs(normal[0]),abs(normal[1]))>1-1e-10):
            raise ValueError('Current diagnostic requires Cartesian-normal internal faces; no off-axis tensor shortcut.')
        direction_x=int(abs(normal[0])>.5)
        if direction_x and mesh['cells'][a]['material_region_id']!=mesh['cells'][b]['material_region_id']:
            raise ValueError('A horizontal material jump cannot be assigned to a vertical face.')
        middle=[(p[i]+q[i])/2 for i in (0,1)]
        ds=sum(n*(f-c) for n,f,c in zip(normal,middle,u));de=sum(n*(c-f) for n,f,c in zip(normal,middle,v))
        dn=sum(n*d for n,d in zip(normal,delta))
        if min(ds,de)<=1e-12 or abs(ds+de-dn)>1e-10:raise ValueError('Invalid physical half-distance geometry.')
        faces.append(dict(cells=[a,b],normal=normal,direction_x=direction_x,distance_s=ds,distance_e=de,
                          face_area=length,tangent_x=delta[0]-dn*normal[0],tangent_z=delta[1]-dn*normal[1]))
    return dict(lengths=lengths,coordinates=coordinates,multipliers=multipliers,base=base,aniso=aniso,faces=faces)


def render_frozen(folder,mesh,variant,coefficients,observations=()):
    if len(coefficients)!=3 or any(not math.isfinite(v) for v in coefficients):
        raise ValueError('Three finite manufactured-field coefficients required.')
    if not mesh['within_cell_budget'] or len(mesh['cells'])>300:raise ValueError('Preserve the 300-cell limit.')
    basis=prepare(mesh,variant);a,b,c=coefficients
    heads=[a*x+b*r+c for x,r in basis['coordinates']]
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',f'addtemplate;filename={TEMPLATE}']
    for i,(cell,head,ls) in enumerate(zip(mesh['cells'],heads,basis['lengths'])):
        values=dict(head=head,x_coordinate=cell['centroid_m'][0],base_conductivity=basis['base'],aniso_ratio=basis['aniso'])
        for j in range(4):values.update({f'material_{j}':basis['multipliers'][j],f'r_length_{j}':ls[j],f'region_mask_{j}':int(cell['material_region_id']==j)})
        lines.append(f'create block;type=A1 Layer Gradient Probe,name=Cell{i},'+','.join(f'{key}={value:.17g}' for key,value in values.items()))
        for name in ('Storage','head','gradient_x','gradient_r','gradient_z'):
            lines.append(f'create observation;type=Observation,name={name}_{i},object=Cell{i},expression={name},observed_data=,error_structure=normal,error_standard_deviation=1')
    for i,face in enumerate(basis['faces']):
        source,target=face['cells'];values={key:face[key] for key in ('direction_x','distance_s','distance_e','face_area','tangent_x','tangent_z')}
        lines.append(f'create link;type=A1 Layer Tensor Flux Probe,name=Face{i},from=Cell{source},to=Cell{target},'+','.join(f'{key}={value:.17g}' for key,value in values.items()))
        for name in ('darcy_flux','uncorrected_flux'):
            lines.append(f'create observation;type=Observation,name={name}_{i},object=Face{i},expression={name},observed_data=,error_structure=normal,error_standard_deviation=1')
    lines.extend(observations)
    settings=dict(simulation_start_time=0,simulation_end_time=1e-6,initial_time_step=1e-6,max_timestep_increase_factor=1,
        minimum_timestep=1e-10,nr_tolerance=1e-12,maximum_time_allowed=120,make_timeseries_uniform='No',record_results='No',
        alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={key},value={value}' for key,value in settings.items())
    model=folder/'tensor_frozen.ohq';model.write_text('\n'.join(lines)+'\n')
    return model,basis,heads


def trial(folder,mesh,variant,field):
    if field not in FIELDS:raise ValueError('Unknown frozen field.')
    model,basis,heads=render_frozen(folder,mesh,variant,FIELDS[field])
    a,b,c=FIELDS[field]
    raw=run_engine(Path(folder).resolve(),model)
    expected_count=5*len(mesh['cells'])+2*len(basis['faces'])
    if len(raw)!=expected_count or any(abs(series[-1][0]-24e-6)>1e-10 for series in raw.values()):
        raise ValueError('Incomplete native frozen-field observations.')
    errors=dict(max_gradient_error=0.,max_flux_error_m3_day=0.,max_head_drift_m=0.,max_anchor_storage_drift_m3=0.)
    for i,cell in enumerate(mesh['cells']):
        m=basis['multipliers'][cell['material_region_id']]
        errors['max_head_drift_m']=max(errors['max_head_drift_m'],abs(raw[f'head_{i}'][-1][1]-heads[i]))
        errors['max_anchor_storage_drift_m3']=max(errors['max_anchor_storage_drift_m3'],abs(raw[f'Storage_{i}'][-1][1]-1))
        for name,target in [('gradient_x',a),('gradient_r',b),('gradient_z',b/m)]:
            errors['max_gradient_error']=max(errors['max_gradient_error'],abs(raw[f'{name}_{i}'][-1][1]-target))
    expected_flux=[];uncorrected_error=0.
    for i,face in enumerate(basis['faces']):
        region=mesh['cells'][face['cells'][0]]['material_region_id'];m=basis['multipliers'][region];nx,nz=face['normal']
        target=-face['face_area']*basis['base']*(basis['aniso']*m*a*nx+b*nz)
        expected_flux.append(target)
        errors['max_flux_error_m3_day']=max(errors['max_flux_error_m3_day'],abs(raw[f'darcy_flux_{i}'][-1][1]-target))
        uncorrected_error=max(uncorrected_error,abs(raw[f'uncorrected_flux_{i}'][-1][1]-target))
    limits=dict(max_gradient_error=1e-9,max_flux_error_m3_day=1e-8,max_head_drift_m=1e-10,max_anchor_storage_drift_m3=1e-12)
    criteria={key:value<=limits[key] for key,value in errors.items()}
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,field=field,field_coefficients=list(FIELDS[field]),
                active_cells=len(mesh['cells']),expected_flux_m3_day=expected_flux,max_uncorrected_flux_error_m3_day=uncorrected_error,
                basis=basis,raw=raw,scope='Frozen JSON expression evaluation with flow=0; no applied exchange or physical validation',
                template_sha256=sha256(TEMPLATE),adapter_sha256=sha256(__file__),binary_sha256=sha256(BINARY),model_sha256=sha256(model))
