"""Static 94-unknown mixed pressure-head extension of the real eta=X/mu source profile.

Renderer only: appends one A1 Mixed Head + zero-flow A1 Mixed Probe per soil node
to the qualified 54-unknown generic scaled-water source profile, matching the
design's `A1's40-node model grows from54 to94 unknowns`. No native execution or
Full-Jacobian/native-sample-equivalence claim is made here; that is a separate,
later-scoped gate.
"""
from pathlib import Path

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_mixed_pressure_water import TEMPLATE as MIXED_TEMPLATE,HEAD_ORIGIN,HEAD_SCALE,RETENTION_TIME
from hydrology.a1_scaled_source import render as scaled_render
from hydrology.a1_scaled_water import MU
from validation.reference_history import write_json


def render(folder,source,registration,variant,steps):
    folder=Path(folder).resolve();model,initial,duration,declared=scaled_render(folder,source,registration,variant,steps)
    g=registration['geometry'];n=len(g['nodes_m']);p=nodal_material(variant);heads=registration['initial_head_m']
    if len(heads)!=n:raise ValueError('One initial head per node required.')
    if any(not -5<h<15 for h in heads):raise ValueError('Head outside the declared rigid-coordinate domain.')
    lines=model.read_text().splitlines();first_block=next(i for i,line in enumerate(lines) if line.startswith('create block;'))
    lines.insert(first_block,f'addtemplate;filename={MIXED_TEMPLATE}')
    extra=[]
    for i,h in enumerate(heads):
        values=dict(p,area=g['lumped_volume_m3'][i],depth=1,initial_coordinate=HEAD_ORIGIN+h/HEAD_SCALE,head_origin=HEAD_ORIGIN,head_scale=HEAD_SCALE,water_scale=MU,retention_time=RETENTION_TIME)
        extra.append(f'create block;type=A1 Mixed Head,name=Head{i},'+','.join(f'{k}={value:.17g}' for k,value in values.items()))
    for i in range(n):extra.append(f'create link;type=A1 Mixed Probe,name=HeadProbe{i},from=Node{i},to=Head{i}')
    first_setting=next(i for i,line in enumerate(lines) if line.startswith('setvalue;'));lines[first_setting:first_setting]=extra
    model.write_text('\n'.join(lines)+'\n')
    write_json(folder/'full94_scope.json',dict(base_profile='hydrology.a1_scaled_source.render (unchanged)',base_unknowns=54,added_head_coordinates=n,total_unknowns=54+n,
                head_origin=HEAD_ORIGIN,head_scale_m=HEAD_SCALE,retention_time_day=RETENTION_TIME,water_scale_m3=MU,initial_head_m=heads,
                scope='Renderer extension and offline structural check only; no native execution, Full-Jacobian or native-sample-equivalence claim'))
    return model,initial,duration,declared
