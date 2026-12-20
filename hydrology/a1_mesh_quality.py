"""Conservative convex same-material agglomeration for registered A1 geometry."""
import copy
import json
import math
from pathlib import Path

from hydrology.a1_registration import boundary_role
from hydrology.polygon_flux import reconstruction
from validation.polygon_mesh import area_centroid,contains,face_topology
from validation.reference_history import sha256


def convex_hull(polygons):
    unique={}
    for polygon in polygons:
        for p in polygon:unique.setdefault(tuple(round(v,12) for v in p),tuple(p))
    points=sorted(unique.values())
    def cross(o,a,b):return (a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
    lower=[];upper=[]
    for sequence,result in ((points,lower),(reversed(points),upper)):
        for p in sequence:
            while len(result)>=2 and cross(result[-2],result[-1],p)<=1e-12:result.pop()
            result.append(p)
    return lower[:-1]+upper[:-1]


def convex_union(a,b):
    """Return a convex exact union, or None rather than fill a concave gap."""
    hull=convex_hull([a['polygon_m'],b['polygon_m']]);area,centre=area_centroid(hull)
    if abs(area-a['area_m2']-b['area_m2'])>1e-11:return None
    if a['material_region_id']!=b['material_region_id']:return None
    members=sorted(a['source_cell_ids']+b['source_cell_ids'])
    box_area=a['source_box_area_m2']+b['source_box_area_m2']
    xs,zs=zip(*hull)
    return dict(id=0,polygon_m=hull,area_m2=area,centroid_m=centre,
                material_region_id=a['material_region_id'],source_cell_ids=members,
                source_box_area_m2=box_area,box_fraction=area/box_area,
                geometric_bbox_fraction=area/((max(xs)-min(xs))*(max(zs)-min(zs))))


def agglomerate_cells(original,minimum_mean_fraction=.01):
    if (isinstance(minimum_mean_fraction,bool) or not isinstance(minimum_mean_fraction,(int,float))
            or not math.isfinite(minimum_mean_fraction) or not 0<minimum_mean_fraction<1 or not original):
        raise ValueError('Use a nonempty partition and a fraction strictly between zero and one.')
    cells=copy.deepcopy(original)
    for cell in cells:
        cell.update(source_cell_ids=[cell['id']],source_box_area_m2=cell['area_m2']/cell['box_fraction'])
    target=minimum_mean_fraction*math.fsum(c['area_m2'] for c in cells)/len(cells)
    limit=len(cells)-len(set(c['material_region_id'] for c in cells));history=[]
    while len(history)<limit:
        for i,c in enumerate(cells):c['id']=i
        tiny=sorted((c for c in cells if c['area_m2']<target),key=lambda c:(c['area_m2'],min(c['source_cell_ids'])))
        if not tiny:break
        faces,_=face_topology(cells);merged=False
        for small in tiny:
            candidates=[]
            for face in faces:
                if small['id'] not in face['cells']:continue
                other_id=next(i for i in face['cells'] if i!=small['id']);other=cells[other_id]
                union=convex_union(small,other)
                if union is not None:candidates.append((face['length_m'],other['area_m2'],-min(other['source_cell_ids']),other_id,union))
            if not candidates:continue
            _,_,_,other_id,union=max(candidates,key=lambda c:c[:3])
            history.append(dict(small_members=small['source_cell_ids'],neighbor_members=cells[other_id]['source_cell_ids'],
                                merged_members=union['source_cell_ids'],merged_area_m2=union['area_m2']))
            cells=[c for c in cells if c['id'] not in (small['id'],other_id)]+[union]
            merged=True;break
        if not merged:break
    cells.sort(key=lambda c:min(c['source_cell_ids']))
    for i,c in enumerate(cells):c['id']=i
    unresolved=[c['source_cell_ids'] for c in cells if c['area_m2']<target]
    return cells,dict(target_area_m2=target,minimum_mean_fraction=minimum_mean_fraction,
                      merges=history,unresolved_small_cells=unresolved,passed=not unresolved)


def rebuild(original,cells,meta):
    internal,boundary=face_topology(cells)
    for face in boundary:face['role']=boundary_role(face,meta)
    perimeter=math.fsum(f['length_m'] for f in boundary)
    original_perimeter=math.fsum(f['length_m'] for f in original['boundary_faces'])
    probes={}
    for name,probe in original['probes'].items():
        point=probe['position_m'];owners=[c['id'] for c in cells if contains(c['polygon_m'],point)]
        if not owners:raise ValueError('Agglomeration lost source probe '+name)
        probes[name]=dict(position_m=point,containing_cells=owners,interpolation_defined=False)
    return dict(scope='Geometry-only conservative material-preserving agglomeration',
                native_renderer_supported=False,agglomerated=True,convex_cells=True,
                columns=original['columns'],layers=original['layers'],active_cells=len(cells),within_cell_budget=len(cells)<=300,
                polygon_area_m2=original['polygon_area_m2'],partition_area_m2=math.fsum(c['area_m2'] for c in cells),
                boundary_length_error_m=perimeter-original_perimeter,
                maximum_nonorthogonality_deg=max((f['nonorthogonality_deg'] for f in internal),default=0.),
                maximum_two_point_affine_flux_error_per_unit_face=max((f['two_point_affine_flux_error_per_unit_face'] for f in internal),default=0.),
                minimum_box_fraction=min(c['box_fraction'] for c in cells),
                cells=cells,internal_faces=internal,boundary_faces=boundary,probes=probes)


def area_by_material(cells):
    result={}
    for c in cells:result.setdefault(c['material_region_id'],[]).append(c['area_m2'])
    return {k:math.fsum(v) for k,v in result.items()}


def moment(cells,axis):return math.fsum(c['area_m2']*c['centroid_m'][axis] for c in cells)


def assess_ls(mesh):
    try:
        geometry=reconstruction(mesh)
        conditions=[]
        for cell in geometry['cells']:
            xx,xz,zz=cell['ls_xx'],cell['ls_xz'],cell['ls_zz']
            discriminant=math.sqrt((xx-zz)**2+4*xz*xz)
            conditions.append((xx+zz+discriminant)/(xx+zz-discriminant))
        return dict(passed=True,maximum_geometric_condition_number=max(conditions),
                    scope='Existing full-neighbor geometric LS rank only; not region-aware/tensor/native flux qualification')
    except (ValueError,ZeroDivisionError) as error:
        return dict(passed=False,error=str(error),scope='No regularization or stencil fabrication applied')


def derive(registration_path):
    registration_path=Path(registration_path).resolve();digest=sha256(registration_path)
    case=json.loads(registration_path.read_text())
    if case.get('schema')!='ohq-slope.a1-registration.v1' or not case.get('preflight_only'):
        raise ValueError('Require an audited A1 preflight registration.')
    records=[]
    for source in case['grids']:
        original=source['mesh'];cells,process=agglomerate_cells(original['cells'])
        mesh=rebuild(original,cells,case['source_metadata'])
        areas_old,areas_new=area_by_material(original['cells']),area_by_material(cells)
        material_error=max(abs(areas_old[k]-areas_new[k]) for k in areas_old)
        first_moment=max(abs(moment(cells,k)-moment(original['cells'],k)) for k in (0,1))
        boundary_errors={role:abs(math.fsum(f['length_m'] for f in mesh['boundary_faces'] if f['role']==role)-length)
                         for role,length in source['boundary_lengths_m'].items()}
        rain=case['rainfall']['intensity_m_h']*case['unit_width_m']*math.fsum(f['horizontal_projection_m'] for f in mesh['boundary_faces'] if f['role']=='crest_rain_with_head_cap')
        rain_error=abs(rain+source['extra_corner_source_m3_h']-source['source_reference_rain_m3_h'])
        storage_error=max(abs(math.fsum(c['area_m2']*case['unit_width_m']*v['initial_water_content'] for c in cells)-v['initial_storage_m3']) for v in case['variants'].values())
        corner=[c['id'] for c in cells if contains(c['polygon_m'],case['rainfall']['corner_position_m'])]
        metrics=dict(total_area_error_m2=abs(mesh['partition_area_m2']-original['partition_area_m2']),
                     max_material_area_error_m2=material_error,max_first_moment_error_m3=first_moment,
                     perimeter_error_m=abs(mesh['boundary_length_error_m']),max_boundary_role_length_error_m=max(boundary_errors.values()),
                     max_initial_storage_error_m3=storage_error,rain_rate_error_m3_h=rain_error)
        limits=dict(total_area_error_m2=1e-10,max_material_area_error_m2=1e-10,max_first_moment_error_m3=1e-9,
                    perimeter_error_m=1e-9,max_boundary_role_length_error_m=1e-9,max_initial_storage_error_m3=1e-10,rain_rate_error_m3_h=1e-12)
        criteria={key:value<=limits[key] for key,value in metrics.items()}
        criteria.update(tiny_cells_resolved=process['passed'],cell_budget=mesh['within_cell_budget'],corner_rain_owner=bool(corner),
                        region_set_unchanged=set(areas_old)==set(areas_new))
        records.append(dict(source_grid_id=source['id'],passed=all(criteria.values()),criteria=criteria,metrics=metrics,limits=limits,
                            original_active_cells=len(original['cells']),mesh=mesh,process=process,
                            minimum_area_m2=min(c['area_m2'] for c in cells),
                            minimum_area_fraction_of_input_mean=min(c['area_m2'] for c in cells)/(original['partition_area_m2']/len(original['cells'])),
                            boundary_role_length_errors_m=boundary_errors,corner_rain_containing_cells=corner,
                            geometric_ls_assessment=assess_ls(mesh)))
    if sha256(registration_path)!=digest:raise ValueError('Canonical registration changed during derivation.')
    return dict(schema='ohq-slope.a1-mesh-derivative.v1',case_id=case['case_id'],passed=all(r['passed'] for r in records),
                ready_for_native_forward=False,source_registration=str(registration_path),source_registration_sha256=digest,
                source_registration_unchanged=True,grids=records,adapter_sha256=sha256(__file__),
                topology_sha256=sha256(Path(__file__).parents[1]/'validation/polygon_mesh.py'),
                scope='Conservative geometry/material mesh derivative only; LS assessment is not tensor/gradient/boundary/transient qualification')
