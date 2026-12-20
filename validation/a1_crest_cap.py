"""Bounded local A1 saturated crest-cap transient controls."""
import argparse
import json
from pathlib import Path

from hydrology.a1_crest_cap import run,MODES
from validation.reference_history import sha256,write_json


def study(registration,output):
    registration,output=Path(registration).resolve(),Path(output).resolve();digest=sha256(registration)
    case=json.loads(registration.read_text())
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    output.mkdir(parents=True,exist_ok=False);records=[];refinement=[]
    for fit,variant in case['variants'].items():
        for mode in MODES:
            group=[]
            for steps in (50,100,200):
                folder=output/f'{fit}_{mode}_{steps}'
                result=run(folder,variant,mode,steps);write_json(folder/'summary.json',result)
                row=dict(fit=fit,**{k:v for k,v in result.items() if k!='raw'});records.append(row);group.append(row)
                write_json(output/'partial.json',records)
            errors=[r['errors']['continuous_head_m'] for r in group]
            ratios=[errors[i]/errors[i+1] if errors[i+1]>1e-12 else None for i in range(2)]
            checks=dict(finest_continuous_head=errors[-1]<=.002,
                        time_refinement=mode=='below_cap' or all(v is not None and v>=1.6 for v in ratios))
            refinement.append(dict(fit=fit,mode=mode,continuous_errors_m=errors,refinement_ratios=ratios,criteria=checks,passed=all(checks.values())))
    unchanged=sha256(registration)==digest
    result=dict(passed=unchanged and all(r['passed'] for r in records) and all(r['passed'] for r in refinement),records=records,refinement=refinement,
                source_unchanged=unchanged,registration_sha256=digest,ready_for_native_forward=False,
                scope='Local saturated crest-cap accounting/time integration; not source FEM active-set or physical validation')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registration',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=study(a.registration,a.output);print('Crest-cap controls passed:',r['passed'],'native cases:',len(r['records']))
    if not r['passed']:raise SystemExit('Crest gate failed; artifacts retained.')


if __name__=='__main__':main()
