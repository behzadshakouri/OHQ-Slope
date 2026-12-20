"""Bounded saturated A1 spatial/series-interface accuracy study."""
import argparse
from pathlib import Path
from hydrology.a1_spatial import trial
from validation.reference_history import write_json


def study(output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    records=[];refinement=[]
    for axis in ('x','y'):
        for contrast in (1.,.2):
            errors=[]
            for cells in (8,16,32):
                folder=output/f'{axis}_layer{contrast:g}_n{cells}'
                try:r=trial(folder,axis,contrast,cells)
                except Exception as error:
                    write_json(output/'summary.json',dict(passed=False,error=str(error),completed=records));raise
                write_json(folder/'summary.json',r)
                records.append({k:v for k,v in r.items() if k!='raw'});errors.append(r['max_spatial_head_error_m'])
            ratios=[a/b for a,b in zip(errors,errors[1:])]
            refinement.append(dict(axis=axis,contrast=contrast,spatial_errors_m=errors,ratios=ratios,
                                   passed=min(ratios)>3 and errors[-1]<.0005))
    result=dict(passed=all(r['passed'] for r in records) and all(r['passed'] for r in refinement),runs=records,refinement=refinement,
                scope='N2c orthogonal saturated spatial gate only; wet/dry and skew gates remain')
    write_json(output/'summary.json',result);return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv);r=study(a.output);print('Passed:',r['passed'],'Native runs:',len(r['runs']))
    if not r['passed']:raise SystemExit('Spatial controls failed; evidence retained.')


if __name__=='__main__':main()
