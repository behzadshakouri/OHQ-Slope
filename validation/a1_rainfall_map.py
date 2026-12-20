"""Native finite-ledger checks for registered A1 crest and corner rainfall."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_rainfall_map import run,CONVENTIONS
from validation.reference_history import sha256,write_json


def study(registration,derivative,output):
    registration,derivative,output=[Path(p).resolve() for p in (registration,derivative,output)]
    hashes=dict(registration=sha256(registration),derivative=sha256(derivative))
    case=json.loads(registration.read_text());prepared=json.loads(derivative.read_text())
    if (case.get('schema')!='ohq-slope.a1-registration.v1' or prepared.get('schema')!='ohq-slope.a1-mesh-derivative.v1' or prepared['source_registration_sha256']!=hashes['registration'] or not prepared['passed']):
        raise ValueError('Matching reviewed canonical/conservative registrations required.')
    meta=case['source_metadata'];rainfall=case['rainfall'];width=case['unit_width_m'];intensity=rainfall['intensity_m_day']
    geometric=intensity*width*(meta['x_max']-meta['XS']);corner=intensity*width*(meta['XR']-meta['x_max'])/2
    if abs(geometric-24*rainfall['geometric_crest_only_m3_h'])>1e-11 or abs(corner-24*rainfall['source_lumped_corner_m3_h'])>1e-11:
        raise ValueError('Rain metadata does not match source geometry.')
    output.mkdir(parents=True,exist_ok=False);records=[]
    for family,grids in [('original',case['grids']),('agglomerated',prepared['grids'])]:
        for grid in grids:
            grid_id=grid.get('id',grid.get('source_grid_id'))
            for convention in CONVENTIONS:
                folder=output/f'{family}_{grid_id}_{convention}';r=run(folder,grid['mesh'],rainfall,width,convention)
                moment=[geometric*(meta['XS']+meta['x_max'])/2,geometric*meta['H']]
                if convention=='source_reference':moment=[m+corner*coordinate for m,coordinate in zip(moment,rainfall['corner_position_m'])]
                moment_error=max(abs(a-b) for a,b in zip(moment,r['mapping']['support_first_moment_m4_day']))
                r['support_first_moment_error_m4_day']=moment_error;r['criteria']['support_first_moment']=moment_error<=1e-10;r['passed']=all(r['criteria'].values())
                write_json(folder/'summary.json',r);records.append(dict(family=family,grid=grid_id,convention=convention,**{k:v for k,v in r.items() if k!='raw'}));write_json(output/'partial.json',records)
    unchanged=hashes==dict(registration=sha256(registration),derivative=sha256(derivative))
    result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,source_sha256=hashes,
                independently_derived_rates_m3_day=dict(geometric=geometric,corner=corner,source_reference=geometric+corner),
                ready_for_native_forward=False,scope='Registered forcing support and finite-ledger accounting, not soil infiltration or exact FEM nodal loading')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('registration','derivative','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.derivative,a.output);print('Rainfall mapping passed:',r['passed'],'native cases:',len(r['records']))
    if not r['passed']:raise SystemExit('Rainfall support/accounting failed; evidence retained.')


if __name__=='__main__':main()
