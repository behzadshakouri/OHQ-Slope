"""Generic A1 nonlinear material in eta=X/mu; physical empty stays at eta=0."""
import copy
import json
import math
from pathlib import Path
import os
import re
import subprocess

from hydrology.a1_material import TEMPLATE as MATERIAL
from hydrology.a1_node_cap import TEMPLATE as CAP
from hydrology.a1_transition import EXCHANGE
from hydrology.column import parse_raw
from validation.reference_history import write_json

MU=1e-4
REACTION_SCALE=.1


def value(v,unit=''):return dict(type='value',default=str(v),unit=unit)
def expr(s,unit=''):return dict(type='expression',expression=s,unit=unit)


def components():
    soil=copy.deepcopy(json.loads(MATERIAL.read_text())['A1 Reference Soil']);ledger=copy.deepcopy(json.loads(EXCHANGE.read_text())['A1 Exchange Bath Diagnostic']);caps=json.loads(CAP.read_text());rain=copy.deepcopy(json.loads(EXCHANGE.read_text())['A1 Prescribed Exchange Diagnostic']);controller=copy.deepcopy(caps['A1 Nodal Reaction Controller']);transfer=copy.deepcopy(caps['A1 Nodal Reaction Transfer']);closure=copy.deepcopy(caps['A1 Nodal Reaction Closure'])
    soil['Storage'].update(initial_value_expression='bulk_volume*initial_water_content/water_scale',unit='');soil.update(water_scale=value(MU,'m^3'),physical_water=expr('water_scale*Storage','m^3'),water_content=expr('physical_water/bulk_volume'))
    ledger['Storage'].update(initial_value_expression='initial_physical_water/water_scale',unit='');ledger.update(water_scale=value(MU,'m^3'),initial_physical_water=value(.0001,'m^3'),physical_water=expr('water_scale*Storage','m^3'))
    controller.update(water_scale=value(MU,'m^3'),cap_coordinate=value(1),water_gap=expr('water_scale*(cap_coordinate-controlled_coordinate.v)','m^3'))
    transfer['controlled_coordinate']=expr('Storage.s');transfer['controlled_water']=expr('physical_water.s','m^3');transfer['flow'].update(expression='reaction.e/water_scale.s',unit='1/day')
    closure['flow'].update(expression='(reaction.s+constraint.s)/water_scale.s',unit='1/day');rain['flow'].update(expression='rate_m3_day/water_scale.s',unit='1/day')
    for link in (transfer,closure,rain):link['physical_flow']=expr('flow*water_scale.s','m^3/day')
    return {'A1 Scaled Reference Soil':soil,'A1 Scaled Ledger':ledger,'A1 Scaled Reaction Controller':controller,'A1 Scaled Reaction Transfer':transfer,'A1 Scaled Reaction Closure':closure,'A1 Scaled Prescribed Exchange':rain}


def observation(name,obj,q):return f'create observation;type=Observation,name={name},object={obj},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1'


def render(folder,source,body,duration,steps):
    folder=Path(folder).resolve();folder.mkdir(exist_ok=False);file=folder/'scaled_water_components.json';write_json(file,components());lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={file}',*body];settings=dict(simulation_start_time=0,simulation_end_time=duration,initial_time_step=duration/steps,max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_tolerance=1e-12,nr_block_tolerance=1e-12,maximum_time_allowed=120,n_threads=1,record_results='No',make_timeseries_uniform='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='Yes',water_jacobian_assembly='Full',update_jacobian_every_iteration='Yes',water_jacobian_relative_step=1e-8);lines.extend(f'setvalue;object=system,quantity={k},value={v}' for k,v in settings.items());model=folder/'scaled_water.ohq';model.write_text('\n'.join(lines)+'\n');return model


def execute(folder,source,binary,body,duration,steps):
    folder=Path(folder).resolve();model=render(folder,source,body,duration,steps)
    with (folder/'native.log').open('w') as log:p=subprocess.run([str(binary),str(model),'--resources',str(source/'resources')+'/', '--quiet'],cwd=folder,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','OHQ_RAWOBS':str(folder/'raw_observations.txt')},stdout=log,stderr=subprocess.STDOUT,timeout=125)
    if p.returncode:raise ValueError('Generic scaled-water solve failed; preserve artifacts.')
    details=(folder/'solution_details.txt').read_text()
    if not re.search(r'water_jacobian_assembly\s*:\s*Full\b',details) or not re.search(r'update_jacobian_every_iteration\s*:\s*Yes\b',details):raise ValueError('Effective Full/refresh missing.')
    step=re.search(r'water_jacobian_relative_step\s*:\s*(\S+)',details)
    if not step or not math.isclose(float(step[1]),1e-8,rel_tol=1e-12):raise ValueError('FD resolution missing.')
    raw=parse_raw(folder/'raw_observations.txt');times=[t/24 for t,v in next(iter(raw.values()))]
    if not times or abs(times[-1]-duration)>1e-10 or any(b<=a for a,b in zip(times,times[1:])) or any([t/24 for t,v in a]!=times for a in raw.values()) or any(not math.isfinite(v) for a in raw.values() for t,v in a):raise ValueError('Complete finite synchronized history required.')
    return raw,times
