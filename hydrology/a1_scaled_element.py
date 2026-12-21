"""Generic nonlinear eta=X/mu element profile with source nodal boundary ownership."""
import copy
import json
from pathlib import Path

from hydrology.a1_element_applied import render as element_render
from hydrology.a1_element_unsaturated import state,nodal_material
from hydrology.a1_material import reference
from hydrology.a1_scaled_water import components,MU,REACTION_SCALE
from validation.reference_history import write_json


def render(folder,source,nodal,variant,pressure,*,dt=.1,relative_step=1e-8):
    folder=Path(folder);g=nodal['geometry'];n=len(g['nodes_m']);payload=state(g,variant,[pressure]*n);model=element_render(folder,source,g,variant,heads=payload['head_m'],pressure_domain='unsaturated',derivative_reference=payload,settings_override=dict(simulation_end_time=dt,initial_time_step=dt,water_jacobian_relative_step=relative_step));templates=components();generated=json.loads((folder/'element_soil_components.json').read_text())
    for key,block in list(generated.items()):
        if key.startswith('A1 Element Node '):
            node=copy.deepcopy(templates['A1 Scaled Reference Soil']);node.update({k:v for k,v in block.items() if k.startswith('tri_mean_')});generated[key]=node
        elif key.startswith('A1 Element Edge '):block['flow'].update(expression='algebraic_flux/water_scale.s',unit='1/day');block['physical_flow']=dict(type='expression',expression='flow*water_scale.s',unit='m^3/day')
    write_json(folder/'element_soil_components.json',generated);file=folder/'scaled_water_components.json';write_json(file,templates);lines=model.read_text().splitlines();first=next(i for i,line in enumerate(lines) if line.startswith('create block;'));lines.insert(first,f'addtemplate;filename={file}');storage=[]
    for j,line in enumerate(lines):
        if line.startswith('create block;type=A1 Element Node '):
            fields=dict(v.split('=',1) for v in line.split(';',1)[1].split(','));fields['water_scale']=format(MU,'.17g');storage.append(float(fields['area'])*float(fields['depth'])*float(fields['initial_water_content'])/MU);lines[j]='create block;'+','.join(f'{k}={v}' for k,v in fields.items())
    extra=[f'create block;type=A1 Scaled Ledger,name={name},water_scale={MU:.17g},initial_physical_water=10,head=0' for name in ('Rain','Collector')];p=nodal_material(variant)
    for i,rate in enumerate(nodal['rain_total_m3_day']):
        if rate:extra.append(f'create link;type=A1 Scaled Prescribed Exchange,name=Rain{i},from=Rain,to=Node{i},rate_m3_day={rate:.17g}')
    for key,cap in nodal['pressure_caps'].items():
        i=int(key);xcap=g['lumped_volume_m3'][i]*reference(cap['head_cap_m'],p)['water_content'];extra.extend([f'create block;type=A1 Scaled Reaction Controller,name=Cap{i},water_scale={MU:.17g},cap_coordinate={xcap/MU:.17g},flux_scale={REACTION_SCALE:.17g},constraint_time=0.01,initial_coordinate=1',f'create link;type=A1 Scaled Reaction Transfer,name=Reaction{i},from=Node{i},to=Cap{i}',f'create link;type=A1 Scaled Reaction Closure,name=Closure{i},from=Cap{i},to=Collector'])
    first=next(i for i,line in enumerate(lines) if line.startswith('setvalue;'));lines[first:first]=extra;model.write_text('\n'.join(lines)+'\n');(folder/'expected.txt').rename(folder/'physical_soil_expected.txt');write_json(folder/'nodal_registration.json',nodal)
    return model,payload,storage
