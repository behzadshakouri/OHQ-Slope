"""Six closed native element pulses; implementation success keeps extrema explicit."""
import argparse
import json
from pathlib import Path

from hydrology.a1_elements import mesh
from hydrology.a1_element_transient import trial
from hydrology.column import ROOT
from validation.reference_history import sha256,write_json


def study(registration,output,resume_from=None):
    registration,output=Path(registration).resolve(),Path(output).resolve();case=json.loads(registration.read_text());digest=sha256(registration)
    if case.get('schema')!='ohq-slope.a1-registration.v1':raise ValueError('Reviewed A1 registration required.')
    files=[ROOT/f for f in ('hydrology/a1_element_transient.py','hydrology/a1_element_applied.py','hydrology/a1_element_native.py','hydrology/a1_elements.py','components/a1_reference_soil.json','components/a1_element_probe.json')]+[Path(__file__)]
    fingerprints={str(f):sha256(f) for f in files};output.mkdir(parents=True,exist_ok=False);geometry=mesh(8,4,case['source_metadata']);records=[];refinement=[]
    for fit,variant in case['variants'].items():
        group=[]
        for steps in (50,100,200):
            folder=output/f'{fit}_{steps}';replay=Path(resume_from)/folder.name if resume_from else None
            if replay is not None and not (replay/'raw_observations.txt').is_file():replay=None
            r=trial(folder,geometry,variant,steps,raw_replay=replay);write_json(folder/'summary.json',r);row=dict(fit=fit,**{k:v for k,v in r.items() if k!='raw'});group.append(row);records.append(row);write_json(output/'partial.json',records)
        errors=[r['errors']['continuous_head_m'] for r in group];ratios=[errors[i]/errors[i+1] for i in (0,1)]
        criteria=dict(finest_continuous=errors[-1]<=1e-6,time_order=all(v>=1.6 for v in ratios),requested_steps=all(r['actual_steps']==r['steps'] for r in group))
        refinement.append(dict(fit=fit,continuous_errors_m=errors,refinement_ratios=ratios,criteria=criteria,passed=all(criteria.values())))
    unchanged=digest==sha256(registration) and all(sha256(f)==h for f,h in fingerprints.items()) and all(sha256(Path(case['source'])/f)==h for f,h in case['source_sha256'].items())
    result=dict(passed=unchanged and all(r['passed'] for r in records) and all(r['passed'] for r in refinement),records=records,refinement=refinement,source_unchanged=unchanged,registration_sha256=digest,code_sha256=fingerprints,
                maximum_principle_passed=all(r['maximum_principle_passed'] for r in records),ready_for_native_forward=False,
                scope='Pinned saturated closed element implementation/time/conservation; native extrema retained, no spatial/physical promotion')
    write_json(output/'summary.json',result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registration',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--resume-from',type=Path)
    a=p.parse_args();r=study(a.registration,a.output,a.resume_from);print('Closed element implementation passed:',r['passed'],'native cases:',len(r['records']),'maximum principle:',r['maximum_principle_passed'])
    if not r['passed']:raise SystemExit('Closed element implementation gate failed; evidence retained.')


if __name__=='__main__':main()
