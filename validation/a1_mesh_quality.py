"""Derive conservative tiny-cell-prepared A1 meshes without altering registration."""
import argparse
from pathlib import Path
from hydrology.a1_mesh_quality import derive
from validation.reference_history import write_json


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registration',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv)
    if a.output.exists() or a.output.resolve()==a.registration.resolve():p.error('Preserve registration/results; choose a new output file.')
    result=derive(a.registration);a.output.parent.mkdir(parents=True,exist_ok=True);write_json(a.output,result)
    print('Passed:',result['passed'],'counts:',[(r['original_active_cells'],r['mesh']['active_cells']) for r in result['grids']],
          'LS rank:',[r['geometric_ls_assessment']['passed'] for r in result['grids']])
    if not result['passed']:raise SystemExit('Geometry criteria failed or legal merges exhausted; evidence retained.')


if __name__=='__main__':main()
