"""Source-compatible nodal loads, caps and terrain-coordinate sensor supports."""
from bisect import bisect_right
import math

from hydrology.a1_elements import mesh

GRIDS=((8,4),(16,8),(24,10))


def register(case,nx,nz,fit):
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    meta=case['source_metadata'];geometry=mesh(nx,nz,meta);nodes=geometry['nodes_m'];xs=[p[0] for p in nodes[::nz+1]];top=[i*(nz+1)+nz for i in range(len(xs))]
    rainfall=case['rainfall']['intensity_m_day'];width=case['unit_width_m'];geometric=[0.]*len(nodes);extra=[0.]*len(nodes)
    for i in range(len(xs)-1):
        if xs[i]>=meta['XS']-1e-9:
            q=rainfall*width*(xs[i+1]-xs[i])/2
            geometric[top[i]]+=q;geometric[top[i+1]]+=q
    if xs[-1]<meta['XR']:extra[top[-1]]=rainfall*width*(meta['XR']-xs[-1])/2
    seep=sorted(set([top[i] for i,x in enumerate(xs) if x<meta['XS']-1e-9]+list(range(nz+1))))
    crest=[top[i] for i,x in enumerate(xs) if x>=meta['XS']-1e-9]
    if set(seep)&set(crest):raise ValueError('Crest and seepage cap ownership overlaps.')
    variant=case['variants'][fit];caps={str(i):dict(role='seepage',head_cap_m=0.) for i in seep}
    caps.update({str(i):dict(role='crest',head_cap_m=variant['crest_pressure_cap_m']) for i in crest})
    sensors={}
    for name,(x,y) in meta['SENS'].items():
        bottom=x*meta['H']/meta['XR'];upper=min(x*meta['H']/meta['XS'],meta['H']);sigma=(y-bottom)/(upper-bottom)
        if not xs[0]<=x<=xs[-1] or not 0<=sigma<=1:raise ValueError('Sensor outside source terrain-coordinate support.')
        i=min(max(bisect_right(xs,x)-1,0),len(xs)-2);wx=(x-xs[i])/(xs[i+1]-xs[i]);j=min(int(sigma*nz),nz-1);wz=sigma*nz-j
        support=[i*(nz+1)+j,i*(nz+1)+j+1,(i+1)*(nz+1)+j,(i+1)*(nz+1)+j+1];weights=[(1-wx)*(1-wz),(1-wx)*wz,wx*(1-wz),wx*wz]
        sensors[name]=dict(position_m=[x,y],terrain_sigma=sigma,nodes=support,weights=weights,pressure_kPa_per_head_m=meta['gw'],observation_available=name in case['observations']['available_source_pressure_sensors'])
    return dict(schema='ohq-slope.a1-nodal-registration.v1',fit=fit,geometry=geometry,rain_geometric_m3_day=geometric,rain_corner_m3_day=extra,rain_total_m3_day=[a+b for a,b in zip(geometric,extra)],corner_node=top[-1],seepage_nodes=seep,crest_nodes=crest,pressure_caps=caps,sensors=sensors,initial_head_m=[variant['initial_pressure_head_m']]*len(nodes),
                boundary_algorithm=dict(source='Lagged active set, not exact complementarity',source_activation_excess_head_m=1e-3,source_seep_release_flux_m3_h=1e-10,source_crest_active_retention='Rf <= prescribed q; deactivate when Rf > prescribed q',source_seep_active_retention='Rf <= 1e-10 m3/h; deactivate when Rf > 1e-10 m3/h',native_candidate='Exact water-gap complementarity; history comparison required'),
                sealed_edges=dict(base_nodes=[i*(nz+1) for i in range(len(xs))],right_nodes=list(range((len(xs)-1)*(nz+1),len(nodes)))),ready_for_native_forward=False)


def observe(registration,heads):
    if len(heads)!=len(registration['geometry']['nodes_m']) or any(not math.isfinite(v) for v in heads):raise ValueError('One finite head per registered node required.')
    return {name:s['pressure_kPa_per_head_m']*math.fsum(w*heads[i] for i,w in zip(s['nodes'],s['weights'])) for name,s in registration['sensors'].items()}
