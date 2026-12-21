"""Positive-branch centered-water research JSON; all physical connectors share mu."""
import copy
import json
import math
from pathlib import Path

from hydrology.a1_coupled_cap import render as base_render,trial as base_trial,BASE,GAP
from hydrology.a1_node_cap import TEMPLATE as CAP,SCALE
from hydrology.a1_material import TEMPLATE as SOIL,DEFAULT,reference
from hydrology.a1_transition import EXCHANGE
from hydrology.column import parse_raw
from validation.reference_history import write_json

MU=1e-4


def value(default,unit=''):return dict(type='value',default=str(default),unit=unit)
def expression(text,unit=''):return dict(type='expression',expression=text,unit=unit)


def centered_block(block,soil=False):
    block=copy.deepcopy(block);block['description']='Research normalized positive state; physical_water is the physical inventory'
    block['Storage'].update(initial_value_expression='coordinate_initial',unit='')
    block.update(water_scale=value(MU,'m^3'),coordinate_initial=value(1),initial_physical_water=value(0,'m^3'),physical_water=expression('initial_physical_water+water_scale*(Storage-coordinate_initial)','m^3'))
    if soil:
        block.update(initial_pressure_head=value(.1,'m'),water_content=expression('physical_water/bulk_volume'),pressure_head=expression('initial_pressure_head+water_scale*(Storage-coordinate_initial)/(bulk_volume*specific_storage)','m'))
        block['constitutive_error']=expression('physical_water-bulk_volume*(theta_sat+specific_storage*pressure_head)','m^3')
    return block


def transform(folder,model,declared,soils,caps,duration,rain_rate,*,reaction_scale=SCALE):
    """Rewrite only this isolated generated profile; never production templates."""
    folder=Path(folder);templates=json.loads(CAP.read_text());exchange=json.loads(EXCHANGE.read_text());new={}
    controller=copy.deepcopy(templates['A1 Nodal Reaction Controller']);controller.update(water_scale=value(MU,'m^3'),cap_coordinate=value(1),water_gap=expression('water_scale*(cap_coordinate-controlled_coordinate.v)','m^3'))
    transfer=copy.deepcopy(templates['A1 Nodal Reaction Transfer']);transfer['controlled_coordinate']=expression('Storage.s');transfer['controlled_water']=expression('physical_water.s','m^3');transfer['flow'].update(expression='reaction.e/water_scale.s',unit='1/day');transfer['physical_flow']=expression('flow*water_scale.s','m^3/day')
    closure=copy.deepcopy(templates['A1 Nodal Reaction Closure']);closure['flow'].update(expression='(reaction.s+constraint.s)/water_scale.s',unit='1/day');closure['physical_flow']=expression('flow*water_scale.s','m^3/day')
    prescribed=copy.deepcopy(exchange['A1 Prescribed Exchange Diagnostic']);prescribed['flow'].update(expression='rate_m3_day/water_scale.s',unit='1/day');prescribed['physical_flow']=expression('flow*water_scale.s','m^3/day')
    new.update({'A1 Centered Reaction Controller':controller,'A1 Centered Reaction Transfer':transfer,'A1 Centered Reaction Closure':closure,'A1 Centered Prescribed Exchange':prescribed})
    new['A1 Centered Positive Soil']=centered_block(json.loads(SOIL.read_text())['A1 Reference Soil'],True);new['A1 Centered Ledger']=centered_block(exchange['A1 Exchange Bath Diagnostic'])
    for name in ('element_soil_components.json','cap_ledger_components.json'):
        file=folder/name
        if not file.exists():continue
        generated=json.loads(file.read_text())
        for key,block in generated.items():
            if key.startswith('A1 Element Node '):generated[key]=centered_block(block,True)
            elif key=='A1 Coupled Cap Ledger':generated[key]=centered_block(block)
            elif key.startswith('A1 Element Edge '):
                block['flow'].update(expression='algebraic_flux/water_scale.s',unit='1/day');block['physical_flow']=expression('flow*water_scale.s','m^3/day')
        write_json(file,generated)
    component=folder/'centered_components.json';write_json(component,new);lines=model.read_text().splitlines();first=next(i for i,line in enumerate(lines) if line.startswith('create block;'));lines.insert(first,f'addtemplate;filename={component}');rewritten=[];coordinates={}
    replacements={'A1 Reference Soil':'A1 Centered Positive Soil','A1 Exchange Bath Diagnostic':'A1 Centered Ledger','A1 Nodal Reaction Controller':'A1 Centered Reaction Controller','A1 Nodal Reaction Transfer':'A1 Centered Reaction Transfer','A1 Nodal Reaction Closure':'A1 Centered Reaction Closure','A1 Prescribed Exchange Diagnostic':'A1 Centered Prescribed Exchange'}
    for line in lines:
        if line.startswith(('create block;','create link;','create observation;')):
            command,payload=line.split(';',1);fields=dict(v.split('=',1) for v in payload.split(','));typ=fields['type'];fields['type']=replacements.get(typ,typ);name=fields['name']
            if command=='create block':
                if name in soils:
                    item=soils[name];fields.update(water_scale=format(MU,'.17g'),coordinate_initial='1',initial_physical_water=format(item['water'],'.17g'),initial_pressure_head=format(item['pressure'],'.17g'));coordinates[name]=1.
                elif name in ('Rain','Collector'):
                    stock=declared[name+'_water'] if name+'_water' in declared else declared[name.lower()+'_water'];offset=1+abs(rain_rate)*duration/MU if name=='Rain' else 1.;fields.update(water_scale=format(MU,'.17g'),coordinate_initial=format(offset,'.17g'),initial_physical_water=format(stock,'.17g'));coordinates[name]=offset
                elif name in caps:
                    fields.update(water_scale=format(MU,'.17g'),cap_coordinate=format(caps[name],'.17g'))
                    if reaction_scale!=SCALE:fields['flux_scale']=format(reaction_scale,'.17g')
            elif command=='create observation':
                obj=fields['object'];quantity=fields['expression']
                if obj in soils or obj in ('Rain','Collector'):
                    if quantity=='Storage':fields['expression']='physical_water'
                if quantity=='flow':fields['expression']='physical_flow'
            line=command+';'+','.join(f'{k}={v}' for k,v in fields.items())
        rewritten.append(line)
    first=next(i for i,line in enumerate(rewritten) if line.startswith('setvalue;'));observations=[]
    for name,coordinate in coordinates.items():
        key='state_'+name;observations.append(f'create observation;type=Observation,name={key},object={name},expression=Storage,observed_data=,error_structure=normal,error_standard_deviation=1');declared[key]=coordinate
        if name in soils:
            key='constitutive_'+name;observations.append(f'create observation;type=Observation,name={key},object={name},expression=constitutive_error,observed_data=,error_structure=normal,error_standard_deviation=1');declared[key]=0.
    rewritten[first:first]=observations;model.write_text('\n'.join(rewritten)+'\n');write_json(folder/'centered_scope.json',dict(mu_m3=MU,physical_water='X0+mu*(eta-eta0)',physical_balance_flow='Q/mu',coordinates=coordinates,cap_coordinates=caps,positive_branch_only=True,production_unchanged=True));return coordinates


def render(folder,source,registration,variant,steps,**settings):
    model,declared,assembled,duration,caps=base_render(folder,source,registration,variant,steps,**settings);g=registration['geometry'];soils={f'Node{i}':dict(water=declared[f'water_{i}'],pressure=BASE-z) for i,(x,z) in enumerate(g['nodes_m'])};coordinate_caps={f'Cap{i}':1+assembled['capacity_m2'][i]*cap/MU for i,cap in caps.items()};transform(folder,model,declared,soils,coordinate_caps,duration,math.fsum(registration['rain_total_m3_day']));return model,declared,assembled,duration,caps


def trial(folder,source,binary,registration,variant,steps,coarse,fine):
    r=base_trial(folder,source,binary,registration,variant,steps,coarse,fine,balanced_constraint=True,scaled_ledgers=True,constraint_steps=100,jacobian_relative_step=1e-8,render_profile=render);raw=parse_raw(Path(folder)/'raw_observations.txt');coords=[v for name,series in raw.items() if name.startswith('state_') for t,v in series[1:]];constitutive=[abs(v) for name,series in raw.items() if name.startswith('constitutive_') for t,v in series[1:]];water=[v for name,series in raw.items() if name.startswith('water_') for t,v in series[1:]]
    r['minimum_physical_state_coordinate']=min(coords);r['maximum_constitutive_water_error_m3']=max(constitutive);r['criteria'].update(centered_coordinate_positive=min(coords)>=.1,positive_physical_water=min(water)>0,constitutive_water=max(constitutive)<=1e-13);r['passed']=all(r['criteria'].values());r['scope']='Centered positive-branch cap control only; original global reaction gate retained, no source/unsaturated/physical qualification';return r
