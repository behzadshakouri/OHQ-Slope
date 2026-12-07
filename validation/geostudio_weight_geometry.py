"""Decompose weight and discretization changes on a prescribed Bishop circle."""
import argparse
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

from hydrology.native_grid import sample_at_probe
from stability.bishop import Slice, factor_of_safety
from stability.section import circular_slices
from validation.geostudio_bishop_replay import replay, rows
from validation.geostudio_pressure_field import SavedPressureField


def polygon_area(row):
    width=float(row['ColumnWidth'])
    area=width*(float(row['YBackTopLeft'])+float(row['YBackTopRight'])-
                float(row['YBackBotLeft'])-float(row['YBackBotRight']))/2
    if not math.isfinite(area) or area<=0:
        raise ValueError('Invalid native slice polygon area.')
    return area


def decompose(archive_path,native_path,geometry_path,analysis,slip=1):
    baseline=replay(archive_path,analysis,slip)
    native=json.loads(Path(native_path).read_text());geometry=json.loads(Path(geometry_path).read_text())
    if native.get('state')!='completed' or native.get('balance_and_ledger_passed') is not True:
        raise ValueError('Use a completed native pressure field with passed balance/ledgers.')
    gamma=geometry['unit_weight_kn_m3']
    if not math.isfinite(gamma) or gamma<=0:raise ValueError('Invalid unit weight.')
    phi,phi_b=map(math.radians,(baseline['friction_deg'],baseline['suction_friction_deg']))
    alternative,alt_points=circular_slices([tuple(v) for v in geometry['ground']],geometry['entry_x_m'],geometry['exit_x_m'],
        geometry['sagitta_m'],geometry['slices'],gamma,geometry['cohesion_kpa'],phi,phi_b)
    history=[]
    with ZipFile(archive_path) as archive:
        field=SavedPressureField(archive,end_h=baseline['history'][-1]['time_h'])
        for i,state in enumerate(baseline['history']):
            time=state['time_h'];data=rows(archive,f'{analysis}/{i:03d}/column_{slip}.csv')
            original=[Slice(float(r['ColumnWidth']),float(r['ColumnWeight']),-float(r['BotAlphaX']),
                      float(r['CohesiveStrength']),phi,float(r['PoreWaterPressure']),phi_b) for r in data]
            if any(abs(p.cohesion_kpa-geometry['cohesion_kpa'])>1e-10 for p in original):
                raise ValueError('Keep effective cohesion unchanged across geometry controls.')
            areas=[polygon_area(r) for r in data]
            fixed=[replace(p,weight_kn_m=gamma*a) for p,a in zip(original,areas,strict=True)]
            points=[(float(r['X']),float(r['Y'])) for r in data]
            def at(series,key):
                matches=[r for r in series if abs(r['time_h']-time)<=1e-9]
                if len(matches)!=1:raise ValueError('Saved times must match without temporal resampling.')
                return matches[0][key]
            def pressure(points,source):
                if source=='parent':return [at(field.pressure_history(x,y),'pressure_kpa') for x,y in points]
                return [9.807*at(sample_at_probe(native['native'],x,y,include_boundary_cells=True),'pressure_head_m') for x,y in points]
            record={'time_h':time,'native_weight_kn_per_m':sum(p.weight_kn_m for p in original),
                    'native_polygon_area_m2':sum(areas),'fixed_weight_native_geometry_kn_per_m':sum(p.weight_kn_m for p in fixed),
                    'fixed_weight_independent_geometry_kn_per_m':sum(p.weight_kn_m for p in alternative),'sources':{}}
            for source in ('parent','ohq'):
                native_u=pressure(points,source);alt_u=pressure(alt_points,source)
                def calc(parts,u):return factor_of_safety([replace(p,pressure_kpa=v) for p,v in zip(parts,u,strict=True)])
                a,b,c=calc(original,native_u),calc(fixed,native_u),calc(alternative,alt_u)
                record['sources'][source]={'native_geometry_actual_weight_fs':a,'native_geometry_fixed_weight_fs':b,
                    'independent_geometry_fixed_weight_fs':c,'weight_effect':b-a,'discretization_effect':c-b,
                    'total_effect':c-a}
            history.append(record)
    return {'state':'completed','field_validated':False,'scope':'Ordered deterministic weight then discretization decomposition, conditional on each pressure field; not a native GeoStudio rerun.',
            'geometry_specification':geometry,'baseline':baseline,'history':history,
            'interpretation':'Discretization effect includes slice partitions, planar vs circular base representation, angles, area integration and pressure resampling at changed locations. Effects are path-dependent, not independent global attributions.',
            'input_sha256':{str(Path(p).resolve()):hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (archive_path,native_path,geometry_path)},
            'source_sha256':{name:hashlib.sha256((Path(__file__).resolve().parents[1]/name).read_bytes()).hexdigest() for name in
                ('validation/geostudio_weight_geometry.py','validation/geostudio_bishop_replay.py','validation/geostudio_pressure_field.py','stability/bishop.py','stability/section.py','hydrology/native_grid.py')}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path);parser.add_argument('native',type=Path);parser.add_argument('geometry',type=Path)
    parser.add_argument('--analysis',required=True);parser.add_argument('--slip',type=int,default=1);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.resolve() in [p.resolve() for p in (args.archive,args.native,args.geometry)]:parser.error('Output must differ from inputs.')
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text('{"state":"running"}\n')
    try:result=decompose(args.archive,args.native,args.geometry,args.analysis,args.slip)
    except (ValueError,OSError,KeyError,TypeError) as error:
        args.output.write_text(json.dumps({'state':'failed','message':str(error),'field_validated':False},indent=2)+'\n');parser.exit(1,str(error)+'\n')
    args.output.write_text(json.dumps(result,indent=2)+'\n');print('Saved '+str(args.output))


if __name__=='__main__':main()
