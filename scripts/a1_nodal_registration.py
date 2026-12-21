"""Audit source-compatible nodal registration against guarded source artifacts."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_nodal_registration import GRIDS,register,observe
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json


def study(registration,reference,output):
    registration,reference,output=[Path(p).resolve() for p in (registration,reference,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    inputs={str(Path(case['source'])/f):h for f,h in case['source_sha256'].items()}
    if any(sha256(f)!=h for f,h in inputs.items()):raise ValueError('Registered source changed.')
    metadata=json.loads((reference/'summary.json').read_text())
    if metadata['source_solver_sha256']!=case['source_sha256']['richards2d.py'] or metadata['source_transient_solve_called']:raise ValueError('Guarded source reference required.')
    files=[ROOT/f for f in ('hydrology/a1_nodal_registration.py','hydrology/a1_elements.py','validation/a1_nodal_reference.py','scripts/a1_nodal_registration.py')]+list(reference.glob('*.json'))
    hashes={str(p):sha256(p) for p in files};output.mkdir(parents=True,exist_ok=False);records=[]
    for nx,nz in GRIDS:
        for fit in case['variants']:
            r=register(case,nx,nz,fit);ref=json.loads((reference/f'{fit}_x{nx}_z{nz}.json').read_text());nodes=r['geometry']['nodes_m'];errors={}
            errors['geometry_m']=max(abs(a-b) for p,q in zip(nodes,ref['nodes_m']) for a,b in zip(p,q))
            errors['nodal_rain_m3_day']=max(abs(a-b) for a,b in zip(r['rain_total_m3_day'],ref['rain_total_m3_day']))
            errors['initial_head_m']=max(abs(a-b) for a,b in zip(r['initial_head_m'],ref['initial_head_m']))
            errors['cap_head_m']=max(abs(c['head_cap_m']-(ref['threshold_heads_m'][int(i)] if c['role']=='crest' else 0.)) for i,c in r['pressure_caps'].items())
            errors['sensor_kPa']=max(abs(observe(r,heads)[s]-ref['source_sensor_kPa'][s][j]) for j,heads in enumerate(ref['synthetic_heads_m']) for s in r['sensors'])
            errors['sensor_weight_sum']=max(abs(math.fsum(s['weights'])-1) for s in r['sensors'].values())
            errors['sensor_position_m']=max(abs(math.fsum(w*nodes[i][axis] for i,w in zip(s['nodes'],s['weights']))-s['position_m'][axis]) for s in r['sensors'].values() for axis in (0,1))
            totals={k:math.fsum(r['rain_'+k+'_m3_day'])/24 for k in ('geometric','corner','total')};errors['source_total_rain_m3_h']=abs(totals['total']-.2925);errors['geometric_total_m3_h']=abs(totals['geometric']-.288);errors['corner_total_m3_h']=abs(totals['corner']-.0045)
            criteria={k:v<=(1e-11 if k=='sensor_kPa' else 1e-12) for k,v in errors.items()}
            criteria.update(node_count=len(nodes)==len(ref['nodes_m']),seepage_ownership=r['seepage_nodes']==ref['seepage_nodes'],crest_ownership=r['crest_nodes']==ref['crest_nodes'],disjoint_caps=not bool(set(r['seepage_nodes'])&set(r['crest_nodes'])),unique_corner_owner=[i for i,q in enumerate(r['rain_corner_m3_day']) if q]!=[] and [i for i,q in enumerate(r['rain_corner_m3_day']) if q]==[r['corner_node']],nonnegative_rain=min(r['rain_total_m3_day'])>=0,convex_sensor_weights=all(0<=w<=1 for s in r['sensors'].values() for w in s['weights']),rain_only_on_crest=all(not q or i in r['crest_nodes'] for i,q in enumerate(r['rain_total_m3_day'])))
            write_json(output/f'{fit}_x{nx}_z{nz}.json',r)
            records.append(dict(fit=fit,nx=nx,nz=nz,nodes=len(nodes),passed=all(criteria.values()),criteria=criteria,errors=errors,rain_m3_h=totals,seepage_nodes=len(r['seepage_nodes']),crest_nodes=len(r['crest_nodes']),sensors=len(r['sensors'])))
    unchanged=sha256(registration)==digest and all(sha256(f)==h for f,h in {**hashes,**inputs}.items());result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,source_and_profile_unchanged=unchanged,ready_for_native_forward=False,source_active_set_equals_native_complementarity=False,scope='Offline nodal loading/caps/sensor registration only; no native/transient or physical validation')
    write_json(output/'provenance.json',dict(registration_sha256=digest,profile_and_reference_sha256=hashes,source_sha256=inputs));write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('registration','reference','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.reference,a.output);print('Nodal registration passed:',r['passed'])
    if not r['passed']:raise SystemExit('Registration gates failed; preserve artifacts.')


if __name__=='__main__':main()
