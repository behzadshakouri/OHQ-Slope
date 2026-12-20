"""Check A1 constitutive equations in native OHQ JSON, independently of geometry."""
import argparse
import json
from pathlib import Path
from hydrology.a1_material import from_a1_parameters,evaluate
from validation.reference_history import write_json,sha256

HEADS=(-100.,-10.,-2.,-.1,-.01,-.001,0.,.001,.5,5.)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parameters',type=Path,required=True,help='External params_A1.json; originals are read only')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    output=args.output.resolve(); source=args.parameters.resolve()
    if output.exists() or source.parent==output or source.parent in output.parents:
        parser.error('Choose a fresh output directory outside the supplied package.')
    source_hash=sha256(source)
    parameters=json.loads(source.read_text());states=[]
    labels=[]
    for variant in ('full','split'):
        # Include all three physical layer multipliers plus the unscaled upper zone.
        for layer,mult in enumerate([1.,*parameters[variant]['layers']]):
            p=from_a1_parameters(parameters[variant],mult)
            for head in HEADS:
                states.append(dict(head_m=head,material=p))
                labels.append(dict(variant=variant,layer_index=layer,head_m=head))
    try:
        result=evaluate(output,states)
    except Exception as error:
        if output.exists():
            write_json(output/'summary.json',dict(passed=False,error=str(error),scope='Material-only diagnostic'))
        raise
    if sha256(source)!=source_hash:
        write_json(output/'summary.json',dict(passed=False,error='Parameter source changed during run.'))
        raise ValueError('Parameter source changed during run.')
    result.update(labels=labels,parameter_source=str(source),parameter_sha256=source_hash,
                  parameter_source_unchanged=True,validation_runner_sha256=sha256(__file__))
    write_json(output/'summary.json',result)
    print(json.dumps(dict(passed=result['passed'],states=len(states),maximum_absolute_error=result['maximum_absolute_error']),indent=2))


if __name__=='__main__':main()
