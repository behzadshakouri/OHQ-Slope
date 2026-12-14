"""Native frozen-field skew-flux benchmark; not physical slope validation."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from hydrology.column import BINARY, ROOT
from hydrology.polygon_flux import frozen_head_trial
from validation.polygon_mesh import preflight


def benchmark(folder, mesh):
    folder=Path(folder)
    cases=[]
    for name,gx,gz in [('x',1.,0.),('z',0.,1.),('mixed',.7,-.4),('constant',0.,0.)]:
        heads=[2+gx*c['centroid_m'][0]+gz*c['centroid_m'][1] for c in mesh['cells']]
        run=frozen_head_trial(folder/name,mesh,heads,conductivity=.3)
        max_gradient_error=0.;max_flux_error=0.;uncorrected_error=0.
        for k in range(len(heads)):
            for prefix,target in [('gradient_x',gx),('gradient_z',gz)]:
                max_gradient_error=max(max_gradient_error,max(abs(v-target) for _,v in run['raw'][f'{prefix}_{k}'][1:]))
        for k,face in enumerate(mesh['internal_faces']):
            a,b=face['endpoints_m']
            length=math.dist(a,b)
            n=[(b[1]-a[1])/length,-(b[0]-a[0])/length]
            u,v=[mesh['cells'][j]['centroid_m'] for j in face['cells']]
            if sum(n[j]*(v[j]-u[j]) for j in (0,1))<0:n=[-q for q in n]
            expected=-.3*length*(gx*n[0]+gz*n[1])
            max_flux_error=max(max_flux_error,max(abs(value-expected) for _,value in run['raw'][f'darcy_flux_{k}'][1:]))
            uncorrected_error=max(uncorrected_error,max(abs(value-expected)/length for _,value in run['raw'][f'uncorrected_flux_{k}'][1:]))
        case=dict(field=name,gradient=[gx,gz],max_native_gradient_error=max_gradient_error,
                  max_corrected_face_flux_error_m3_day=max_flux_error,
                  max_uncorrected_flux_error_per_unit_face_m_day=uncorrected_error,
                  passed=max_gradient_error<1e-10 and max_flux_error<1e-10,run=run)
        (folder/f'{name}.json').write_text(json.dumps(case,indent=2,allow_nan=False)+'\n')
        cases.append({k:v for k,v in case.items() if k!='run'})
    return dict(scope='Constant-K affine native expression check; flow=0 in these probes',
                columns=mesh['columns'],layers=mesh['layers'],active_cells=mesh['active_cells'],
                cases=cases,passed=all(c['passed'] for c in cases))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('geometry',type=Path,help='JSON with polygon_m vertices')
    parser.add_argument('--columns',type=int,default=4)
    parser.add_argument('--layers',type=int,default=7)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    folder=args.output.parent/(args.output.stem+'_files')
    if args.output.exists() or folder.exists():
        parser.error('Choose a new output path; prior study outcomes are preserved.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    try:
        polygon=json.loads(args.geometry.read_text())['polygon_m']
        mesh=preflight(polygon,args.columns,args.layers)
        result=benchmark(folder,mesh)
        sources=['hydrology/polygon_flux.py','hydrology/polygon_diagnostic.py',
                 'validation/polygon_flux.py','validation/polygon_mesh.py','components/polygon_flux.json']
        result.update(state='completed',geometry_sha256=hashlib.sha256(args.geometry.read_bytes()).hexdigest(),
                      binary_sha256=hashlib.sha256(BINARY.read_bytes()).hexdigest(),
                      source_sha256={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in sources},
                      build=json.loads((BINARY.parent/'build.json').read_text()))
    except Exception as error:
        args.output.write_text(json.dumps(dict(state='failed',passed=False,error=str(error)),indent=2)+'\n')
        raise
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    if not result['passed']:raise SystemExit('Affine flux check failed; evidence retained.')


if __name__=='__main__':main()
