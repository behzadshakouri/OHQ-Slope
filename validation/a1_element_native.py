"""Bounded coarse A1 native frozen element/third-node conductivity probes."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_elements import mesh,operator
from hydrology.a1_element_native import trial,inputs,FIELDS,PATTERNS,TEMPLATE
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json


def study(registration,output):
    registration,output=Path(registration).resolve(),Path(output).resolve();case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    source=Path(case['source'])
    if any(sha256(source/name)!=value for name,value in case['source_sha256'].items()):raise ValueError('Registered source inputs changed.')
    files=[TEMPLATE,ROOT/'hydrology/a1_element_native.py',ROOT/'hydrology/a1_elements.py',Path(__file__)]
    fingerprints={str(f):sha256(f) for f in files}
    geometry=mesh(8,4,case['source_metadata']);output.mkdir(parents=True,exist_ok=False);write_json(output/'geometry.json',geometry);records=[]
    for fit,variant in case['variants'].items():
        source_stiffness=operator(geometry,variant)['stiffness_m2_day']
        for pattern in PATTERNS:
            for field in FIELDS:
                folder=output/f'{fit}_{pattern}_{field}';r=trial(folder,geometry,variant,field,pattern)
                if pattern=='uniform':
                    heads,_,_=inputs(geometry,variant,field,pattern)
                    expected=[math.fsum(s*h for s,h in zip(row,heads)) for row in source_stiffness]
                    error=max(abs(a-b) for a,b in zip(r['native_residual_m3_day'],expected))
                    r['uniform_source_operator_error_m3_day']=error;r['criteria']['uniform_source_operator']=error<=1e-8;r['passed']=all(r['criteria'].values())
                write_json(folder/'summary.json',r);records.append(dict(fit=fit,**{k:v for k,v in r.items() if k!='raw'}));write_json(output/'partial.json',records)
    unchanged=digest==sha256(registration) and all(sha256(f)==value for f,value in fingerprints.items()) and all(sha256(source/name)==value for name,value in case['source_sha256'].items())
    summary=dict(passed=unchanged and all(r['passed'] for r in records),records=records,source_unchanged=unchanged,registration_sha256=digest,code_sha256=fingerprints,
                 geometry_sha256=sha256(output/'geometry.json'),ready_for_native_forward=False,
                 scope='Frozen coarse native JSON element/third-node means; flow=0, no Soil/state derivatives or physical validation')
    write_json(output/'summary.json',summary);return summary


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registration',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.output);print('Frozen element cases passed:',r['passed'],'native cases:',len(r['records']))
    if not r['passed']:raise SystemExit('Native element expression gate failed; evidence retained.')


if __name__=='__main__':main()
