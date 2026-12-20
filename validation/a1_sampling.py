"""Bounded native point-pressure operator checks for the registered A1 case."""
import argparse
import json
from pathlib import Path

from hydrology.a1_sampling import trial,FIELDS
from validation.reference_history import sha256,write_json


def study(registration,derivative,output):
    registration,derivative,output=[Path(p).resolve() for p in (registration,derivative,output)]
    hashes=dict(registration=sha256(registration),derivative=sha256(derivative))
    case=json.loads(registration.read_text());prepared=json.loads(derivative.read_text())
    if (case.get('schema')!='ohq-slope.a1-registration.v1' or prepared.get('schema')!='ohq-slope.a1-mesh-derivative.v1'
            or prepared['source_registration_sha256']!=hashes['registration'] or not prepared['passed']):
        raise ValueError('Matching reviewed registrations required.')
    output.mkdir(parents=True,exist_ok=False);records=[]
    for family,grids in [('original',case['grids']),('agglomerated',prepared['grids'])]:
        for grid in grids:
            grid_id=grid.get('id',grid.get('source_grid_id'))
            for fit,variant in case['variants'].items():
                for field in FIELDS:
                    folder=output/f'{family}_{grid_id}_{fit}_{field}'
                    result=trial(folder,grid['mesh'],variant,field);write_json(folder/'summary.json',result)
                    records.append(dict(family=family,grid=grid_id,fit=fit,**result))
                    write_json(output/'partial.json',records)
    unchanged=hashes==dict(registration=sha256(registration),derivative=sha256(derivative))
    result=dict(passed=unchanged and all(x['passed'] for x in records),source_unchanged=unchanged,source_sha256=hashes,
                records=records,ready_for_native_forward=False,physical_validation=False,
                source_pressure_observation_available=case['observations']['available_source_pressure_sensors'],
                scope='Manufactured-field point sampling, not a reconstructed empirical sensor history')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('registration','derivative','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.derivative,a.output)
    print('Point sampling passed:',r['passed'],'native cases:',len(r['records']))
    if not r['passed']:raise SystemExit('Sensor operator gate failed; artifacts retained.')


if __name__=='__main__':main()
