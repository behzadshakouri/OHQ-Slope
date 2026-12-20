"""Bounded actual-A1 layer/tensor frozen-field native checks."""
import argparse
import json
from pathlib import Path
from hydrology.a1_tensor_frozen import trial,FIELDS
from validation.reference_history import sha256,write_json


def study(registration,derivative,output):
    registration,derivative,output=Path(registration).resolve(),Path(derivative).resolve(),Path(output).resolve()
    hashes=dict(registration=sha256(registration),derivative=sha256(derivative))
    case=json.loads(registration.read_text());prepared=json.loads(derivative.read_text())
    if (case.get('schema')!='ohq-slope.a1-registration.v1' or prepared.get('schema')!='ohq-slope.a1-mesh-derivative.v1'
            or prepared['source_registration_sha256']!=hashes['registration'] or not prepared['passed']):
        raise ValueError('Require matching canonical and conservative mesh registrations.')
    output.mkdir(parents=True,exist_ok=False);records=[]
    try:
        for family,grids in [('original',case['grids']),('agglomerated',prepared['grids'])]:
            for grid in grids:
                grid_id=grid.get('id',grid.get('source_grid_id'))
                for fit,variant in case['variants'].items():
                    for field in FIELDS:
                        folder=output/f'{family}_{grid_id}_{fit}_{field}'
                        r=trial(folder,grid['mesh'],variant,field);write_json(folder/'summary.json',r)
                        records.append(dict(family=family,grid=grid_id,fit=fit,**{k:v for k,v in r.items() if k not in ('raw','basis','expected_flux_m3_day')}))
    except Exception as error:
        write_json(output/'summary.json',dict(passed=False,error=str(error),completed=records));raise
    unchanged=hashes==dict(registration=sha256(registration),derivative=sha256(derivative))
    result=dict(passed=all(r['passed'] for r in records) and unchanged,runs=records,source_unchanged=unchanged,
                source_sha256=hashes,ready_for_native_forward=False,scope='Frozen tensor/gradient checks only; applied flux/Jacobian/boundary/sampling gates remain')
    write_json(output/'summary.json',result);return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registration',type=Path,required=True);p.add_argument('--derivative',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv);r=study(a.registration,a.derivative,a.output);print('Passed:',r['passed'],'Native runs:',len(r['runs']))
    if not r['passed']:raise SystemExit('Frozen-field criteria failed; evidence retained.')


if __name__=='__main__':main()
