"""Immutable NR-attempt/accepted-cadence attribution; never integrates a model."""
import argparse
import json
from pathlib import Path
import re

from hydrology.a1_nodal_registration import register
from hydrology.column import parse_raw
from validation.reference_history import sha256, write_json


def fields(line):
    return dict(re.findall(r'(\w+)=([^ ]+)', line))


def audit(registration, native_dir, reference_history, output):
    registration, native_dir, reference_history, output = [Path(f).resolve() for f in
                                                          (registration, native_dir, reference_history, output)]
    names = ['native.log', 'raw_observations.txt', 'solution_details.txt', 'wet.ohq', 'wet_components.json', 'declared_initial.json']
    missing = [name for name in names if not (native_dir / name).exists()]
    if any(name != 'raw_observations.txt' for name in missing):
        raise ValueError('Required trace/input evidence is missing.')
    retained = {str(native_dir / name): sha256(native_dir / name) for name in names if name not in missing}
    retained.update({str(f): sha256(f) for f in (registration, reference_history)})
    reference = json.loads(reference_history.read_text())
    duration = reference[-1]['time_day']; nominal = duration / len(reference)
    attempts, accepted = [], []
    current = None
    for line in (native_dir / 'native.log').read_text().splitlines():
        if line.startswith('NRVEC '):
            row = fields(line)
            if row['it'] == '1':
                current = dict(index=len(attempts) + 1, start_day=float(row['t']),
                               dt_day=float(row['dt']), accepted=False, iterations=0,
                               max_abs_physical_residual_m3_day=0.)
                attempts.append(current)
            if current is None:
                raise ValueError('NR vector appears before an attempt starts.')
            current['last_vector'] = row
            current['iterations'] = max(current['iterations'], int(row['it']))
            current['max_abs_physical_residual_m3_day'] = max(current['max_abs_physical_residual_m3_day'], abs(float(row['F'])) * 1e-4)
        elif line.startswith('NRLOG '):
            if current is None:
                raise ValueError('NR log appears before an attempt starts.')
            current['last_NRLOG'] = fields(line)
        elif line.startswith('ITERLOG '):
            row = fields(line)
            if current is None or current['accepted']:
                raise ValueError('Accepted step has no unique last Newton attempt.')
            current['accepted'] = True
            accepted.append(dict(index=len(accepted) + 1, end_day=float(row['t']),
                                 dt_day=float(row['dt']), attempt=current['index'],
                                 trace=row, uniform=abs(float(row['dt']) - nominal) <= 1e-12))
    raw = parse_raw(native_dir / 'raw_observations.txt') if not missing else None
    times = [t / 24 for t, _ in raw['water_0']] if raw is not None else None
    if raw is not None:
        if len(times) != len(accepted) + 1:
            raise ValueError('Raw/accepted-trace counts differ; preserve artifacts without attribution.')
        if any(abs(times[i+1]-r['end_day']) > 1e-12 or abs(times[i+1]-times[i]-r['dt_day']) > 1e-12 for i, r in enumerate(accepted)):
            raise ValueError('Raw/accepted-trace timestamps differ.')
    if any(abs(a['start_day'] + a['dt_day'] - accepted_step['end_day']) > 1e-12 for accepted_step in accepted for a in [attempts[accepted_step['attempt']-1]]):
        raise ValueError('Newton attempt/accepted trace times differ.')
    first = next((r for r in accepted if not r['uniform']), None)
    prefix = len(accepted) if first is None else first['index'] - 1
    case = json.loads(registration.read_text()); nodal = register(case, 8, 4, 'full')
    cap_nodes = list(map(int, nodal['pressure_caps']))
    errors = dict(volumetric_water=0., raw_head_m=0., reaction_m3_day=0.) if raw is not None else None
    for j in range(1, prefix + 1) if raw is not None else ():
        if j > len(reference) or abs(times[j]-reference[j-1]['time_day']) > 1e-12:
            raise ValueError('Declared uniform prefix is not aligned to reference.')
        for i, volume in enumerate(nodal['geometry']['lumped_volume_m3']):
            errors['volumetric_water'] = max(errors['volumetric_water'], abs(raw[f'water_{i}'][j][1]-reference[j-1]['water_m3'][i])/volume)
            errors['raw_head_m'] = max(errors['raw_head_m'], abs(raw[f'pressure_{i}'][j][1]-reference[j-1]['pressure_m'][i]))
        for i in cap_nodes:
            errors['reaction_m3_day'] = max(errors['reaction_m3_day'], abs(raw[f'reaction_{i}'][j][1]-reference[j-1]['reaction_m3_day'][i]))
    unaccepted = [a for a in attempts if not a['accepted']]
    failed = [a for a in unaccepted if a['index'] < len(attempts)]
    unresolved = attempts[-1] if attempts and not attempts[-1]['accepted'] else None
    prior_failures = [] if first is None else [a for a in failed if a['index'] < first['attempt']]
    unchanged = all(sha256(f) == h for f, h in retained.items())
    result = dict(diagnostic_complete=unchanged, native_accuracy_qualified=False,
                  expected_steps=len(reference), accepted_steps=len(accepted),
                  final_time_day=times[-1] if times is not None else accepted[-1]['end_day'], target_end_day=duration,
                  final_time_source='raw observations' if times is not None else 'rounded accepted ITERLOG only',
                  completed_target=abs((times[-1] if times is not None else accepted[-1]['end_day'])-duration) <= 1e-12,
                  missing_files=missing, raw_timestamp_reconciliation=True if raw is not None else None,
                  attempts=len(attempts), failed_attempts=len(failed),
                  unaccepted_attempts=len(unaccepted), interrupted_or_unresolved_attempt=unresolved,
                  first_failed_attempt=failed[0] if failed else None,
                  first_nonuniform_accepted_step=first,
                  failed_attempts_before_first_nonuniform=prior_failures,
                  last_attempt=attempts[-1] if attempts else None,
                  uniform_prefix_steps=prefix, uniform_prefix_errors=errors,
                  native_runs=0, new_reference_integrations=0,
                  retained_sha256=retained, auditor_sha256=sha256(Path(__file__)),
                  scope='Saved Newton/cadence evidence; raw/prefix accuracy checked only when present. Missing outputs are not reconstructed. No FD-conditioning or nonlinear-causality proof')
    output.mkdir(exist_ok=False)
    write_json(output / 'summary.json', result)
    write_json(output / 'attempts.json', attempts)
    write_json(output / 'accepted_steps.json', accepted)
    if not unchanged:
        raise ValueError('Retained evidence changed during read-only audit.')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('registration', 'native-dir', 'reference-history', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.registration, args.native_dir, args.reference_history, args.output)
    print(json.dumps({k: v for k, v in result.items() if k not in ('retained_sha256',)}, indent=2))


if __name__ == '__main__':
    main()
