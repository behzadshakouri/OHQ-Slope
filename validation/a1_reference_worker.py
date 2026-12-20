"""Subprocess worker for an explicitly supplied external A1 solver snapshot.

No NumPy/SciPy dependency is imported by OHQ-Slope's normal application path.
This worker runs numerical solves only; it never imports author report/calibration scripts.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import platform

from validation.reference_history import row, write_history, write_json


def run(work, output, fine=False):
    import numpy as np
    import scipy
    spec = importlib.util.spec_from_file_location('external_a1_richards', work/'richards2d.py')
    solver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(solver)
    parameters = json.loads((work/'params_A1.json').read_text())
    times = np.arange(105, dtype=float)/4
    measured = {}
    for sensor in ('P2', 'P3', 'P4', 'P5'):
        values = np.loadtxt(work/f'Fig8_A1_{sensor}.csv', delimiter=',', skiprows=1)
        if values.shape != (105, 2) or not np.array_equal(values[:, 0], times) or not np.isfinite(values).all():
            raise ValueError(f'{sensor}: expected finite values on exact 0:0.25:26 h grid.')
        measured[sensor] = values[:, 1]
    paper = np.loadtxt(work/'Fig15_A1_experimental.csv', delimiter=',', skiprows=1)
    if paper.shape != (105, 2) or not np.array_equal(paper[:, 0], times) or not np.isfinite(paper).all():
        raise ValueError('FS reference must use exact finite 0:0.25:26 h grid.')
    fs0 = float(paper[times < 8, 1].mean())
    records = []
    for i, t in enumerate(times):
        for sensor, values in measured.items():
            records.append(row(t, 'pore_pressure', sensor, 'observations', values[i]))
        records.append(row(t, 'factor_of_safety', 'slope', 'observations', paper[i, 1]))
    cases = [('full', 'full', 40, 12, .5), ('split', 'split', 40, 12, .5)]
    if fine:
        cases.append(('fine', 'full', 72, 20, .2))
    details = {}
    for name, parameter_key, nx, nz, dtmax in cases:
        t, out, info = solver.solve(.030, nx=nx, nz=nz, dtmax=dtmax, **parameters[parameter_key])
        t = np.asarray(t)
        if (t.ndim != 1 or len(t) < 2 or not np.isfinite(t).all() or
                t[0] != 0 or t[-1] < 26-1e-9 or np.any(np.diff(t) <= 0)):
            raise ValueError('External solver did not cover the registered observation window.')
        sampled = {}
        for sensor in measured:
            raw = np.asarray(out[sensor])
            if raw.shape != t.shape or not np.isfinite(raw).all():
                raise ValueError(f'Invalid external pressure history: {sensor}.')
            sampled[sensor] = np.interp(times, t, raw)
            for ti, value in zip(times, sampled[sensor]):
                records.append(row(ti, 'pore_pressure', sensor, name+'_raw', value))
                records.append(row(ti, 'pore_pressure', sensor, name, max(0., value)))
        fs = fs0*(1-np.maximum(sampled['P4'], 0)/(2*16.17*1.07))
        records.extend(row(ti, 'factor_of_safety', 'slope', name, value) for ti, value in zip(times, fs))
        details[name] = dict(parameters=parameters[parameter_key], nx=nx, nz=nz, dtmax_h=dtmax,
                             internal_saved_states=len(t),
                             author_reported_mass_error=float(info['mass_err']))
    write_history(output/'history.csv', records)
    write_json(output/'worker_result.json', dict(
        runtime=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
        solves=details, fs_baseline_from_target=fs0,
        observation_operator='linear time interpolation; pressure clipped at zero only in non-raw variants',
        mechanics='FS0*(1-max(u_P4,0)/(2*16.17*1.07)); missing P1=0 with divisor 2 retained',
        scope='Standalone external FEM reference; no native OHQ solve or author workbook export'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--fine', action='store_true')
    args = parser.parse_args()
    run(args.work, args.output, args.fine)


if __name__ == '__main__':
    main()
