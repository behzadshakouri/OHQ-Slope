"""Static 94-unknown mixed pressure-head profile built on the REAL 'A1 Mixed Water'
node type (not the original 'A1 Element Node'/'A1 Scaled Reference Soil' type).

The design doc (docs/design/mixed_pressure_water.md) requires the soil's own
pressure_head to read the auxiliary probe (aux_head.v) directly -- this is
exactly what 'A1 Mixed Water' already implements (components/a1_mixed_pressure_water.json),
and is already used correctly at pair scale by hydrology/a1_mixed_pair.render.
'A1 Mixed Water' has no per-triangle tri_mean_* hooks of its own (built for the
two-cell toy model's single constant-exchange link), so this renderer merges
those hooks in from hydrology.a1_element_native.components(geometry), exactly
as hydrology.a1_scaled_element.render does for 'A1 Scaled Reference Soil'. The
existing 'A1 Element Edge {e}' link type is reused unchanged: it reads
conductivity_y/tri_mean_{e} by name, not by node block type, and both the
rain/cap/ledger link types from hydrology.a1_scaled_water (A1 Scaled Prescribed
Exchange, A1 Scaled Reaction Transfer/Closure) read Storage/physical_water by
name, also present on A1 Mixed Water -- so they attach unchanged too.
"""
import copy
from pathlib import Path

from hydrology.a1_element_native import components as edge_components
from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_material import reference
from hydrology.a1_mixed_pressure_water import TEMPLATE as MIXED_TEMPLATE,HEAD_ORIGIN,HEAD_SCALE,RETENTION_TIME
from hydrology.a1_scaled_water import components as scaled_components,MU,REACTION_SCALE
from validation.reference_history import write_json


def render(folder,source,nodal,variant,pressure,*,dt=.1,relative_step=1e-8):
    import json
    folder=Path(folder).resolve()
    g=nodal['geometry'];n=len(g['nodes_m']);p=nodal_material(variant)
    if not -5<pressure<-.05:raise ValueError('Reference pressure must stay strictly unsaturated.')
    mixed=json.loads(MIXED_TEMPLATE.read_text());edge_template=edge_components(g);scaled=scaled_components()
    water_base=mixed['A1 Mixed Water']
    templates={}
    for i in range(n):
        node=copy.deepcopy(water_base);node.update({k:v for k,v in edge_template[f'A1 Element Node {i}'].items() if k.startswith('tri_mean_')})
        templates[f'A1 Mixed Water {i}']=node
    for e in range(len(g['elements'])):
        edge=copy.deepcopy(edge_template[f'A1 Element Edge {e}']);edge['flow']=dict(type='expression',expression='algebraic_flux/water_scale.s',unit='1/day',applylimit='true')
        templates[f'A1 Element Edge {e}']=edge
    templates['A1 Mixed Head']=mixed['A1 Mixed Head'];templates['A1 Mixed Probe']=mixed['A1 Mixed Probe']
    templates.update(scaled)
    file=folder/'full94_water_components.json';write_json(file,templates)
    lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={file}']
    storage=[]
    water_content=reference(pressure,p)['water_content']
    for i in range(n):
        values=dict(p,area=g['lumped_volume_m3'][i],depth=1,centroid_elevation=g['nodes_m'][i][1],initial_water_content=water_content,water_scale=MU)
        storage.append(g['lumped_volume_m3'][i]*water_content)
        lines.append(f'create block;type=A1 Mixed Water {i},name=Water{i},'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
    for e,element in enumerate(g['elements']):
        ids=element['nodes'];mult=variant['regions'][element['material_region_id']]['native_material']['layer_multiplier']
        for local,(i,j) in enumerate(((0,1),(1,2),(2,0))):
            sx=element['area_m2']*element['gradient_x'][i]*element['gradient_x'][j];sz=element['area_m2']*element['gradient_z'][i]*element['gradient_z'][j]
            lines.append(f'create link;type=A1 Element Edge {e},name=Edge{e}_{local},from=Water{ids[i]},to=Water{ids[j]},shape_x={sx:.17g},shape_z={sz:.17g},layer_multiplier={mult:.17g}')
    for name in ('Rain','Collector'):lines.append(f'create block;type=A1 Scaled Ledger,name={name},water_scale={MU:.17g},initial_physical_water=10,head=0')
    for i,rate in enumerate(nodal['rain_total_m3_day']):
        if rate:lines.append(f'create link;type=A1 Scaled Prescribed Exchange,name=Rain{i},from=Rain,to=Water{i},rate_m3_day={rate:.17g}')
    caps=list(map(int,nodal['pressure_caps']))
    for i in caps:
        cap=nodal['pressure_caps'][str(i)];xcap=g['lumped_volume_m3'][i]*reference(cap['head_cap_m'],p)['water_content']
        lines.extend([f'create block;type=A1 Scaled Reaction Controller,name=Cap{i},water_scale={MU:.17g},cap_coordinate={xcap/MU:.17g},flux_scale={REACTION_SCALE:.17g},constraint_time=0.01,initial_coordinate=1',
                      f'create link;type=A1 Scaled Reaction Transfer,name=Reaction{i},from=Water{i},to=Cap{i}',
                      f'create link;type=A1 Scaled Reaction Closure,name=Closure{i},from=Cap{i},to=Collector'])
    for i in range(n):
        values=dict(p,area=g['lumped_volume_m3'][i],depth=1,initial_coordinate=HEAD_ORIGIN+pressure/HEAD_SCALE,head_origin=HEAD_ORIGIN,head_scale=HEAD_SCALE,water_scale=MU,retention_time=RETENTION_TIME)
        lines.append(f'create block;type=A1 Mixed Head,name=Head{i},'+','.join(f'{k}={v:.17g}' for k,v in values.items()))
    for i in range(n):lines.append(f'create link;type=A1 Mixed Probe,name=HeadProbe{i},from=Water{i},to=Head{i}')
    settings=dict(simulation_start_time=0,simulation_end_time=dt,initial_time_step=dt,nr_tolerance=1e-12,n_threads=1,make_timeseries_uniform='No',record_results='No',write_solution_details='No',water_jacobian_assembly='Full',update_jacobian_every_iteration='Yes',water_jacobian_relative_step=relative_step,maximum_time_allowed=120)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items())
    model=folder/'full94_water.ohq';model.write_text('\n'.join(lines)+'\n')
    write_json(folder/'full94_water_scope.json',dict(base_node_type='A1 Mixed Water (merged with tri_mean_* hooks from hydrology.a1_element_native.components)',
                soil_nodes=n,cap_count=len(caps),uniform_pressure_m=pressure,head_origin=HEAD_ORIGIN,head_scale_m=HEAD_SCALE,retention_time_day=RETENTION_TIME,water_scale_m3=MU,
                scope='Generic uniform-pressure full94 model using the real A1 Mixed Water node type; no registered per-node/rain-forced source-profile claim'))
    return model,storage,caps
