"""Offline source-compatible P1 element geometry/operator; not a native solver."""
import math


def mesh(nx,nz,meta):
    if isinstance(nx,bool) or isinstance(nz,bool) or not isinstance(nx,int) or not isinstance(nz,int) or nx<4 or nz<1:
        raise ValueError('Use integer nx>=4 and nz>=1.')
    def segment(a,b,n):return [a+(b-a)/n*i for i in range(n)]+[b]
    # Match source int(nx*.4)/int(nx*.6), including its effective nx-1 grids.
    xs=sorted(set(segment(meta['x_min'],meta['XS'],int(nx*.4))+segment(meta['XS'],meta['x_max'],int(nx*.6))))
    nodes=[]
    for x in xs:
        bottom=x*meta['H']/meta['XR'];top=min(x*meta['H']/meta['XS'],meta['H'])
        for j in range(nz+1):nodes.append([x,bottom+j/nz*(top-bottom)])
    if len(nodes)>300:raise ValueError('Preserve the300-native-node assessment budget.')
    first=[];second=[]
    for i in range(len(xs)-1):
        for j in range(nz):
            a=i*(nz+1)+j;b=(i+1)*(nz+1)+j;c=b+1;d=a+1
            first.append([a,b,c]);second.append([a,c,d])
    return prepare(nodes,first+second,meta,dict(requested_nx=nx,nz=nz,effective_x_intervals=len(xs)-1))


def prepare(nodes,triangles,meta,grid=None):
    volumes=[0.]*len(nodes);elements=[]
    for ids in triangles:
        if len(set(ids))!=3 or any(not 0<=i<len(nodes) for i in ids):raise ValueError('Invalid triangle node indices.')
        p=[nodes[i] for i in ids];b=[p[1][1]-p[2][1],p[2][1]-p[0][1],p[0][1]-p[1][1]];c=[p[2][0]-p[1][0],p[0][0]-p[2][0],p[1][0]-p[0][0]]
        determinant=b[0]*c[1]-b[1]*c[0];area=abs(determinant)/2
        if area<=1e-14:raise ValueError('Degenerate element; no regularization.')
        gx=[v/determinant for v in b];gz=[v/determinant for v in c];centroid=[math.fsum(v[j] for v in p)/3 for j in (0,1)]
        region=next((i for i,z in enumerate((2.5,*meta['yb'])) if centroid[1]<z),3)
        for i in ids:volumes[i]+=area/3
        elements.append(dict(nodes=list(ids),area_m2=area,gradient_x=gx,gradient_z=gz,centroid_m=centroid,material_region_id=region))
    if any(v<=0 for v in volumes):raise ValueError('Every node needs positive lumped physical volume.')
    return dict(nodes_m=nodes,elements=elements,lumped_volume_m3=volumes,unit_width_m=1.,grid=grid or {},
                material_convention='Source triangle-centroid layer assignment, not interface-fitted elements')


def operator(geometry,variant):
    n=len(geometry['nodes_m']);s=[[0.]*n for _ in range(n)];region_areas=[0.]*4
    for e in geometry['elements']:
        region=e['material_region_id'];p=variant['regions'][region]['native_material'];ky=p['K_sat_original']*p['layer_multiplier'];kx=ky*p['aniso_ratio'];area=e['area_m2'];region_areas[region]+=area
        for i,a in enumerate(e['nodes']):
            for j,b in enumerate(e['nodes']):s[a][b]+=area*(kx*e['gradient_x'][i]*e['gradient_x'][j]+ky*e['gradient_z'][i]*e['gradient_z'][j])
    ss=variant['regions'][0]['native_material']['specific_storage']
    if any(p['native_material']['specific_storage']!=ss for p in variant['regions']):raise ValueError('Source nodal Ss must be common across layers.')
    capacities=[v*ss for v in geometry['lumped_volume_m3']]
    a=[[-v/capacities[i] for v in row] for i,row in enumerate(s)]
    return dict(stiffness_m2_day=s,head_operator_per_day=a,capacity_m2=capacities,region_area_m2=region_areas,
                region_area_difference_m2=[v-r['area_m2'] for v,r in zip(region_areas,variant['regions'])])
