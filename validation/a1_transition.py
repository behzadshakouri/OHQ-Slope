"""Bounded forced and coupled wet/dry saturation-transition controls."""
import argparse
from pathlib import Path
from hydrology.a1_transition import run
from validation.reference_history import write_json


def study(output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False);records=[];refinement=[]
    try:
        for direction in ('wet','dry'):
            for steps in (50,100,200):
                folder=output/f'forced_{direction}_n{steps}';r=run(folder,direction,steps=steps,coupled=False)
                write_json(folder/'summary.json',r);records.append({k:v for k,v in r.items() if k!='raw'})
        for axis in ('x','y'):
            for direction in ('wet','dry'):
                errors=[];events=[]
                for steps in (50,100,200):
                    folder=output/f'coupled_{axis}_{direction}_n{steps}';r=run(folder,direction,axis,steps,coupled=True)
                    write_json(folder/'summary.json',r);records.append({k:v for k,v in r.items() if k!='raw'})
                    errors.append(r['maxima']['water_error']);events.append(r['event_error_fraction'])
                ratios=[a/b for a,b in zip(errors,errors[1:])]
                refinement.append(dict(axis=axis,direction=direction,water_errors=errors,ratios=ratios,event_errors=events,
                                       passed=min(ratios)>1.5 and errors[-1]<1e-5 and events[-1]<.01))
    except Exception as error:
        write_json(output/'summary.json',dict(passed=False,error=str(error),completed=records));raise
    result=dict(passed=all(r['passed'] for r in records) and all(r['passed'] for r in refinement),
                runs=records,refinement=refinement,scope='N2d single-cell transition only; nonlinear spatial/skew gates remain')
    write_json(output/'summary.json',result);return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv);r=study(a.output);print('Passed:',r['passed'],'Native runs:',len(r['runs']))
    if not r['passed']:raise SystemExit('Transition criteria failed; evidence retained.')


if __name__=='__main__':main()
