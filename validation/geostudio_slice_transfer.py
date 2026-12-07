"""Change pressure source on validated native Bishop slices, preserving other inputs."""
import argparse
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

from hydrology.native_grid import sample_at_probe
from stability.bishop import Slice, factor_of_safety
from validation.geostudio_bishop_replay import replay, rows
from validation.geostudio_pressure_field import SavedPressureField


def transfer(archive_path, run_paths, analysis, slip=1, water_unit_weight=9.807):
    if not math.isfinite(water_unit_weight) or water_unit_weight <= 0:
        raise ValueError('Use positive finite water unit weight.')
    baseline = replay(archive_path,analysis,slip)
    times = [r['time_h'] for r in baseline['history']]
    runs = []
    if not run_paths:
        raise ValueError('Provide at least one completed native run.')
    for path in run_paths:
        result = json.loads(Path(path).read_text())
        if result.get('state') != 'completed' or result.get('balance_and_ledger_passed') is not True:
            raise ValueError('Native comparison input must be completed with passed balance and ledgers.')
        runs.append((Path(path),result['native']))
    history = []; pressure_rows = []
    phi, phi_b = math.radians(baseline['friction_deg']), math.radians(baseline['suction_friction_deg'])
    with ZipFile(archive_path) as archive:
        field = SavedPressureField(archive,end_h=times[-1])
        for i,time in enumerate(times):
            data = rows(archive,f'{analysis}/{i:03d}/column_{slip}.csv')
            parts = [Slice(float(r['ColumnWidth']),float(r['ColumnWeight']),-float(r['BotAlphaX']),
                           float(r['CohesiveStrength']),phi,float(r['PoreWaterPressure']),phi_b) for r in data]
            points = [(float(r['X']),float(r['Y'])) for r in data]
            def at_time(series, field_name):
                matched = [r for r in series if abs(r['time_h']-time) <= 1e-9]
                if len(matched) != 1:
                    raise ValueError('Require matching saved times; no implicit temporal resampling.')
                return matched[0][field_name]
            sources = {'parent_mesh': [at_time(field.pressure_history(x,y),'pressure_kpa') for x,y in points]}
            for path,run in runs:
                key = str(path.resolve())
                if key in sources:
                    raise ValueError('Duplicate native run path.')
                sources[key] = [water_unit_weight*at_time(sample_at_probe(run,x,y,include_boundary_cells=True),
                                                          'pressure_head_m') for x,y in points]
            entry = {'time_h':time,'saved_geostudio_fs':baseline['history'][i]['saved_fs'],
                     'native_slice_replay_fs':baseline['history'][i]['replayed_fs'],'sources':{}}
            for name,pressures in sources.items():
                value = factor_of_safety([replace(part,pressure_kpa=u) for part,u in zip(parts,pressures,strict=True)])
                errors = [u-part.pressure_kpa for part,u in zip(parts,pressures,strict=True)]
                entry['sources'][name] = {'fs':value,'fs_minus_native_slice_replay':value-entry['native_slice_replay_fs'],
                    'pressure_rmse_kpa':math.sqrt(math.fsum(e*e for e in errors)/len(errors)),
                    'pressure_max_absolute_difference_kpa':max(map(abs,errors))}
                for j,(point,part,u) in enumerate(zip(points,parts,pressures,strict=True),1):
                    pressure_rows.append({'time_h':time,'slice':j,'x_m':point[0],'base_y_m':point[1],
                                          'source':name,'native_pressure_kpa':part.pressure_kpa,'replacement_pressure_kpa':u})
            history.append(entry)
    return {'state':'completed','field_validated':False,'scope':'Pressure-source control on native GeoStudio slice geometry and time-varying weights; no new flow solve.',
            'water_unit_weight_kn_m3':water_unit_weight,'baseline':baseline,'history':history,'slice_pressures':pressure_rows,
            'spatial_mapping':'Archived linear triangle/bilinear quadrilateral; native OHQ cell-centre interpolation with constant half-cell boundary extension. Outside-domain points rejected.',
            'input_sha256':{str(Path(p).resolve()):hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in [archive_path,*run_paths]},
            'source_sha256':{n:hashlib.sha256((Path(__file__).resolve().parents[1]/n).read_bytes()).hexdigest() for n in
                ['validation/geostudio_slice_transfer.py','validation/geostudio_bishop_replay.py','validation/geostudio_pressure_field.py','hydrology/native_grid.py','stability/bishop.py']}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path);parser.add_argument('native',type=Path,nargs='+')
    parser.add_argument('--analysis',required=True);parser.add_argument('--slip',type=int,default=1)
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if args.output.resolve() in [p.resolve() for p in [args.archive,*args.native]]:
        parser.error('Output must differ from inputs.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text('{"state":"running","field_validated":false}\n')
    try:
        result=transfer(args.archive,args.native,args.analysis,args.slip)
    except (ValueError,KeyError,OSError) as error:
        args.output.write_text(json.dumps({'state':'failed','message':str(error),'field_validated':False},indent=2)+'\n')
        parser.exit(1,str(error)+'\n')
    args.output.write_text(json.dumps(result,indent=2)+'\n');print('Saved '+str(args.output))


if __name__=='__main__':main()
