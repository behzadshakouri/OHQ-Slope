"""Bounded twelve-run nonlinear two-cell A1 verification."""
import argparse
from pathlib import Path
from hydrology.a1_unsaturated import trial
from validation.reference_history import write_json


def study(output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    records=[];refinement=[]
    for axis in ('x','y'):
        for layer in (1.,.2):
            errors=[]
            for steps in (50,100,200):
                folder=output/f'{axis}_layer{layer:g}_n{steps}'
                try:result=trial(folder,axis,layer,steps)
                except Exception as error:
                    write_json(output/'summary.json',dict(passed=False,error=str(error),completed=records))
                    raise
                write_json(folder/'summary.json',result)
                records.append({k:v for k,v in result.items() if k not in ('raw','rk4_reference')})
                errors.append(result['max_continuous_head_error_m'])
            ratios=[a/b for a,b in zip(errors,errors[1:])]
            refinement.append(dict(axis=axis,layer_b=layer,errors_m=errors,ratios=ratios,
                                   passed=min(ratios)>1.7 and errors[-1]<.002))
    result=dict(passed=all(r['passed'] for r in records) and all(r['passed'] for r in refinement),
                runs=records,refinement=refinement,scope='N2b only; saturation crossing and spatial/skew controls remain open')
    write_json(output/'summary.json',result)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv);result=study(args.output)
    print('Passed:',result['passed'],'Native runs:',len(result['runs']))
    if not result['passed']:raise SystemExit('Unsaturated criteria failed; original evidence retained.')


if __name__=='__main__':main()
