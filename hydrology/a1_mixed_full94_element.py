"""Static 94-unknown mixed pressure-head extension of the GENERIC (uniform-pressure)
eta=X/mu element profile -- the same base N3g11b already qualified its Full-Jacobian
derivative check against. Distinct from hydrology.a1_mixed_full94, which extends the
real per-node registered-head, rain-forced a1_scaled_source profile instead; that
extension's own native check is a separate, later sub-step.
"""
from pathlib import Path

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_mixed_pressure_water import TEMPLATE as MIXED_TEMPLATE,HEAD_ORIGIN,HEAD_SCALE,RETENTION_TIME
from hydrology.a1_scaled_element import render as element_render
from hydrology.a1_scaled_water import MU
from validation.reference_history import write_json


def render(folder,source,nodal,variant,pressure,*,dt=.1,relative_step=1e-8):
    folder=Path(folder).resolve();model,payload,storage=element_render(folder,source,nodal,variant,pressure,dt=dt,relative_step=relative_step)
    g=nodal['geometry'];n=len(g['nodes_m']);p=nodal_material(variant)
    if not -5<pressure<15:raise ValueError('Head outside the declared rigid-coordinate domain.')
    lines=model.read_text().splitlines();first_block=next(i for i,line in enumerate(lines) if line.startswith('create block;'))
    lines.insert(first_block,f'addtemplate;filename={MIXED_TEMPLATE}')
    extra=[]
    for i in range(n):
        values=dict(p,area=g['lumped_volume_m3'][i],depth=1,initial_coordinate=HEAD_ORIGIN+pressure/HEAD_SCALE,head_origin=HEAD_ORIGIN,head_scale=HEAD_SCALE,water_scale=MU,retention_time=RETENTION_TIME)
        extra.append(f'create block;type=A1 Mixed Head,name=Head{i},'+','.join(f'{k}={value:.17g}' for k,value in values.items()))
    for i in range(n):extra.append(f'create link;type=A1 Mixed Probe,name=HeadProbe{i},from=Node{i},to=Head{i}')
    first_setting=next(i for i,line in enumerate(lines) if line.startswith('setvalue;'));lines[first_setting:first_setting]=extra
    model.write_text('\n'.join(lines)+'\n')
    write_json(folder/'full94_element_scope.json',dict(base_profile='hydrology.a1_scaled_element.render (unchanged)',base_unknowns=54,added_head_coordinates=n,total_unknowns=54+n,
                uniform_pressure_m=pressure,head_origin=HEAD_ORIGIN,head_scale_m=HEAD_SCALE,retention_time_day=RETENTION_TIME,water_scale_m3=MU,
                scope='Generic uniform-pressure extension only, matching the N3g11b generic derivative check state; no registered per-node heads, no rain forcing, no source-profile claim'))
    return model,payload,storage
