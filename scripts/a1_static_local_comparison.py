"""Compare a retained static native secant column with the local head derivative."""
import argparse
import json
from pathlib import Path

from hydrology.a1_nodal_registration import register
from hydrology.a1_precise_cap_reference import PreciseLaw
from hydrology.a1_shifted_controller import ShiftedResidual
from scripts.a1_water_jacobian import read_matrix
from validation.reference_history import sha256, write_json


def compare(registration, probe, output):
    import numpy as np
    registration, probe, output = [Path(f).resolve() for f in (registration, probe, output)]
    fixed = {str(f): sha256(f) for f in (registration, probe/'state.txt', probe/'matrix.txt', probe/'review/summary.json')}
    if not json.loads((probe/'review/summary.json').read_text())['passed']:
        raise ValueError('Qualified native static finite-radius audit required.')
    case = json.loads(registration.read_text()); variant = case['variants']['full']
    nodal = register(case, 8, 4, 'full'); model = ShiftedResidual(nodal, variant)
    law = PreciseLaw(nodal['geometry'], variant)
    state = np.loadtxt(probe/'state.txt', skiprows=1); native, dt = read_matrix(probe/'matrix.txt')
    if state.shape != (54,8):
        raise ValueError('Complete54unknown state required.')
    eta = state[:,0]; head = model.decode(eta)
    if any(h == 0 for h in head):
        raise ValueError('No classical inverse derivative at zero; separate directional scope needed.')
    jf, capacity = law.pressure_jacobian(head)
    analytic = model.boundary(eta); analytic[:40,:40] += jf/capacity[np.newaxis,:]
    spatial = native.copy()
    for i in range(42):spatial[i,i] -= 1/dt
    unchanged = all(sha256(f) == h for f,h in fixed.items())
    result = dict(inputs_unchanged=unchanged, retained_sha256=fixed,
                  script_sha256=sha256(Path(__file__)), node=35,
                  native_eta=float(eta[35]), independent_decoded_pressure_m=head[35],
                  native_pressure_m=float(state[35,6]-nodal['geometry']['nodes_m'][35][1]),
                  native_vs_local_analytic_column_relative=float(np.max(abs(spatial[:,35]-analytic[:,35]))/np.max(abs(analytic[:,35]))),
                  native_FD_radius=float(state[35,7]), native_runs=0, new_reference_integrations=0,
                  scope='Actual retained native finite-radius column versus local analytic derivative; no new solve or transient-causality proof')
    write_json(output, result)
    if not unchanged:raise ValueError('Probe evidence changed during comparison.')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('registration','probe','output'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();print(json.dumps(compare(args.registration,args.probe,args.output),indent=2))


if __name__=='__main__':main()
