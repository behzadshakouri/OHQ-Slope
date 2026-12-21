"""Bounded zero-pressure nodal cap conditioning with fitted source materials."""
import argparse
import json
from pathlib import Path

from hydrology.a1_elements import mesh
from hydrology.a1_zero_cap import run
from hydrology.column import ROOT
from scripts.a1_element_nonlinear import candidate
from validation.reference_history import sha256,write_json


def study(source,build,registration,output):
    source,build,registration,output=[Path(p).resolve() for p in (source,build,registration,output)];case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    inputs={str(Path(case['source'])/f):h for f,h in case['source_sha256'].items()}
    if any(sha256(f)!=h for f,h in inputs.items()):raise ValueError('Registered source changed.')
    files=[ROOT/f for f in ('hydrology/a1_zero_cap.py','hydrology/a1_node_cap.py','components/a1_node_cap.json','components/a1_reference_soil.json','components/a1_exchange_diagnostic.json','scripts/a1_element_nonlinear.py')]+[Path(__file__)]
    fingerprints={str(f):sha256(f) for f in files};output.mkdir(parents=True,exist_ok=False);binary,provenance=candidate(source,build,output);provenance.update(profile_sha256=fingerprints,registration_sha256=digest,source_inputs_sha256=inputs);write_json(output/'provenance.json',provenance)
    g=mesh(8,4,case['source_metadata']);volumes=[('unit',1.),('nonunit',.37),('coarse_min',min(g['lumped_volume_m3']))];write_json(output/'volumes.json',dict(volumes=volumes,selection='Frozen unit/nonunit/source coarse minimum, no parameter search'))
    records=[];current='initial'
    try:
        for fit,variant in case['variants'].items():
            material=variant['regions'][3]['native_material']
            for label,volume in volumes:
                for mode in ('activation','release'):
                    for steps in (50,100,200):
                        current=f'{fit}_{label}_{mode}_{steps}'
                        if sha256(binary)!=provenance['binary_sha256'] or any(sha256(f)!=h for f,h in fingerprints.items()):raise ValueError('Candidate/profile changed.')
                        folder=output/current;r=run(folder,source,binary,material,volume,mode,steps);write_json(folder/'summary.json',r);records.append(dict(fit=fit,volume_label=label,**{k:v for k,v in r.items() if k!='raw'}));write_json(output/'partial.json',records);print(current,r['passed'],flush=True)
    except Exception as error:
        write_json(output/'failure.json',dict(passed=False,case=current,error_type=type(error).__name__,error=str(error),completed_records=records));raise
    unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in fingerprints.items()) and all(sha256(f)==h for f,h in inputs.items()) and all(sha256(source/f)==h for f,h in provenance['tracked_source_sha256'].items())
    result=dict(passed=unchanged and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,ready_for_native_forward=False,
                scope='Isolated zero-pressure cap water/head conditioning, no coupled element conductivity/saturation/boundary history validation')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','build','registration','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();r=study(a.source,a.build,a.registration,a.output);print('Zero-cap conditioning passed:',r['passed'])
    if not r['passed']:raise SystemExit('Zero-cap conditioning gate failed; artifacts retained.')


if __name__=='__main__':main()
