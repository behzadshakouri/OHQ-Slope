"""Bounded native inclined atmospheric/impermeable A1 boundary checks."""
import argparse
import json
from pathlib import Path

from hydrology.a1_boundary_flux import run
from validation.reference_history import sha256,write_json


def study(registration,derivative,output):
    registration,derivative,output=[Path(p).resolve() for p in (registration,derivative,output)];hashes=dict(registration=sha256(registration),derivative=sha256(derivative))
    case=json.loads(registration.read_text());prepared=json.loads(derivative.read_text())
    if (case.get('schema')!='ohq-slope.a1-registration.v1' or prepared.get('schema')!='ohq-slope.a1-mesh-derivative.v1' or prepared['source_registration_sha256']!=hashes['registration'] or not prepared['passed']):
        raise ValueError('Matching reviewed boundary registrations required.')
    output.mkdir(parents=True,exist_ok=False);records=[]
    for family,grids in [('original',case['grids']),('agglomerated',prepared['grids'])]:
        for grid in grids:
            grid_id=grid.get('id',grid.get('source_grid_id'))
            for fit,variant in case['variants'].items():
                folder=output/f'{family}_{grid_id}_{fit}';r=run(folder,grid['mesh'],variant);write_json(folder/'summary.json',r)
                records.append(dict(family=family,grid=grid_id,fit=fit,**{k:v for k,v in r.items() if k not in ('expected','raw')}));write_json(output/'partial.json',records)
    unchanged=hashes==dict(registration=sha256(registration),derivative=sha256(derivative))
    result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,source_sha256=hashes,
                ready_for_native_forward=False,scope='Frozen all-face tensor/one-way/sealed boundary algebra with imposed gradients and finite ledgers')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('registration','derivative','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.derivative,a.output);print('Boundary probes passed:',r['passed'],'native batches:',len(r['records']))
    if not r['passed']:raise SystemExit('Boundary gate failed; artifacts retained.')


if __name__=='__main__':main()
