"""Offline clipped-surface rain accounting; no production app or FS coupling."""
import hashlib
import math
from pathlib import Path

from hydrology.column import ROOT, run_engine, validate_column, write_native_rainfall
from hydrology.polygon_diagnostic import render_sealed
from hydrology.rainfall import cumulative_depth_m


def boundary_roles(mesh):
    """Flat base / vertical ends sealed; upward ground receives vertical rainfall."""
    vertices=[p for c in mesh['cells'] for p in c['polygon_m']]
    xmin,xmax=min(p[0] for p in vertices),max(p[0] for p in vertices)
    zmin=min(p[1] for p in vertices)
    roles=[]
    for face in mesh['boundary_faces']:
        a,b=face['endpoints_m'];length=math.dist(a,b)
        centre=[(a[j]+b[j])/2 for j in (0,1)]
        cell=mesh['cells'][face['cell']]
        d=[centre[j]-cell['centroid_m'][j] for j in (0,1)]
        n=[(b[1]-a[1])/length,-(b[0]-a[0])/length]
        if abs(a[1]-zmin)<1e-10 and abs(b[1]-zmin)<1e-10:
            role='sealed_base'
            n=[0.,-1.]
        elif any(abs(a[0]-x)<1e-10 and abs(b[0]-x)<1e-10 for x in (xmin,xmax)):
            role='sealed_side'
            n=[-1. if abs(a[0]-xmin)<1e-10 else 1.,0.]
        elif abs(b[0]-a[0])>1e-12:
            role='reviewed_rainfall'
            if n[1]<0:n=[-q for q in n]
        else:
            raise ValueError('Unsupported boundary: require flat base and vertical ends beneath an upward profile.')
        dn=sum(n[j]*d[j] for j in (0,1))
        if dn<=1e-12:
            raise ValueError('Boundary centroid is beyond its face plane; require convex cell partition.')
        roles.append(dict(cell=face['cell'],role=role,endpoints_m=face['endpoints_m'],
                          face_z=centre[1],face_area=length,normal=n,normal_distance=dn,
                          tangent_x=d[0]-dn*n[0],tangent_z=d[1]-dn*n[1],
                          horizontal_area_m2=abs(b[0]-a[0]) if role=='reviewed_rainfall' else 0.))
    projected=math.fsum(f['horizontal_area_m2'] for f in roles)
    if abs(projected-(xmax-xmin))>1e-9:
        raise ValueError('Upper-face rainfall projection does not close to the domain width.')
    return roles


def render_rainfall(folder, polygon, columns, layers, *, spec, total_head_m=None):
    spec=validate_column(dict(spec),spec['depth_m']/2)
    if spec.get('surface_boundary')!='reviewed_infiltration' or spec['base']!='sealed':
        raise ValueError('Select reviewed_infiltration and sealed base explicitly for polygon rain diagnostics.')
    sealed=dict(spec,rainfall_mm_h=0.,rain_duration_h=0.)
    sealed.pop('rainfall_schedule',None)
    sealed.pop('surface_boundary')
    model,mesh,initial,_=render_sealed(folder,polygon,columns,layers,spec=sealed,
                                      total_head_m=total_head_m,flux_formulation='corrected_diagnostic',
                                      convex_cells=True)
    roles=boundary_roles(mesh)
    folder=model.parent
    write_native_rainfall(folder,spec,'rainfall.csv')
    lines=model.read_text().splitlines()
    settings=next(i for i,line in enumerate(lines) if line.startswith('setvalue;object=system,'))
    tail=lines[settings:];lines=lines[:settings]
    lines.extend([f'addtemplate;filename={ROOT}/components/reviewed_surface.json',
                  f'addtemplate;filename={ROOT}/components/polygon_surface.json',
                  'create source;type=Precipitation,name=Rain,timeseries=rainfall.csv'])
    def observe(name,obj,quantity):
        lines.append(f'create observation;type=Observation,name={name},object={obj},expression={quantity},'
                     'observed_data=,error_structure=normal,error_standard_deviation=1')
    for k in range(len(mesh['internal_faces'])):
        name=f'unlimited_flow_{k}';initial[name]=None
        observe(name,f'Face{k}','darcy_flux')
    top=[f for f in roles if f['role']=='reviewed_rainfall']
    for k,face in enumerate(top):
        area=face['horizontal_area_m2']
        lines.extend([
            f'create block;type=Catchment,name=RainSurface{k},area={area:.17g},depth=0,'
            f'elevation={face["face_z"]:.17g},Slope=0.01,Width=1,ManningCoeff=0.03,'
            'depression_storage=0,Runoff_coeff=1,loss_coefficient=0,Precipitation=Rain',
            f'create block;type=Column Reviewed Excess Collector,name=Excess{k},area={area:.17g},Precipitation=Rain',
            f'create link;type=Column Reviewed Rain Link,name=RainLink{k},from=RainSurface{k},to=Cell{face["cell"]}',
        ])
        fields=','.join(f'{name}={face[name]:.17g}' for name in
                        ('face_z','face_area','normal_distance','tangent_x','tangent_z'))
        lines.append(f'create link;type=Polygon Reviewed Excess Link,name=ExcessLink{k},'
                     f'from=Cell{face["cell"]},to=Excess{k},{fields}')
        for prefix,obj in [('surface',f'RainSurface{k}'),('excess',f'Excess{k}')]:
            name=f'{prefix}_storage_{k}';initial[name]=0.;observe(name,obj,'Storage')
        for prefix,obj,quantity in [('rain_flow',f'RainLink{k}','flow'),
                                    ('excess_flow',f'ExcessLink{k}','flow'),
                                    ('capacity',f'ExcessLink{k}','zero_head_capacity')]:
            name=f'{prefix}_{k}';initial[name]=None;observe(name,obj,quantity)
    lines.extend(tail)
    lines.extend(['setvalue;object=system,quantity=nr_tolerance,value=1e-12',
                  'setvalue;object=system,quantity=nr_block_tolerance,value=1e-10'])
    result=folder/'polygon_rainfall.ohq';result.write_text('\n'.join(lines)+'\n')
    return result,mesh,roles,initial,spec


def rainfall_trial(folder, polygon, columns, layers, *, spec, total_head_m=None):
    model,mesh,roles,initial,spec=render_rainfall(folder,polygon,columns,layers,spec=spec,total_head_m=total_head_m)
    raw=run_engine(model.parent,model)
    return audit_rainfall(raw,mesh,spec,roles,initial,total_head_m=total_head_m,model=model)


def audit_rainfall(raw, mesh, spec, roles, initial, *, total_head_m=None, model=None):
    """Audit native endpoint histories without choosing or executing an engine."""
    times=[t for t,_ in raw.get('storage_0',[])]
    if (set(raw)!=set(initial) or len(times)<2 or abs(times[0])>1e-10 or
            abs(times[-1]-spec['duration_h'])>1e-8 or any(b<=a for a,b in zip(times,times[1:])) or
            any([t for t,_ in values]!=times for values in raw.values()) or
            any(not math.isfinite(v) for values in raw.values() for _,v in values)):
        raise ValueError('Missing, non-finite or misaligned polygon rainfall observations.')
    placeholders=all(abs(values[0][1])<1e-14 for values in raw.values())
    for name,value in initial.items():
        if value is None:continue
        if not placeholders and abs(raw[name][0][1]-value)>1e-8:
            raise ValueError('Unexpected native rainfall initial state: '+name)
        raw[name][0]=(0.,value)
    top=[f for f in roles if f['role']=='reviewed_rainfall']
    projected=math.fsum(f['horizontal_area_m2'] for f in top)
    soil0=math.fsum(v for k,v in initial.items() if k.startswith('storage_'))
    cell_integrals=[0.]*len(mesh['cells'])
    rain_integral=0.;excess_integrals=[0.]*len(top)
    errors=dict(global_balance=0.,cell_ledgers=0.,rain_rate_integral=0.,collector_ledgers=0.,partition=0.)
    history=[]
    for i,time in enumerate(times):
        expected_rain=projected*cumulative_depth_m(spec,time)
        soil=math.fsum(raw[f'storage_{k}'][i][1] for k in range(len(mesh['cells'])))
        surface=math.fsum(raw[f'surface_storage_{k}'][i][1] for k in range(len(top)))
        excess=math.fsum(raw[f'excess_storage_{k}'][i][1] for k in range(len(top)))
        errors['global_balance']=max(errors['global_balance'],abs(soil+surface+excess-soil0-expected_rain))
        if i:
            dt=(time-times[i-1])/24
            for k,face in enumerate(mesh['internal_faces']):
                exchange=dt*raw[f'flow_{k}'][i][1];a,b=face['cells']
                cell_integrals[a]-=exchange;cell_integrals[b]+=exchange
            for k,face in enumerate(top):
                rain=raw[f'rain_flow_{k}'][i][1];out=raw[f'excess_flow_{k}'][i][1]
                capacity=raw[f'capacity_{k}'][i][1]
                cell_integrals[face['cell']]+=dt*(rain-out)
                rain_integral+=dt*rain;excess_integrals[k]+=dt*out
                errors['partition']=max(errors['partition'],abs(rain-out-min(rain,capacity)))
                errors['collector_ledgers']=max(errors['collector_ledgers'],abs(excess_integrals[k]-raw[f'excess_storage_{k}'][i][1]))
            errors['cell_ledgers']=max(errors['cell_ledgers'],max(abs(raw[f'storage_{k}'][i][1]-initial[f'storage_{k}']-v) for k,v in enumerate(cell_integrals)))
            errors['rain_rate_integral']=max(errors['rain_rate_integral'],abs(rain_integral+surface-expected_rain))
        history.append(dict(time_h=time,rainfall_m3=expected_rain,soil_storage_m3=soil,
                            surface_storage_m3=surface,excess_m3=excess,net_boundary_input_m3=expected_rain-excess))
    theta=[v for name,series in raw.items() if name.startswith('theta_') for _,v in series]
    surface_max=max(abs(v) for name,series in raw.items() if name.startswith('surface_storage_') for _,v in series)
    min_increment=min(b[1]-a[1] for name,series in raw.items() if name.startswith('excess_storage_') for a,b in zip(series,series[1:]))
    limiter_differences=[abs(v-raw[f'flow_{k}'][i][1])
                         for k in range(len(mesh['internal_faces']))
                         for i,(_,v) in enumerate(raw[f'unlimited_flow_{k}']) if i]
    criteria={name:value<1e-10 for name,value in errors.items()}
    criteria.update(moisture_bounds=min(theta)>spec['theta_res'] and max(theta)<1,
                    zero_surface_storage=surface_max<1e-10,nondecreasing_collectors=min_increment>-1e-10)
    return dict(scope='Offline reviewed polygon rainfall diagnostic; no ponding/routing or physical validation',
                mesh=mesh,boundary_roles=roles,spec=spec,total_head_m=total_head_m,
                raw=raw,history=history,errors=errors,criteria=criteria,passed=all(criteria.values()),
                projected_rainfall_area_m2=projected,actual_rainfall_surface_area_m2=math.fsum(f['face_area'] for f in top),
                initial_soil_storage_m3=soil0,theta_range=[min(theta),max(theta)],
                max_surface_storage_m3=surface_max,minimum_collector_increment_m3=min_increment,
                internal_limiter=dict(max_rate_change_m3_day=max(limiter_differences,default=0.),
                                      changed_samples=sum(v>1e-12 for v in limiter_differences),
                                      samples=len(limiter_differences),rate_tolerance_m3_day=1e-12),
                model_sha256=hashlib.sha256(model.read_bytes()).hexdigest() if model is not None else None,
                surface_template_sha256=hashlib.sha256((ROOT/'components/polygon_surface.json').read_bytes()).hexdigest())
