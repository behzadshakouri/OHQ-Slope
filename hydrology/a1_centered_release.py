"""Synthetic spatial release restart from retained positive activation states."""
import copy
import json
import math
from pathlib import Path
from functools import partial

from hydrology.a1_centered_cap import transform,MU
from hydrology.a1_coupled_cap import render as base_render,trial as base_trial,control,BASE,GAP
from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_material import reference
from hydrology.a1_source_forced import edges
from hydrology.column import parse_raw
from validation.reference_history import sha256,write_json

REACTION_SCALE=.1


def prepare(nodal,variant,seed_file):
    import numpy as np
    seed_file=Path(seed_file);state=json.loads(seed_file.read_text());old=json.loads((seed_file.parent/'summary.json').read_text())
    if not old['passed'] or not all(old['criteria'].values()):raise ValueError('Qualified activation seed required.')
    heads=state['discrete_reference_head_m'];g=nodal['geometry'];p=nodal_material(variant)
    if len(heads)!=len(g['nodes_m']) or max(abs(a-b) for a,b in zip(heads,state['head_m']))>1e-8 or min(h-z for h,(x,z) in zip(heads,g['nodes_m']))<=1:raise ValueError('Positive continuous reference seed required.')
    water=[v*reference(h-z,p)['water_content'] for v,h,(x,z) in zip(g['lumped_volume_m3'],heads,g['nodes_m'])];water_error=max(abs(a-b) for a,b in zip(water,state['storage_m3']))
    if water_error>1e-13:raise ValueError('Activation/release physical water discontinuity.')
    reg=copy.deepcopy(nodal)
    for name in ('rain_total_m3_day','rain_geometric_m3_day','rain_corner_m3_day'):reg[name]=[-v for v in reg[name]]
    assembled,duration,caps=control(reg,variant);v=np.array(heads)-BASE;initial_caps=[i for i,cap in caps.items() if abs(v[i]-cap)<=1e-10];rate=np.array(reg['rain_total_m3_day'])-np.array(assembled['stiffness_m2_day'])@np.array(heads)
    if not initial_caps or max(rate[i] for i in initial_caps)>1e-10:raise ValueError('Right-limit reaction is not zero at all initial caps.')
    predicted=min(1+rate[i]/(101*REACTION_SCALE) for i in initial_caps)
    if predicted<=.1:raise ValueError('Tied initial Newton coordinate lacks the declared positive margin.')
    review=dict(passed=True,seed=str(seed_file.resolve()),seed_sha256=sha256(seed_file),seed_summary_sha256=sha256(seed_file.parent/'summary.json'),maximum_head_discontinuity_m=max(abs(a-b) for a,b in zip(heads,state['head_m'])),maximum_water_discontinuity_m3=water_error,initial_capped_nodes=initial_caps,right_limit_reaction_m3_day=0.,predicted_minimum_tied_Newton_coordinate=float(predicted),forcing='Sign-reversed source nodal weights; synthetic withdrawal restart',reaction_scale_m3_day=REACTION_SCALE,initial_head_m=heads)
    return reg,review


def render(folder,source,registration,variant,steps,*,initial_heads,seed_sha256,**settings):
    model,declared,assembled,duration,caps=base_render(folder,source,registration,variant,steps,**settings);g=registration['geometry'];p=nodal_material(variant);water=[v*reference(h-z,p)['water_content'] for v,h,(x,z) in zip(g['lumped_volume_m3'],initial_heads,g['nodes_m'])];lines=[]
    for line in model.read_text().splitlines():
        if line.startswith('create block;type=A1 Element Node '):
            fields=dict(v.split('=',1) for v in line.split(';',1)[1].split(','));i=int(fields['name'][4:]);fields['initial_water_content']=format(water[i]/g['lumped_volume_m3'][i],'.17g');line='create block;'+','.join(f'{k}={v}' for k,v in fields.items())
        lines.append(line)
    model.write_text('\n'.join(lines)+'\n')
    for i,h in enumerate(initial_heads):declared.update({f'head_{i}':h,f'pressure_{i}':h-g['nodes_m'][i][1],f'water_{i}':water[i]})
    for e,local,a,b,shape,ids in edges(registration,variant):
        q=shape*p['K_sat_original']*(initial_heads[a]-initial_heads[b]);declared[f'flow_{e}_{local}']=q;declared[f'unlimited_{e}_{local}']=q
    for i in caps:declared[f'controlled_head_{i}']=initial_heads[i]
    soils={f'Node{i}':dict(water=water[i],pressure=h-g['nodes_m'][i][1]) for i,h in enumerate(initial_heads)};coordinate_caps={f'Cap{i}':1+assembled['capacity_m2'][i]*(BASE+cap-initial_heads[i])/MU for i,cap in caps.items()};transform(folder,model,declared,soils,coordinate_caps,duration,math.fsum(registration['rain_total_m3_day']),reaction_scale=REACTION_SCALE)
    metadata=json.loads((Path(folder)/'initial.json').read_text());metadata.update(storage_m3=water,head_m=initial_heads,native_coordinate='centered dimensionless eta');write_json(Path(folder)/'initial.json',metadata)
    matrix=json.loads((Path(folder)/'initial.json').read_text())['stiffness_m2_day'];c=assembled['capacity_m2'];expected=[[matrix[i][j]/c[j] for j in range(len(c))] for i in range(len(c))];(Path(folder)/'uncoupled_spatial_expected.txt').write_text(str(len(c))+'\n'+'\n'.join(' '.join(format(v,'.17g') for v in row) for row in expected)+'\n'+' '.join('1' for _ in c)+'\n'+' '.join(format(v,'.17g') for v in initial_heads)+'\n')
    scope=json.loads((Path(folder)/'synthetic_cap_scope.json').read_text());scope.update(initial_total_head_m=initial_heads,seed_sha256=seed_sha256,restart_mode='synthetic withdrawal release',reaction_scale_m3_day=REACTION_SCALE);write_json(Path(folder)/'synthetic_cap_scope.json',scope)
    return model,declared,assembled,duration,caps


def trial(folder,source,binary,registration,variant,steps,coarse,fine,seed):
    renderer=partial(render,initial_heads=seed['initial_head_m'],seed_sha256=seed['seed_sha256']);initial=[h-BASE for h in seed['initial_head_m']];r=base_trial(folder,source,binary,registration,variant,steps,coarse,fine,balanced_constraint=True,scaled_ledgers=True,constraint_steps=100,jacobian_relative_step=1e-8,render_profile=renderer,initial_reference_increment=initial,reaction_scale=REACTION_SCALE,control_mode='release');raw=parse_raw(Path(folder)/'raw_observations.txt');coords=[v for name,series in raw.items() if name.startswith('state_') for t,v in series[1:]];errors=[abs(v) for name,series in raw.items() if name.startswith('constitutive_') for t,v in series[1:]]
    r.update(minimum_physical_state_coordinate=min(coords),maximum_constitutive_water_error_m3=max(errors),seed_sha256=seed['seed_sha256']);r['criteria'].update(centered_coordinate_positive=min(coords)>=.1,constitutive_water=max(errors)<=1e-13);r['passed']=all(r['criteria'].values());r['scope']='Synthetic centered positive release restart; no actual source saturation or physical validation';return r
