"""Replay saved homogeneous Bishop slices without replacing their weights or pressures."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from stability.bishop import Slice, factor_of_safety


def rows(archive, name):
    return list(csv.DictReader(io.StringIO(archive.read(name).decode('utf-8-sig'))))


def replay(archive_path, analysis, slip=1):
    if type(slip) is not int or slip < 1:
        raise ValueError('Slip ID must be a positive integer.')
    with ZipFile(archive_path) as archive:
        snapshots = [n for n in archive.namelist() if n.startswith(analysis+'/')
                     and n.count('/') == 1 and n.endswith('.xml')]
        if len(snapshots) != 1:
            raise ValueError('Expected exactly one saved analysis snapshot.')
        root = ET.fromstring(archive.read(snapshots[0]))
        definitions = [e for e in root.iter('Analysis') if e.findtext('Name') == analysis]
        if len(definitions) != 1 or definitions[0].findtext('Method') != 'Bishop':
            raise ValueError('Select a saved Simplified Bishop analysis.')
        definition = definitions[0]
        def unique(tag):
            values = {float(e.text) for e in root.iter(tag) if e.text}
            if len(values) != 1 or not all(math.isfinite(x) for x in values):
                raise ValueError('Replay requires homogeneous, unambiguous '+tag+'.')
            return values.pop()
        phi, phi_b = unique('PhiPrime'), unique('UnsatPhiB')
        times = [0.] + [float(e.get('ElapsedTime'))/3600 for e in
                       definition.findall('TimeIncrements/TimeSteps/TimeStep')
                       if e.get('Save', '').lower() == 'true']
        if any(not math.isfinite(t) or t < 0 for t in times) or any(b <= a for a,b in zip(times,times[1:])):
            raise ValueError('Invalid saved times in the analysis snapshot.')
        members = sorted(n for n in archive.namelist() if n.startswith(analysis+'/')
                         and n.endswith('/slip_surface.csv'))
        expected = [f'{analysis}/{i:03d}/slip_surface.csv' for i in range(len(times))]
        if members != expected:
            raise ValueError('Saved state folders do not match snapshot times.')
        history = []
        for time, member in zip(times, members):
            surfaces = [r for r in rows(archive,member) if int(r['SlipNum']) == slip]
            if len(surfaces) != 1:
                raise ValueError('Requested slip missing or duplicated.')
            saved = float(surfaces[0]['SlipFOS'])
            if not math.isfinite(saved) or saved <= 0 or saved == 999:
                raise ValueError('Nonconverged/invalid saved FS; do not replay error sentinels as results.')
            data = rows(archive, member.rsplit('/',1)[0]+f'/column_{slip}.csv')
            if not data or [int(r['ColumnNum']) for r in data] != list(range(1,len(data)+1)):
                raise ValueError('Missing, duplicated or unordered slices.')
            parts = []
            for r in data:
                # This replay supports static vertical loading only.
                for key in ('SeismicForceX','SeismicForceY','SurchargeForceX','SurchargeForceY',
                            'PointForceX','PointForceY','ReinforcementForceX','ReinforcementForceY',
                            'ReinforcementShearForceX','ReinforcementShearForceY','AirPressure'):
                    if not math.isfinite(float(r[key])) or abs(float(r[key])) > 1e-10:
                        raise ValueError('Unsupported external loading or nonzero pore-air pressure.')
                part = Slice(float(r['ColumnWidth']),float(r['ColumnWeight']),-float(r['BotAlphaX']),
                             float(r['CohesiveStrength']),math.radians(phi),
                             float(r['PoreWaterPressure']),math.radians(phi_b))
                suction = max(0.,-part.pressure_kpa)*math.tan(part.suction_friction_rad)
                if abs(suction-float(r['SuctionStrength'])) > 1e-6:
                    raise ValueError('Saved suction strength differs from constant phi-b law.')
                parts.append(part)
            value = factor_of_safety(parts)
            resisting = math.fsum(float(r['ResistingMomentX']) for r in data)
            activating = math.fsum(float(r['ActivatingMomentX']) for r in data)
            if not math.isfinite(resisting) or not math.isfinite(activating) or activating <= 0:
                raise ValueError('Invalid native moment ledger.')
            ledger = resisting/activating
            if abs(ledger/saved-1) > .001:
                raise ValueError('Native slice moment ledger disagrees with saved FS.')
            history.append({'time_h':time,'slices':len(parts),'saved_fs':saved,'replayed_fs':value,
                            'difference':value-saved,'relative_difference_percent':100*(value/saved-1),
                            'native_moment_ratio':ledger,'total_weight_kn_per_m':math.fsum(p.weight_kn_m for p in parts)})
    if not history:
        raise ValueError('No saved states.')
    delta = [r['difference'] for r in history]
    return {'state':'completed','analysis':analysis,'slip_id':slip,'snapshot':snapshots[0],
            'ignored_load_roundoff_absolute_tolerance':1e-10,
            'field_validated':False,'scope':'Same-input static homogeneous Bishop implementation replay; no hydrologic validation or remeshing.',
            'friction_deg':phi,'suction_friction_deg':phi_b,'history':history,
            'maximum_absolute_fs_difference':max(map(abs,delta)),
            'rmse_fs':math.sqrt(math.fsum(x*x for x in delta)/len(delta)),
            'maximum_absolute_relative_difference_percent':max(abs(r['relative_difference_percent']) for r in history),
            'archive_sha256':hashlib.sha256(Path(archive_path).read_bytes()).hexdigest(),
            'source_sha256':{str(p.relative_to(Path(__file__).resolve().parents[1])):hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in (Path(__file__),Path(__file__).resolve().parents[1]/'stability/bishop.py')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--analysis',required=True)
    parser.add_argument('--slip',type=int,default=1)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if args.output.resolve() == args.archive.resolve():
        parser.error('Output must differ from the source archive.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text('{"state":"running","field_validated":false}\n')
    try:
        result = replay(args.archive,args.analysis,args.slip)
    except (ValueError,KeyError,OSError,ET.ParseError) as error:
        args.output.write_text(json.dumps({'state':'failed','message':str(error),'field_validated':False},indent=2)+'\n')
        parser.exit(1,str(error)+'\n')
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print('Saved '+str(args.output))


if __name__ == '__main__':
    main()
