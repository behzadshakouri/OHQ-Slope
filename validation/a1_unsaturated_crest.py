"""Six dry cap-limited native A1 Soil controls with independent references."""
import argparse
import json
from pathlib import Path

from hydrology.a1_unsaturated_crest import run
from validation.reference_history import sha256,write_json


def study(registration,output):
    registration,output=Path(registration).resolve(),Path(output).resolve();digest=sha256(registration);case=json.loads(registration.read_text())
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    output.mkdir(parents=True,exist_ok=False);records=[];refinement=[]
    for fit,variant in case['variants'].items():
        group=[]
        for steps in (50,100,200):
            folder=output/f'{fit}_{steps}';r=run(folder,variant,steps);write_json(folder/'summary.json',r)
            row=dict(fit=fit,**{k:v for k,v in r.items() if k!='raw'});records.append(row);group.append(row);write_json(output/'partial.json',records)
        errors=[x['errors']['continuous_head_m'] for x in group];ratios=[errors[i]/errors[i+1] for i in range(2)]
        criteria=dict(finest_continuous=errors[-1]<=.01,time_order=all(v>=1.6 for v in ratios),requested_steps=all(x['actual_steps']==x['steps'] for x in group))
        refinement.append(dict(fit=fit,continuous_errors_m=errors,refinement_ratios=ratios,criteria=criteria,passed=all(criteria.values())))
    unchanged=sha256(registration)==digest
    result=dict(passed=unchanged and all(x['passed'] for x in records) and all(x['passed'] for x in refinement),records=records,refinement=refinement,source_unchanged=unchanged,registration_sha256=digest,
                ready_for_native_forward=False,scope='Local strictly unsaturated cap-limited Soil wetting; no crossing/spatial coupling or physical validation')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registration',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.output);print('Dry cap controls passed:',r['passed'],'native cases:',len(r['records']))
    if not r['passed']:raise SystemExit('Dry cap gate failed; evidence retained.')


if __name__=='__main__':main()
