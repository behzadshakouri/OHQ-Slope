"""Explicit registered A1 rainfall support and finite-ledger native controls."""
import math
from pathlib import Path

from hydrology.a1_transition import EXCHANGE
from hydrology.column import ENGINE,BINARY,run_engine
from validation.polygon_mesh import contains
from validation.reference_history import sha256

CONVENTIONS=('source_reference','geometric_crest_only')


def assign(mesh,rainfall,width,convention):
    if convention not in CONVENTIONS:raise ValueError('Explicit rain convention required.')
    if not math.isfinite(width) or width<=0:raise ValueError('Positive physical width required.')
    if width!=1.:raise ValueError('This registered A1 load contract uses unit width1m.')
    intensity=rainfall['intensity_m_day']
    if intensity<=0 or not math.isfinite(intensity) or abs(intensity-24*rainfall['intensity_m_h'])>1e-12:
        raise ValueError('Positive consistent rainfall units required.')
    if not mesh['within_cell_budget'] or len(mesh['cells'])>300:raise ValueError('Preserve the300-cell limit.')
    items=[]
    for i,face in enumerate(mesh['boundary_faces']):
        if face['role']!='crest_rain_with_head_cap':continue
        a,b=face['endpoints_m'];projection=abs(b[0]-a[0])
        if abs(a[1]-b[1])>1e-9 or projection<=0 or abs(projection-face['horizontal_projection_m'])>1e-10:
            raise ValueError('Rainfall map requires an audited flat crest face.')
        owner=face['cell']
        if not 0<=owner<len(mesh['cells']):raise ValueError('Invalid rain face owner.')
        if not contains(mesh['cells'][owner]['polygon_m'],[(a[k]+b[k])/2 for k in (0,1)]):raise ValueError('Rain face is outside its declared owner.')
        items.append(dict(kind='geometric_crest',boundary_face_index=i,owner_cell=owner,
                          support_position_m=[(a[k]+b[k])/2 for k in (0,1)],horizontal_projection_m=projection,
                          rate_m3_day=intensity*width*projection))
    if not items:raise ValueError('No physical crest faces; no fallback rain area.')
    corner=rainfall['corner_position_m']
    owners=[c['id'] for c in mesh['cells'] if contains(c['polygon_m'],corner)]
    if len(owners)!=1:raise ValueError('Corner load requires a unique physical owner.')
    if convention=='source_reference':
        extra=24*rainfall['source_lumped_corner_m3_h']
        if extra<=0 or not math.isfinite(extra):raise ValueError('Positive explicit source corner load required.')
        items.append(dict(kind='source_corner',owner_cell=owners[0],support_position_m=list(corner),rate_m3_day=extra))
    cell_rates=[0.]*len(mesh['cells'])
    for item in items:cell_rates[item['owner_cell']]+=item['rate_m3_day']
    total=math.fsum(item['rate_m3_day'] for item in items)
    expected=24*rainfall['source_reference_m3_h' if convention=='source_reference' else 'geometric_crest_only_m3_h']
    if abs(total-expected)>1e-11:raise ValueError('Mapped forcing does not close the registered rainfall budget.')
    return dict(convention=convention,items=items,cell_rates_m3_day=cell_rates,total_rate_m3_day=total,
                expected_total_rate_m3_day=expected,corner_owner_cell=owners[0],unit_width_m=width,
                geometric_rate_m3_day=math.fsum(x['rate_m3_day'] for x in items if x['kind']=='geometric_crest'),
                source_corner_rate_m3_day=math.fsum(x['rate_m3_day'] for x in items if x['kind']=='source_corner'),
                support_first_moment_m4_day=[math.fsum(x['rate_m3_day']*x['support_position_m'][j] for x in items) for j in (0,1)])


def run(folder,mesh,rainfall,width,convention):
    mapping=assign(mesh,rainfall,width,convention);duration=rainfall['duration_h']/24
    if not 0<duration or mapping['total_rate_m3_day']*duration>=9:raise ValueError('Keep finite source ledger positive.')
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    lines=[f'loadtemplate;filename={ENGINE}/resources/main_components.json',f'addtemplate;filename={EXCHANGE}',
           'create block;type=A1 Exchange Bath Diagnostic,name=Rain']
    for i in range(len(mesh['cells'])):lines.append(f'create block;type=A1 Exchange Bath Diagnostic,name=Cell{i}')
    for i,item in enumerate(mapping['items']):
        lines.append(f'create link;type=A1 Prescribed Exchange Diagnostic,name=RainFace{i},from=Rain,to=Cell{item["owner_cell"]},rate_m3_day={item["rate_m3_day"]:.17g}')
        lines.append(f'create observation;type=Observation,name=flow_{i},object=RainFace{i},expression=flow,observed_data=,error_structure=normal,error_standard_deviation=1')
    objects=['Rain']+[f'Cell{i}' for i in range(len(mesh['cells']))]
    for name in objects:lines.append(f'create observation;type=Observation,name=storage_{name},object={name},expression=Storage,observed_data=,error_structure=normal,error_standard_deviation=1')
    settings=dict(simulation_start_time=0,simulation_end_time=duration,initial_time_step=duration/4,max_timestep_increase_factor=1,
                  minimum_timestep=1e-10,nr_tolerance=1e-12,nr_block_tolerance=1e-12,maximum_time_allowed=120,
                  make_timeseries_uniform='No',record_results='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='No',n_threads=1)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'rainfall_map.ohq';model.write_text('\n'.join(lines)+'\n');raw=run_engine(folder,model)
    times=[t/24 for t,v in raw['storage_Rain']]
    if len(times)!=5 or abs(times[-1]-duration)>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in x]!=times for x in raw.values()) or any(not math.isfinite(v) for x in raw.values() for t,v in x):
        raise ValueError('Incomplete/invalid four-step rainfall ledger.')
    placeholders=all(x[0][1]==0 for x in raw.values())
    for name in objects:
        if not placeholders and abs(raw[f'storage_{name}'][0][1]-10)>1e-10:raise ValueError('Unexpected mass-ledger initial state.')
        raw[f'storage_{name}'][0]=(0.,10.)
    for i,item in enumerate(mapping['items']):raw[f'flow_{i}'][0]=(0.,item['rate_m3_day'])
    errors=dict(component_native_flow_m3_day=0.,cell_mass_endpoint_m3=0.,rain_inventory_m3=0.,global_mass_m3=0.)
    for j,t in enumerate(times):
        errors['rain_inventory_m3']=max(errors['rain_inventory_m3'],abs(raw['storage_Rain'][j][1]-(10-mapping['total_rate_m3_day']*t)))
        total=math.fsum(raw[f'storage_{name}'][j][1] for name in objects)
        errors['global_mass_m3']=max(errors['global_mass_m3'],abs(total-10*len(objects)))
        for i,rate in enumerate(mapping['cell_rates_m3_day']):errors['cell_mass_endpoint_m3']=max(errors['cell_mass_endpoint_m3'],abs(raw[f'storage_Cell{i}'][j][1]-(10+rate*t)))
        for i,item in enumerate(mapping['items']):errors['component_native_flow_m3_day']=max(errors['component_native_flow_m3_day'],abs(raw[f'flow_{i}'][j][1]-item['rate_m3_day']))
    limits=dict(component_native_flow_m3_day=1e-12,cell_mass_endpoint_m3=1e-10,rain_inventory_m3=1e-10,global_mass_m3=1e-10)
    criteria={k:v<=limits[k] for k,v in errors.items()}
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,mapping=mapping,duration_h=24*duration,
                total_applied_m3=mapping['total_rate_m3_day']*duration,actual_steps=len(times)-1,raw=raw,
                scope='Physical forcing support with inert finite mass ledgers; not Soil infiltration, FEM nodal replay or physical validation',
                exchange_sha256=sha256(EXCHANGE),adapter_sha256=sha256(__file__),binary_sha256=sha256(BINARY),model_sha256=sha256(model))
