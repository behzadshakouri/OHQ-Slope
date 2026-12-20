"""Bounded unsaturated steady spatial and hydrostatic accuracy controls."""
import argparse
from pathlib import Path
from hydrology.a1_steady_space import trial
from validation.reference_history import write_json


def study(output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False);records=[];refinement=[]
    try:
        for axis in ('x','y'):
            for contrast in (1.,.2):
                errors=[];fluxes=[]
                for cells in (8,16,32):
                    folder=output/f'{axis}_layer{contrast:g}_n{cells}';r=trial(folder,axis,contrast,cells)
                    write_json(folder/'summary.json',r);records.append({k:v for k,v in r.items() if k!='raw'})
                    errors.append(r['max_head_spatial_error_m']);fluxes.append(r['max_flux_relative_error'])
                if axis=='x':
                    head_ratios=[a/b for a,b in zip(errors,errors[1:])];flux_ratios=[a/b for a,b in zip(fluxes,fluxes[1:])]
                    refinement.append(dict(contrast=contrast,head_errors_m=errors,flux_relative_errors=fluxes,
                        head_ratios=head_ratios,flux_ratios=flux_ratios,
                        passed=min(head_ratios)>2.8 and min(flux_ratios)>2.8 and errors[-1]<.0005 and fluxes[-1]<.005))
    except Exception as error:
        write_json(output/'summary.json',dict(passed=False,error=str(error),completed=records));raise
    result=dict(passed=all(r['passed'] for r in records) and all(r['passed'] for r in refinement),runs=records,refinement=refinement,
                scope='Steady unsaturated spatial controls only; transient-front/skew/full-case gates remain')
    write_json(output/'summary.json',result);return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv);r=study(a.output);print('Passed:',r['passed'],'Native runs:',len(r['runs']))
    if not r['passed']:raise SystemExit('Unsaturated steady spatial criteria failed; evidence retained.')


if __name__=='__main__':main()
