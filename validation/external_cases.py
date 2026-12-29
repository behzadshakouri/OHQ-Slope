"""External reference backends: inventory, A1 replay and GeoStudio export intake.

Run with python -m validation.external_cases --help. Supplied scripts/data remain
outside git. Only run-a1 executes external code, using an explicit source path.
"""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from validation.reference_history import (SCHEMA, compare, compare_runs, error_metrics,
    row, sha256, write_history, read_history, write_json)

ROOT = Path(__file__).resolve().parents[1]
A1_CASE = 'xu2022_a1_rainfall'
GS_CASE = 'geostudio_run01_125x65'
A1_INPUTS = ('richards2d.py', 'params_A1.json', 'Fig15_A1_experimental.csv',
             'Fig8_A1_P2.csv', 'Fig8_A1_P3.csv', 'Fig8_A1_P4.csv', 'Fig8_A1_P5.csv')
ROLES = {
    'richards2d.py': 'wrap: external A1 numerical reference; native replacement needs equation parity',
    'run_A1.py': 'replace: OHQ-Slope CLI numerical wrapper',
    'validate.py': 'adapt: normalized histories/scoring; preserve original diagnostic semantics',
    'common.py': 'replace: strict registered time-grid loader',
    'calibrate_A1.py': 'partial: decode/boundary-penalty/pressure-objective adapter built '
        '(validation/a1_calibration_objective.py) against archived histories; its CMA-ES '
        'optimizer, *.pkl checkpoint state and any new forward solve remain future work',
    'make_report.py': 'retain externally: paper report generation',
    'rep_lib.py': 'retain externally: paper report helper',
    'cal12.py': 'blocked wrapper: missing core solver modules and reference inputs',
    'cal12b.py': 'defer: earlier pressure calibration sweep',
    'cal12c.py': 'defer: earlier pressure calibration sweep',
    'calfs.py': 'defer: coupled pressure/FS calibration; missing Bishop/reference inputs',
    'calfs2.py': 'defer: coupled pressure/FS calibration; distinguish earlier best files',
    'calfs3.py': 'defer: coupled pressure/FS calibration; distinguish trial sets',
    'calfs4.py': 'defer: final pressure/FS sweep; preserve selected configuration',
    'lattice.py': 'retain externally: mesh construction; missing helper modules',
    'twozone.py': 'retain externally: mesh construction; missing helper modules',
    'figs12.py': 'replace later: plots consume normalized histories',
    'fscurves.py': 'replace later: plots consume normalized histories',
    'report12.py': 'retain externally: earlier calibration report',
    'reportfs.py': 'retain externally: earlier calibration report',
    'reportfs2.py': 'retain externally: earlier calibration report',
    'reportfinal.py': 'adapt later: final trial selection; paper output remains external',
}


def source_hashes(source):
    return {str(p.relative_to(source)): sha256(p) for p in sorted(source.rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}


def inventory(source):
    source = Path(source).resolve()
    if not source.is_dir():
        raise ValueError('Source must be an extracted package directory.')
    scripts = [dict(path=str(p.relative_to(source)), sha256=sha256(p),
                    role=ROLES.get(p.name, 'unclassified: manual review required'))
               for p in sorted(source.rglob('*.py')) if '__pycache__' not in p.parts]
    if not scripts:
        raise ValueError('No supplied Python scripts found.')
    return dict(source=str(source), scripts=scripts,
                all_classified=all(not s['role'].startswith('unclassified') for s in scripts),
                scope='Static read only; no supplied script executed')


def geostudio_readiness(source):
    source = Path(source).resolve()
    result = inventory(source)
    core = ('gs_mesh', 'gsm', 'richards_general', 'bishop')
    result['missing_core_modules'] = [m for m in core
        if not (source/(m+'.py')).is_file() and not (source/m/'__init__.py').is_file()]
    paths = sorted({s for p in source.rglob('*.py')
                    for s in re.findall(r'''["'](/home/claude/[^"'\n]+)["']''', p.read_text())})
    result.update(backend='external_geostudio_fem', absolute_author_paths=paths,
                  required_before_execution=[
                      'Portable core modules and Python/package versions',
                      'Complete initial/material/time-boundary functions and toe-edge construction',
                      'Canonical source-project identity and reference pressure/slip-circle/FS inputs',
                      'Selected final THS=1 / KS=1.3 / MW=0.001 pressure and FS histories'],
                  final_solver_replay_ready=False,
                  readiness_reason='Static presence checks cannot establish a complete runnable solver; full replay is not enabled.',
                  native_ohq_validation=False)
    return result


def new_output(output, source=None):
    output = Path(output).resolve()
    if source is not None and (output == source or source in output.parents or output in source.parents):
        raise ValueError('Output and source trees must be disjoint.')
    output.mkdir(parents=True, exist_ok=False)
    return output


def run_a1(source, output, python=sys.executable, timeout=300, fine=False):
    source = Path(source).resolve()
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('Timeout must be positive and finite.')
    for name in A1_INPUTS:
        if not (source/name).is_file():
            raise ValueError(f'Missing A1 input: {name}')
    before = source_hashes(source)
    output = new_output(output, source)
    manifest = dict(schema=SCHEMA, case_id=A1_CASE, backend='external_a1_fem', state='running',
                    source=str(source), source_sha256=before, native_ohq=False,
                    source_code='External supplied solver; not redistributed/relicensed by OHQ-Slope',
                    wrapper_sha256={str(p.relative_to(ROOT)):sha256(p) for p in
                        (Path(__file__), ROOT/'validation/a1_reference_worker.py', ROOT/'validation/reference_history.py')})
    write_json(output/'manifest.json', manifest)
    started = time.monotonic()
    try:
        work = output/'source_snapshot'
        work.mkdir()
        for name in A1_INPUTS:
            shutil.copy2(source/name, work/name)
        command = [str(python), '-m', 'validation.a1_reference_worker',
                   '--work', str(work), '--output', str(output)]
        if fine:
            command.append('--fine')
        env = dict(os.environ, PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1',
                   OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
        # No author HOME/cwd/sys.path changes, report scripts, pip installs or shell execution.
        with (output/'worker.log').open('w') as log:
            completed = subprocess.run(command, cwd=ROOT, env=env, stdout=log,
                                       stderr=subprocess.STDOUT, timeout=timeout, check=False)
        manifest['command'] = command
        if completed.returncode:
            raise RuntimeError(f'A1 worker exited {completed.returncode}; see {output/"worker.log"}.')
        rows = read_history(output/'history.csv')
        summary = {name: compare(rows, rows, model, 'observations', **window)
                   for name, model, window in [('fit', 'full', {}), ('calibration', 'split', {'through_h':20}),
                                               ('temporal_holdout', 'split', {'after_h':20})]}
        if fine:
            summary['fine_minus_coarse'] = compare(rows, rows, 'fine', 'full')
        summary['interpretation'] = 'Calibration and same-event holdout; not independent predictive validation.'
        write_json(output/'scores.json', summary)
        manifest.update(state='completed', history_sha256=sha256(output/'history.csv'),
                        runtime=json.loads((output/'worker_result.json').read_text())['runtime'])
    except Exception as error:
        manifest.update(state='failed', error=f'{type(error).__name__}: {error}')
        raise
    finally:
        manifest['elapsed_seconds'] = time.monotonic()-started
        manifest['source_unchanged'] = before == source_hashes(source)
        if not manifest['source_unchanged']:
            manifest.update(state='failed', error='External source changed during execution.')
        write_json(output/'manifest.json', manifest)
    if manifest['state'] != 'completed':
        raise RuntimeError(manifest['error'])
    return manifest


def import_a1_shipped(source, output):
    source = Path(source).resolve()
    pressure = source/'reference_results/pressure_timeseries.csv'
    fs = source/'reference_results/fs_timeseries.csv'
    rows = []
    with pressure.open(newline='') as stream:
        for r in csv.DictReader(stream):
            for sensor in ('P2','P3','P4','P5'):
                for variant, suffix in [('observations','measured_kPa'), ('full','model_fit_0_26h_kPa'),
                                        ('split','model_cal_0_20h_kPa')]:
                    rows.append(row(float(r['time_h']), 'pore_pressure', sensor, variant, r[sensor+'_'+suffix]))
    with fs.open(newline='') as stream:
        records = list(csv.DictReader(stream))
    # Author column labels are checked explicitly; never infer a measured FS quantity.
    for r in records:
        for variant, column in [('observations','FS_paper_experimental'),('full','FS_model_fit_0_26h'),('split','FS_model_cal_0_20h')]:
            rows.append(row(float(r['time_h']), 'factor_of_safety', 'slope', variant, r[column]))
    return save_import(source, output, A1_CASE, 'external_a1_shipped', rows, [pressure,fs],
                       {'reference_fs':'Calculated paper FS target, not direct measured FS'})


def save_import(source, output, case_id, backend, rows, inputs, extra):
    # Validate before reserving the output directory.
    from validation.reference_history import validate
    validate(rows)
    output = new_output(output, source)
    write_history(output/'history.csv', rows)
    manifest = dict(schema=SCHEMA, case_id=case_id, backend=backend, state='completed',
                    native_ohq=False, source=str(source),
                    source_sha256={str(p.relative_to(source)):sha256(p) for p in inputs},
                    history_sha256=sha256(output/'history.csv'), **extra)
    write_json(output/'manifest.json', manifest)
    return manifest


def import_geostudio(source, output):
    source = Path(source).resolve()
    csv_path = source/'pressure_12points_solver_vs_geostudio.csv'
    best_path = source/'cal12_best.json'
    with csv_path.open(newline='') as stream:
        records = list(csv.DictReader(stream))
    if len(records) != 217 or [float(r['time_h']) for r in records] != list(range(217)):
        raise ValueError('Expected registered GeoStudio hourly 0–216 h pressure grid.')
    rows, point_rmse, errors = [], [], []
    for i in range(1,13):
        local = []
        for r in records:
            for variant, prefix in [('code_export','code_'),('geostudio','gs_')]:
                rows.append(row(float(r['time_h']), 'pore_pressure', f'P{i}', variant, r[prefix+f'P{i}']))
            if float(r['time_h']) > 0:
                local.append(float(r[f'code_P{i}'])-float(r[f'gs_P{i}']))
        point_rmse.append(error_metrics(local)['rmse'])
        errors.extend(local)
    best = json.loads(best_path.read_text())['best']
    if len(best['rmse_pt']) != 12 or max(abs(a-b) for a,b in zip(point_rmse,best['rmse_pt'])) > 1e-5:
        raise ValueError('Pressure CSV does not match cal12_best scores; do not infer its calibration identity.')
    return save_import(source, output, GS_CASE, 'external_geostudio_pressure_export', rows,
                       [csv_path,best_path], dict(
                           matched_earlier_configuration={k:best[k] for k in ('THS','KS','MW')},
                           identity_evidence='Per-point t>0 pressure RMSE matches cal12_best within 1e-5 kPa; not a final-run export',
                           pressure_metrics_excluding_initial=error_metrics(errors),
                           selected_final_run=False, full_solver_replayed=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('inventory','geostudio-readiness','run-a1','import-a1-shipped','import-geostudio'):
        p = sub.add_parser(action)
        p.add_argument('--source', type=Path, required=True)
        p.add_argument('--output', type=Path, required=True)
        if action == 'run-a1':
            p.add_argument('--python', default=sys.executable)
            p.add_argument('--timeout', type=float, default=300)
            p.add_argument('--fine', action='store_true')
    p = sub.add_parser('compare')
    p.add_argument('--left', type=Path, required=True)
    p.add_argument('--right', type=Path, required=True)
    p.add_argument('--left-variant', required=True)
    p.add_argument('--right-variant', required=True)
    p.add_argument('--after-h', type=float)
    p.add_argument('--through-h', type=float)
    p.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action in ('inventory','geostudio-readiness','compare'):
            if args.output.exists():
                raise ValueError('Choose a new output path; prior results are preserved.')
            if args.action == 'compare':
                result = compare_runs(args.left,args.right,args.left_variant,args.right_variant,
                                      after_h=args.after_h,through_h=args.through_h)
            else:
                result = (inventory if args.action == 'inventory' else geostudio_readiness)(args.source)
                resolved = args.output.resolve()
                if args.source.resolve() in resolved.parents:
                    raise ValueError('Write inventory/readiness outputs outside supplied sources.')
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, result)
        elif args.action == 'run-a1':
            result = run_a1(args.source, args.output, args.python, args.timeout, args.fine)
        else:
            result = (import_a1_shipped if args.action == 'import-a1-shipped' else import_geostudio)(args.source,args.output)
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.TimeoutExpired) as error:
        parser.exit(1, f'{type(error).__name__}: {error}\n')
    print(json.dumps(dict(action=args.action, output=str(args.output),
                          state=result.get('state','reported')), indent=2))


if __name__ == '__main__':
    main()
