"""Run offline polygon rainfall diagnostics with preserved inputs and outcomes."""
import argparse
import hashlib
import json
import copy
from pathlib import Path

from hydrology.column import ROOT, BINARY
from hydrology.polygon_rainfall import rainfall_trial


def boundary_capacity_check(folder, mesh, *, pressure_offset=0.):
    """Frozen H=z+offset: native surface capacity against a direct affine limit."""
    from hydrology.polygon_flux import frozen_head_trial
    from hydrology.polygon_rainfall import boundary_roles
    from hydrology.column import run_engine
    folder=Path(folder).resolve()
    heads=[c['centroid_m'][1]+pressure_offset for c in mesh['cells']]
    frozen_head_trial(folder/'head_probe',mesh,heads,conductivity=.3)
    definitions=json.loads((ROOT/'components/polygon_flux.json').read_text())
    block=copy.deepcopy(definitions['Polygon Gradient Probe'])
    block['K_sat']=dict(type='value',default='0.3',unit='m/day')
    link=copy.deepcopy(json.loads((ROOT/'components/polygon_surface.json').read_text())['Polygon Reviewed Excess Link'])
    link['flow']['expression']='0'  # Evaluate capacity only; no applied exchange.
    template=folder/'boundary_capacity_components.json'
    template.write_text(json.dumps({'Polygon Boundary Capacity Probe':block,
                                    'Polygon Boundary Capacity Link':link},indent=2)+'\n')
    lines=(folder/'head_probe/frozen_head.ohq').read_text().splitlines()
    lines=[line.replace('type=Polygon Gradient Probe,','type=Polygon Boundary Capacity Probe,') for line in lines]
    lines.insert(2,f'addtemplate;filename={template.resolve()}')
    lines.insert(3,f'addtemplate;filename={ROOT}/components/column_boundaries.json')
    top=[f for f in boundary_roles(mesh) if f['role']=='reviewed_rainfall']
    for k,face in enumerate(top):
        fields=','.join(f'{key}={face[key]:.17g}' for key in
                        ('face_z','face_area','normal_distance','tangent_x','tangent_z'))
        lines.extend([f'create block;type=Column Drainage Collector,name=BoundaryCollector{k}',
                      f'create link;type=Polygon Boundary Capacity Link,name=Boundary{k},from=Cell{face["cell"]},to=BoundaryCollector{k},{fields}',
                      f'create observation;type=Observation,name=boundary_capacity_{k},object=Boundary{k},'
                      'expression=zero_head_capacity,observed_data=,error_structure=normal,error_standard_deviation=1'])
    model=folder/'boundary_capacity.ohq';model.write_text('\n'.join(lines)+'\n')
    raw=run_engine(folder,model)
    errors=[]
    for k,face in enumerate(top):
        expected=.3*(face['horizontal_area_m2']-face['face_area']*pressure_offset/face['normal_distance'])
        errors.extend(abs(v-expected) for t,v in raw[f'boundary_capacity_{k}'] if t>1e-10)
    return dict(scope='Frozen affine capacity expression check; boundary flow deliberately zero',
                pressure_offset_m=pressure_offset,maximum_capacity_error_m3_day=max(errors),
                passed=max(errors)<1e-10,raw=raw)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path,help='JSON containing polygon_m and complete spec')
    parser.add_argument('--columns',type=int,default=4)
    parser.add_argument('--layers',type=int,default=7)
    parser.add_argument('--step-seconds',type=int,choices=[15,30])
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    folder=args.output.parent/(args.output.stem+'_files')
    if args.output.exists() or folder.exists():
        parser.error('Choose a new output path; prior study outcomes are preserved.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    try:
        source=args.input.read_bytes();inputs=json.loads(source)
        spec=dict(inputs['spec'])
        if args.step_seconds is not None:spec['solver_step_h']=args.step_seconds/3600
        result=rainfall_trial(folder,inputs['polygon_m'],args.columns,args.layers,spec=spec,
                              total_head_m=inputs.get('total_head_m'))
        paths=['hydrology/polygon_rainfall.py','hydrology/polygon_diagnostic.py',
               'hydrology/polygon_flux.py','validation/polygon_mesh.py','validation/polygon_rainfall.py',
               'hydrology/column.py','hydrology/rainfall.py','components/polygon_surface.json',
               'components/polygon_flux.json','components/reviewed_surface.json']
        result.update(state='completed',input_sha256=hashlib.sha256(source).hexdigest(),
                      binary_sha256=hashlib.sha256(BINARY.read_bytes()).hexdigest(),
                      source_sha256={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in paths},
                      build=json.loads((BINARY.parent/'build.json').read_text()))
    except Exception as error:
        args.output.write_text(json.dumps(dict(state='failed',passed=False,error=str(error)),indent=2)+'\n')
        raise
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    if not result['passed']:raise SystemExit('Polygon rainfall accounting check failed; evidence retained.')


if __name__=='__main__':main()
