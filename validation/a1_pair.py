"""Bounded native saturated pair/axis/interface refinement controls."""
import argparse
from pathlib import Path
from hydrology.a1_pair import trial
from validation.reference_history import write_json


def study(output):
    output=Path(output).resolve()
    # The caller may reserve the parent for a frozen plan; each native run must be new.
    output.mkdir(parents=True,exist_ok=False)
    records=[];refinement=[]
    for axis in ('x','y'):
        for layer in (1.,.2):
            group=[]
            for steps in (50,100,200):
                folder=output/f'{axis}_layer{layer:g}_n{steps}'
                try:result=trial(folder,axis,layer,steps)
                except Exception as error:
                    write_json(output/'summary.json',dict(passed=False,error=str(error),completed=records))
                    raise
                write_json(folder/'summary.json',result)
                records.append({k:v for k,v in result.items() if k!='raw'})
                group.append(result)
            errors=[r['max_continuous_head_error_m'] for r in group]
            ratios=[a/b for a,b in zip(errors,errors[1:])]
            refinement.append(dict(axis=axis,layer_b=layer,continuous_errors_m=errors,ratios=ratios,
                                   passed=min(ratios)>1.7 and errors[-1]<.001))
        for name,kwargs in [('hydrostatic',dict(hydrostatic=True)),('reverse',dict(reverse=True))]:
            folder=output/f'{axis}_{name}'
            result=trial(folder,axis,steps=100,**kwargs)
            write_json(folder/'summary.json',result)
            records.append({k:v for k,v in result.items() if k!='raw'})
    summary=dict(passed=all(r['passed'] for r in records) and all(r['passed'] for r in refinement),
                 runs=records,refinement=refinement,scope='N2a saturated pair only; nonlinear/skew/physical validation remains open')
    write_json(output/'summary.json',summary)
    return summary


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    result=study(args.output)
    print('Passed:',result['passed'],'Native runs:',len(result['runs']))
    if not result['passed']:raise SystemExit('Saturated pair criteria failed; evidence retained.')


if __name__=='__main__':main()
