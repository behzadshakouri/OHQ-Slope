"""Independent strictly-unsaturated element residual and storage derivatives."""
import math

from hydrology.a1_material import reference
from hydrology.a1_unsaturated import inverse,capacity


def nodal_material(variant):
    p=dict(variant['regions'][0]['native_material'],layer_multiplier=1.)
    if any(dict(r['native_material'],layer_multiplier=1.)!=p for r in variant['regions']):raise ValueError('Common source nodal material required.')
    return p


def state(geometry,variant,pressures):
    if len(pressures)!=len(geometry['nodes_m']) or any(not math.isfinite(h) or not -5<h<-.05 for h in pressures):raise ValueError('Explicit strictly unsaturated pressure domain(-5,-0.05)m required.')
    p=nodal_material(variant);gap=p['porosity']*(p['maximum_saturation']-p['residual_saturation']);storage=[];ky=[];dh=[];dk=[];capacities=[]
    for h,volume in zip(pressures,geometry['lumped_volume_m3']):
        r=reference(h,p);se=r['Se'];w=1-(1-se**(1/p['m']))**p['m']
        dw=(1-se**(1/p['m']))**(p['m']-1)*se**(1/p['m']-1)
        dkr=p['L']*se**(p['L']-1)*w*w+2*se**p['L']*w*dw
        cap=volume*capacity(h,p);capacities.append(cap);dh.append(1/cap);dk.append(p['K_sat_original']*dkr/(volume*gap));ky.append(r['conductivity_y']);storage.append(volume*r['water_content'])
    heads=[h+point[1] for h,point in zip(pressures,geometry['nodes_m'])];n=len(heads);residual=[0.]*n;jacobian=[[0.]*n for _ in range(n)];ka=p['aniso_ratio']
    for e in geometry['elements']:
        ids=e['nodes'];mult=variant['regions'][e['material_region_id']]['native_material']['layer_multiplier'];mean=math.fsum(ky[i] for i in ids)/3
        gx=math.fsum(e['gradient_x'][j]*heads[i] for j,i in enumerate(ids));gz=math.fsum(e['gradient_z'][j]*heads[i] for j,i in enumerate(ids))
        for li,i in enumerate(ids):
            force=e['area_m2']*(ka*e['gradient_x'][li]*gx+e['gradient_z'][li]*gz);residual[i]+=mult*mean*force
            for lj,j in enumerate(ids):
                shape=e['area_m2']*(ka*e['gradient_x'][li]*e['gradient_x'][lj]+e['gradient_z'][li]*e['gradient_z'][lj])
                jacobian[i][j]+=mult*(mean*shape*dh[j]+force*dk[j]/3)
    return dict(storage_m3=storage,head_m=heads,pressure_m=list(pressures),capacity_m2=capacities,spatial_residual_m3_day=residual,spatial_water_jacobian_per_day=jacobian)


def residual_from_storage(geometry,variant,storage):
    p=nodal_material(variant);heads=[];ky=[]
    for water,volume,point in zip(storage,geometry['lumped_volume_m3'],geometry['nodes_m']):
        h=inverse(water/volume,p);heads.append(h+point[1]);ky.append(reference(h,p)['conductivity_y'])
    result=[0.]*len(heads)
    for e in geometry['elements']:
        ids=e['nodes'];ke=variant['regions'][e['material_region_id']]['native_material']['layer_multiplier']*math.fsum(ky[i] for i in ids)/3
        gx=math.fsum(e['gradient_x'][j]*heads[i] for j,i in enumerate(ids));gz=math.fsum(e['gradient_z'][j]*heads[i] for j,i in enumerate(ids))
        for j,i in enumerate(ids):result[i]+=e['area_m2']*ke*(p['aniso_ratio']*e['gradient_x'][j]*gx+e['gradient_z'][j]*gz)
    return result


def five_point(geometry,variant,initial,relative_step=2e-5):
    n=len(initial);result=[[0.]*n for _ in range(n)]
    for j in range(n):
        step=relative_step*max(abs(initial[j]),1e-12);evaluated=[]
        for multiple in (2,1,-1,-2):
            x=list(initial);x[j]+=multiple*step;evaluated.append(residual_from_storage(geometry,variant,x))
        for i in range(n):result[i][j]=(-evaluated[0][i]+8*evaluated[1][i]-8*evaluated[2][i]+evaluated[3][i])/(12*step)
    return result
