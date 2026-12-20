"""Register the actual reviewed A1 hydrology case; never run supplied scripts."""
import argparse
from pathlib import Path
from hydrology.a1_registration import register
from validation.reference_history import write_json


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv);source=a.source.resolve();output=a.output.resolve()
    if output.exists() or output==source or source in output.parents:p.error('Choose a new output outside supplied sources.')
    result=register(source);output.parent.mkdir(parents=True,exist_ok=True);write_json(output,result)
    print('Registered:',result['case_id'],'grids:',[(r['id'],r['mesh']['active_cells']) for r in result['grids']],
          'native executable:',result['ready_for_native_forward'])


if __name__=='__main__':main()
