"""Render-only structural check for the 94-unknown mixed pressure-head extension.

No native execution. Verifies the extended .ohq text has exactly one A1 Mixed
Head block and one zero-flow A1 Mixed Probe link per soil node, that no probe
name collides with an existing link name on the same node, and that the
original 54-unknown content (soil nodes, edges, rain, caps, ledgers) is
unchanged apart from the appended lines.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess

from hydrology.a1_mixed_full94 import render
from hydrology.a1_nodal_registration import register
from hydrology.a1_scaled_source import render as base_render
from validation.reference_history import write_json


def study(registration,source,output):
    registration,source,output=[Path(f).resolve() for f in (registration,source,output)]
    if subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True).strip():
        raise ValueError('Exact clean isolated source required.')
    case=json.loads(registration.read_text());variant=case['variants']['full'];nodal=register(case,8,4,'full');n=len(nodal['geometry']['nodes_m'])
    steps=50;output.mkdir(exist_ok=False)
    baseline=output/'baseline';baseline.mkdir();base_model,_,_,_=base_render(baseline,source,nodal,variant,steps);base_text=base_model.read_text()
    extended=output/'extended';extended.mkdir();file,_,_,_=render(extended,source,nodal,variant,steps);text=file.read_text()
    head_blocks=re.findall(r'^create block;type=A1 Mixed Head,name=(Head\d+),',text,re.M)
    probe_links=re.findall(r'^create link;type=A1 Mixed Probe,name=(HeadProbe\d+),from=(Node\d+),to=(Head\d+)$',text,re.M)
    existing_link_names=set(re.findall(r'^create link;type=[^,]+,name=(\w+),',text,re.M))-{p for p,_,_ in probe_links}
    stripped=[line for line in text.splitlines() if not (line.startswith('create block;type=A1 Mixed Head,') or line.startswith('create link;type=A1 Mixed Probe,') or ('a1_mixed_pressure_water.json' in line and line.startswith('addtemplate;')))]
    base_equivalent='\n'.join(stripped).replace(str(extended),str(baseline))==base_text.rstrip('\n')
    result=dict(
        total_nodes=n,
        head_blocks_found=len(head_blocks),head_blocks_unique=len(set(head_blocks)),
        probe_links_found=len(probe_links),probe_links_unique=len({p for p,_,_ in probe_links}),
        every_node_has_one_head=set(head_blocks)=={f'Head{i}' for i in range(n)},
        every_node_has_one_probe=({f for _,f,_ in probe_links}=={f'Node{i}' for i in range(n)} and {t for _,_,t in probe_links}=={f'Head{i}' for i in range(n)}),
        probe_names_collide_with_existing_links=bool({p for p,_,_ in probe_links}&existing_link_names),
        baseline_content_unchanged_apart_from_appended_lines=base_equivalent,
        total_unknowns=54+n,
    )
    result['passed']=(result['head_blocks_found']==n and result['head_blocks_unique']==n and
                       result['probe_links_found']==n and result['probe_links_unique']==n and
                       result['every_node_has_one_head'] and result['every_node_has_one_probe'] and
                       not result['probe_names_collide_with_existing_links'] and
                       result['baseline_content_unchanged_apart_from_appended_lines'])
    result['scope']='Offline renderer/structural check only; no native execution, Full-Jacobian or native-sample-equivalence claim'
    write_json(output/'summary.json',result)
    if not result['passed']:raise ValueError('Structural check failed; preserve rendered text for diagnosis.')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','source','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.source,a.output);print('full94 renderer structural check:',r['passed'])


if __name__=='__main__':main()
