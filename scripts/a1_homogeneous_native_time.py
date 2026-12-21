"""Bounded isolated-candidate native400/800 study, reusing qualified native200."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess

from hydrology.a1_nodal_registration import register
from hydrology.a1_shifted_controller import ShiftedResidual, ORIGIN, RELATIVE_STEP
from hydrology.column import ROOT
from scripts.a1_wet_history import assess
from scripts.a1_wet_grid_audit import audit as audit_grid
from scripts.a1_wet_time_reference import compare
from validation.reference_history import sha256, write_json

TOLERANCE = 1e-15
WALLS = {400: 540, 800: 900}


def verified_files(provenance):
    return {**provenance['profile_sha256'], **provenance['retained_sha256'],
            **provenance.get('object_sha256', {})}


def input_at_resolution(baseline, destination, duration, panels):
    """Prove that only paths, initial dt and execution allowance change."""
    original = (baseline / 'wet.ohq').read_text()
    text = original.replace(str(baseline), str(destination))
    overrides = {'initial_time_step': f'{duration / panels:.17g}',
                 'maximum_time_allowed': str(WALLS[panels])}
    prior = {}
    lines = []
    for line in text.splitlines():
        match = re.fullmatch(r'setvalue;object=system,quantity=(\w+),value=(.*)', line)
        if match and match[1] in overrides:
            key = match[1]
            if key in prior:
                raise ValueError('Duplicate baseline numerical setting.')
            prior[key] = match[2]
            line = f'setvalue;object=system,quantity={key},value={overrides[key]}'
        lines.append(line)
    if set(prior) != set(overrides):
        raise ValueError('Expected unique baseline settings are missing.')
    result = '\n'.join(lines) + '\n'
    back = result
    for key, value in prior.items():
        back = back.replace(f'quantity={key},value={overrides[key]}\n',
                            f'quantity={key},value={value}\n')
    if back.replace(str(destination), str(baseline)) != original:
        raise ValueError('Native refinement changed additional input bytes.')
    return result


def effective_settings(details, duration, panels):
    expected = {'water_nr_state_tolerance': TOLERANCE,
                'water_jacobian_relative_step': RELATIVE_STEP,
                'initial_time_step': duration / panels,
                'nr_tolerance': 1e-12, 'nr_block_tolerance': 1e-12}
    checks = {}
    for key, value in expected.items():
        match = re.search(r'^\s*' + key + r'\s*:\s*(\S+)', details, re.M)
        checks[key] = bool(match) and math.isclose(float(match[1]), value, rel_tol=1e-12)
    for key, value in {'water_jacobian_assembly': 'Full',
                       'update_jacobian_every_iteration': 'Yes'}.items():
        match = re.search(r'^\s*' + key + r'\s*:\s*(\S+)', details, re.M)
        checks[key] = bool(match) and match[1] == value
    return checks


def study(build, registration, baseline, references, output):
    build, registration, baseline, references, output = [Path(f).resolve() for f in
                                                        (build, registration, baseline, references, output)]
    bp = json.loads((baseline / 'provenance.json').read_text())
    rp = json.loads((references / 'provenance.json').read_text())
    bs = json.loads((baseline / 'summary.json').read_text())
    rs = json.loads((references / 'summary.json').read_text())
    source, binary = Path(bp['source']), Path(bp['binary'])
    if not (bs['controlled200_qualified'] and rs['precise_references_qualified']
            and rs['reference_pressure1mm_intergrid_qualified']
            and rs['retained_native55_vs_precise200']['passed']):
        raise ValueError('Qualified native200 and precise references are required.')
    if bp['numerical_water_state_tolerance'] != TOLERANCE or bp['verification_nr_upper'] != 100:
        raise ValueError('Expected homogeneous numerical baseline is missing.')
    profile = {**verified_files(bp), **verified_files(rp)}
    if any(sha256(f) != h for f, h in profile.items()):
        raise ValueError('Qualified baseline/reference profile or cache changed.')
    if subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip() != bp['source_head'] or subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip():
        raise ValueError('Expected clean isolated engine candidate required.')
    if any(sha256(source / f) != h for f, h in bp['tracked_source_sha256'].items()) or sha256(binary) != bp['binary_sha256'] or sha256(registration) != bp['registration_sha256'] or sha256(registration) != rp['registration_sha256']:
        raise ValueError('Candidate/binary/registration identity changed.')
    retained = {}
    for folder, names in ((baseline, ('summary.json', 'provenance.json', 'wet.ohq', 'wet_components.json', 'declared_initial.json', 'comparison_partial.json', 'raw_observations.txt', 'solution_details.txt')),
                          (references, ('summary.json', 'provenance.json', 'reference_200/history.json', 'reference_400/history.json', 'reference_800/history.json'))):
        retained.update({str(folder / name): sha256(folder / name) for name in names})
    profiles = {f: sha256(f) for f in set(profile) | {str(ROOT / 'scripts/a1_homogeneous_native_time.py')}}
    output.mkdir(exist_ok=False)
    with (output / 'make_check.log').open('w') as log:
        subprocess.run(['make', '-q'], cwd=build, stdout=log, stderr=subprocess.STDOUT, check=True)
    provenance = dict(source=str(source), source_head=bp['source_head'], binary=str(binary),
                      binary_sha256=bp['binary_sha256'], tracked_source_sha256=bp['tracked_source_sha256'],
                      object_sha256=bp['object_sha256'], profile_sha256=profiles, retained_sha256=retained,
                      registration_sha256=sha256(registration), numerical_water_state_tolerance=TOLERANCE,
                      verification_nr_upper=100, wall_seconds=WALLS, planned_native_runs=2,
                      reused_native_steps=200, new_reference_integrations=0)
    write_json(output / 'provenance.json', provenance)
    def unchanged():
        return (all(sha256(f) == h for f, h in {**profiles, **retained}.items())
                and all(sha256(source / f) == h for f, h in bp['tracked_source_sha256'].items())
                and sha256(binary) == bp['binary_sha256']
                and sha256(registration) == bp['registration_sha256'])
    case = json.loads(registration.read_text()); variant = case['variants']['full']
    nodal = register(case, 8, 4, 'full'); model = ShiftedResidual(nodal, variant)
    ref_histories = {n: json.loads((references / f'reference_{n}/history.json').read_text()) for n in (200, 400, 800)}
    duration = ref_histories[200][-1]['time_day']
    def history(folder):
        return [dict(time_day=r['time_day'], water_m3=r['native_water_m3'], pressure_m=r['native_pressure_m'])
                for r in json.loads((folder / 'comparison_partial.json').read_text())[1:]]
    groups = {200: history(baseline)}; records = []; current = 'prepare'; runs = 0
    try:
        for panels in (400, 800):
            current = str(panels); folder = output / f'native_{panels}'; folder.mkdir()
            (folder / 'wet.ohq').write_text(input_at_resolution(baseline, folder, duration, panels))
            for name in ('wet_components.json', 'declared_initial.json'):
                shutil.copy2(baseline / name, folder / name)
                if sha256(folder / name) != sha256(baseline / name):
                    raise ValueError('Physical components/initial state changed.')
            write_json(folder / 'physical_input_proof.json', dict(passed=True, baseline=str(baseline),
                       only_changes=['output/resource paths', 'initial_time_step=T/N', 'execution wall allowance'],
                       numerical_stopping_and_physical_tolerances_unchanged=True))
            if not unchanged():
                raise ValueError('Inputs changed before native execution.')
            runs += 1
            write_json(output / 'Run_state.json', dict(status='running', pid=os.getpid(), panels=panels,
                       native_runs_started=runs, max_process_seconds=WALLS[panels] + 5,
                       started_utc=datetime.now(timezone.utc).isoformat()))
            with (folder / 'native.log').open('w') as log:
                result = subprocess.run([str(binary), str(folder / 'wet.ohq'), '--resources', str(source / 'resources') + '/', '--quiet'],
                         cwd=folder, stdout=log, stderr=subprocess.STDOUT, timeout=WALLS[panels] + 5,
                         env={**os.environ, 'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1',
                              'OHQ_RAWOBS': str(folder / 'raw_observations.txt'),
                              'OHQ_NRLOG': '1', 'OHQ_NRVEC': '1', 'OHQ_ITERLOG': '1'})
            if result.returncode:
                raise ValueError('Native process failed; preserve diagnostics.')
            grid = audit_grid(folder, panels, folder / 'grid_review.json')
            if not grid['expected_uniform_grid_passed'] or not grid['solver_completed'] or grid['max_Newton_iterations'] > 100:
                raise ValueError('Native completion/uniform-grid/iteration gate failed.')
            review = assess(folder, nodal, variant, model, json.loads((folder / 'declared_initial.json').read_text()),
                            duration, ref_histories[panels], reaction_origin=ORIGIN,
                            relative_step=RELATIVE_STEP, steps=panels)
            settings = effective_settings((folder / 'solution_details.txt').read_text(), duration, panels)
            review['criteria']['effective_settings'] = all(settings.values())
            review['criteria']['inputs_unchanged'] = unchanged()
            review['passed'] = all(review['criteria'].values())
            record = dict(panels=panels, passed=review['passed'], history=review,
                          effective_settings=settings, grid_review=grid)
            write_json(folder / 'summary.json', record); records.append(record)
            write_json(output / 'partial.json', records)
            print(panels, record['passed'], flush=True)
            if not record['passed']:
                raise ValueError('Native matched-reference/physical/settings gate failed; stop before next grid.')
            groups[panels] = history(folder)
        coarse = compare(groups[200], groups[400], nodal['geometry'])
        fine = compare(groups[400], groups[800], nodal['geometry'])
        ratio = coarse['volumetric_water'] / fine['volumetric_water']
        ref_ratio = rs['temporal']['water_ratio']; relative_error = abs(ratio-ref_ratio)/ref_ratio
        temporal = dict(coarse_200_400=coarse, fine_400_800=fine, water_ratio=ratio,
                        reference_water_ratio=ref_ratio, water_ratio_relative_error=relative_error,
                        water_self_convergence_gate=ratio >= 1.6, reference_ratio_match=relative_error <= 1e-3,
                        head_ratio=coarse['head_m']/fine['head_m'], provisional_head_1mm_gate=fine['head_m'] <= 1e-3,
                        uniform_numerical_configuration=True,
                        scope='Homogeneous isolated-candidate intergrid differences; not a continuous-error bound or physical validation')
        passed = unchanged() and all(r['passed'] for r in records) and temporal['water_self_convergence_gate'] and temporal['reference_ratio_match']
        result = dict(passed=passed, records=records, temporal=temporal, native_runs=runs,
                      new_reference_integrations=0, reused_native_steps=200, inputs_unchanged=unchanged(),
                      homogeneous_native_refinement_qualified=passed,
                      native_pressure1mm_intergrid_qualified=passed and temporal['provisional_head_1mm_gate'],
                      full_temporal_convergence_qualified=False, physical_validation=False)
        write_json(output / 'summary.json', result)
        write_json(output / 'Run_state.json', dict(status='completed', passed=passed, native_runs=runs,
                   finished_utc=datetime.now(timezone.utc).isoformat()))
        if not passed:
            raise ValueError('Native temporal water/identity gate failed; no additional grid.')
        return result
    except Exception as error:
        write_json(output / 'failure.json', dict(passed=False, case=current, native_runs_started=runs,
                   error_type=type(error).__name__, error=str(error), completed_records=records))
        write_json(output / 'Run_state.json', dict(status='failed', case=current, native_runs_started=runs,
                   error=str(error), finished_utc=datetime.now(timezone.utc).isoformat()))
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'registration', 'baseline', 'references', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    result = study(args.build, args.registration, args.baseline, args.references, args.output)
    print('Homogeneous native refinement passed:', result['passed'])


if __name__ == '__main__':
    main()
