"""Explicit generic wet-state research JSON without relaxing older renderer domains."""
import copy
from pathlib import Path

from hydrology.a1_element_native import components as element_components
from hydrology.a1_material import reference
from hydrology.a1_scaled_water import MU, REACTION_SCALE, components
from hydrology.a1_wet_residual import TAU
from validation.reference_history import write_json


def render(folder,source,nodal,variant,pressure,reaction,dt):
    from hydrology.a1_wet_residual import AugmentedResidual
    model=AugmentedResidual(nodal,variant);g=nodal['geometry'];soil=components();elements=element_components(g)
    for key,block in list(elements.items()):
        if key.startswith('A1 Element Node '):
            node=copy.deepcopy(soil['A1 Scaled Reference Soil']);node.update({k:v for k,v in block.items() if k.startswith('tri_mean_')});elements[key]=node
        else:block['flow']=dict(type='expression',expression='algebraic_flux/water_scale.s',unit='1/day',applylimit='true')
    file=Path(folder)/'wet_components.json';write_json(file,{**elements,**soil});lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={file}']
    for i,((x,z),volume) in enumerate(zip(g['nodes_m'],g['lumped_volume_m3'])):
        p=dict(model.law.material,area=volume,depth=1,centroid_elevation=z,initial_water_content=reference(float(pressure[i]),model.law.material)['water_content'],water_scale=MU)
        lines.append(f'create block;type=A1 Element Node {i},name=Node{i},'+','.join(f'{k}={v:.17g}' for k,v in p.items()))
    for name in ('Rain','Collector'):lines.append(f'create block;type=A1 Scaled Ledger,name={name},initial_physical_water=10,water_scale={MU:.17g},head=0')
    for i in model.caps:
        lines.append(f'create block;type=A1 Scaled Reaction Controller,name=Cap{i},water_scale={MU:.17g},cap_coordinate={model.cap_eta[i]:.17g},flux_scale={REACTION_SCALE:.17g},constraint_time={TAU:.17g},initial_coordinate={1+reaction[i]/REACTION_SCALE:.17g}')
    for e,element in enumerate(g['elements']):
        ids=element['nodes'];mult=variant['regions'][element['material_region_id']]['native_material']['layer_multiplier']
        for local,(a,b) in enumerate(((0,1),(1,2),(2,0))):
            sx=element['area_m2']*element['gradient_x'][a]*element['gradient_x'][b];sz=element['area_m2']*element['gradient_z'][a]*element['gradient_z'][b]
            lines.append(f'create link;type=A1 Element Edge {e},name=Edge{e}_{local},from=Node{ids[a]},to=Node{ids[b]},shape_x={sx:.17g},shape_z={sz:.17g},layer_multiplier={mult:.17g}')
    for i,q in enumerate(nodal['rain_total_m3_day']):
        if q:lines.append(f'create link;type=A1 Scaled Prescribed Exchange,name=Rain{i},from=Rain,to=Node{i},rate_m3_day={q:.17g}')
    for i in model.caps:lines.extend([f'create link;type=A1 Scaled Reaction Transfer,name=Reaction{i},from=Node{i},to=Cap{i}',f'create link;type=A1 Scaled Reaction Closure,name=Closure{i},from=Cap{i},to=Collector'])
    settings=dict(simulation_start_time=0,simulation_end_time=dt,initial_time_step=dt,nr_tolerance=1e-12,nr_block_tolerance=1e-12,n_threads=1,make_timeseries_uniform='No',record_results='No',write_solution_details='No',water_jacobian_assembly='Full',update_jacobian_every_iteration='Yes',water_jacobian_relative_step=1e-6,maximum_time_allowed=120)
    lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items());file=Path(folder)/'wet.ohq';file.write_text('\n'.join(lines)+'\n');return file
