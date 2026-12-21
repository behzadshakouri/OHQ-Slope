"""Four cached-state conditioning diagnostics; no native or reference integration."""
import argparse
import json
import math
from pathlib import Path

from hydrology.a1_nodal_registration import register
from hydrology.a1_precise_cap_reference import PreciseLaw
from hydrology.a1_scaled_water import MU
from hydrology.a1_shifted_controller import ShiftedResidual, RELATIVE_STEP
from hydrology.column import ROOT
from scripts.a1_wet_native_probe import throughput
from validation.reference_history import sha256, write_json

STATES = (29, 30, 31, 32)


def study(registration, failed_dir, references, output):
    import numpy as np
    registration, failed_dir, references, output = [Path(f).resolve() for f in
                                                   (registration, failed_dir, references, output)]
    fp = json.loads((failed_dir / 'provenance.json').read_text())
    rp = json.loads((references / 'provenance.json').read_text())
    if json.loads((failed_dir / 'failure.json').read_text())['case'] != '400' or not json.loads((references / 'summary.json').read_text())['reference_pressure1mm_intergrid_qualified']:
        raise ValueError('Expected failed400 and qualified precise references required.')
    fixed = {}
    for p in (fp, rp):
        fixed.update({**p['profile_sha256'], **p['retained_sha256'], **p.get('object_sha256', {})})
    if any(sha256(f) != h for f, h in fixed.items()) or sha256(registration) != fp['registration_sha256']:
        raise ValueError('Prerequisite profile/input bytes changed.')
    history_file = references / 'reference_400/history.json'
    retained = {str(folder / name): sha256(folder / name) for folder, names in
                ((failed_dir, ('provenance.json', 'failure.json', 'native_400/native.log', 'native_400/solution_details.txt', 'native_400/wet.ohq', 'native_400/wet_components.json')),
                 (references, ('summary.json', 'provenance.json', 'reference_400/history.json'))) for name in names}
    profiles = {f: sha256(f) for f in set(fixed) | {str(ROOT / 'scripts/a1_wet_conditioning_audit.py')}}
    output.mkdir(exist_ok=False)
    provenance = dict(profile_sha256=profiles, retained_sha256=retained,
                      registration_sha256=sha256(registration), native_runs=0,
                      new_reference_integrations=0, cached_states=list(STATES),
                      current_fd_relative_step=RELATIVE_STEP)
    write_json(output / 'provenance.json', provenance)
    case = json.loads(registration.read_text()); variant = case['variants']['full']
    nodal = register(case, 8, 4, 'full'); model = ShiftedResidual(nodal, variant)
    law = PreciseLaw(nodal['geometry'], variant)
    history = json.loads(history_file.read_text()); volume = np.array(nodal['geometry']['lumped_volume_m3'])
    dt = history[-1]['time_day'] / 400; total_rain = math.fsum(nodal['rain_total_m3_day'])
    records = []
    def encode(row):
        if any(row['reaction_m3_day']):
            raise ValueError('Selected pre-activation diagnostic states must have zero reactions.')
        eta = model.encode(row['water_m3'], row['reaction_m3_day'])
        eta[40] -= total_rain * row['time_day'] / MU
        return eta
    def residual(eta, past):
        result, _ = model.parts(eta)
        result[:42] += (eta[:42] - past[:42]) / dt
        return result
    try:
        for number in STATES:
            row, old = history[number-1], history[number-2]
            eta, past = encode(row), encode(old)
            h = np.array(model.decode(eta)); n = len(eta)
            if any(h == 0):
                raise ValueError('Zero-head inverse derivative needs a separate directional scope.')
            jf, capacity = law.pressure_jacobian(h)
            pressure_fd = np.empty((40, 40))
            for i in range(40):
                delta = min(1e-6, .01 * abs(h[i])); values = []
                for multiple in (2, 1, -1, -2):
                    perturbed = h.copy(); perturbed[i] += multiple * delta
                    values.append(law.evaluate(perturbed)[1])
                pressure_fd[:, i] = (-values[0] + 8*values[1] - 8*values[2] + values[3])/(12*delta)
            head_error = float(np.max(abs(jf-pressure_fd)) / np.max(abs(jf)))
            analytic_spatial = model.boundary(eta)
            analytic_spatial[:40, :40] += jf / capacity[np.newaxis, :]
            analytic = analytic_spatial.copy()
            analytic[np.arange(42), np.arange(42)] += 1/dt
            q = throughput(model, variant, eta)
            q[:42] += abs(eta[:42]-past[:42])/dt
            scale = np.maximum(1e-12, np.maximum(np.maximum(abs(eta), abs(past)), dt*q))
            radius = RELATIVE_STEP * scale
            if not np.all(eta-radius > 0):
                raise ValueError('Diagnostic requires the qualified positive nonlimited central domain.')
            finite = np.empty((n, n)); fd_soil = np.empty((n, n)); samples35 = []
            for col in range(n):
                plus, minus = eta.copy(), eta.copy()
                plus[col] += radius[col]; minus[col] -= radius[col]
                rp0, _ = model.parts(plus); rm0, _ = model.parts(minus)
                fd_soil[:, col] = (rp0-rm0)/(plus[col]-minus[col])
                finite[:, col] = (residual(plus, past)-residual(minus, past))/(plus[col]-minus[col])
                if col == 35:
                    samples35 = [float(model.decode(minus)[35]), float(h[35]), float(model.decode(plus)[35])]
            r = residual(eta, past)
            base_physical = r * MU
            adjacent = []
            for direction in (-math.inf, None, math.inf):
                value = float(eta[35]) if direction is None else math.nextafter(float(eta[35]), direction)
                nearby = eta.copy(); nearby[35] = value
                rr = residual(nearby, past)*MU
                adjacent.append(dict(eta=value, water_content=float(MU*value/volume[35]),
                                     pressure_m=float(model.decode(nearby)[35]),
                                     node35_BE_residual_m3_day=float(rr[35]),
                                     max_BE_residual_m3_day=float(np.max(abs(rr))),
                                     max_residual_change_m3_day=float(np.max(abs(rr-base_physical)))))
            normal = float(np.max(abs(analytic_spatial)))
            analytic_conservation = float(np.max(abs(np.sum(analytic_spatial, axis=0))))/normal
            finite_conservation = float(np.max(abs(np.sum(fd_soil, axis=0))))/float(np.max(abs(fd_soil)))
            delta_analytic = np.linalg.solve(analytic, -r)
            delta_finite = np.linalg.solve(finite, -r)
            saturated_eta = volume[35]*law.material['porosity']*law.material['maximum_saturation']/MU
            errors = dict(pressure_Jacobian_relative=head_error,
                          analytic_column_conservation_relative=analytic_conservation,
                          finite_column_conservation_relative=finite_conservation)
            criteria = dict(pressure_Jacobian=head_error <= 1e-5,
                            analytic_conservation=analytic_conservation <= 1e-9,
                            finite_conservation=finite_conservation <= 1e-9)
            record = dict(state=number, time_day=row['time_day'], passed=all(criteria.values()),
                          criteria=criteria, errors=errors, reference_node35_head_m=row['pressure_m'][35],
                          decoded_node35_head_m=float(h[35]), node35_capacity_m2=float(capacity[35]),
                          node35_dh_deta_m=float(MU/capacity[35]),
                          node35_eta=float(eta[35]), node35_saturated_eta=float(saturated_eta),
                          node35_gap_eta=float(saturated_eta-eta[35]), node35_FD_radius_eta=float(radius[35]),
                          node35_radius_scale_is_current=bool(scale[35] == abs(eta[35])),
                          node35_FD_heads_m=samples35, node35_stencil_crosses_zero=samples35[0] < 0 < samples35[2],
                          node35_spatial_column_relative_error=float(np.max(abs(fd_soil[:,35]-analytic_spatial[:,35]))/np.max(abs(analytic_spatial[:,35]))),
                          whole_spatial_matrix_relative_error=float(np.max(abs(fd_soil-analytic_spatial))/normal),
                          analytic_BE_condition=float(np.linalg.cond(analytic)), finite_BE_condition=float(np.linalg.cond(finite)),
                          encoded_reference_max_BE_defect_m3_day=float(np.max(abs(base_physical[:40]))),
                          encoded_reference_node35_BE_defect_m3_day=float(base_physical[35]),
                          node35_linear_direction_analytic=float(delta_analytic[35]),
                          node35_linear_direction_finite=float(delta_finite[35]),
                          linear_direction_max_difference_physical_water_m3=float(MU*np.max(abs(delta_analytic[:40]-delta_finite[:40]))),
                          adjacent_node35=adjacent,
                          note='Independent reconstruction at rounded cached reference, not the missing native iterate or actual engine matrix. Linear directions are not new roots.')
            folder = output / f'state_{number}'; folder.mkdir()
            for name, array in (('pressure_analytic', jf), ('pressure_fivepoint', pressure_fd),
                                ('BE_analytic', analytic), ('BE_current_radius', finite)):
                np.savetxt(folder / (name + '.txt'), array, fmt='%.17g')
            write_json(folder / 'summary.json', record); records.append(record)
            write_json(output / 'partial.json', records)
            if not record['passed']:
                raise ValueError('Offline diagnostic precision gate failed; no next state.')
        unchanged = all(sha256(f) == h for f,h in {**profiles, **retained}.items()) and sha256(registration) == provenance['registration_sha256']
        result = dict(passed=unchanged and len(records)==4 and all(r['passed'] for r in records), records=records,
                      inputs_unchanged=unchanged, native_runs=0, new_reference_integrations=0,
                      diagnosis_scope_complete=unchanged and len(records)==4,
                      native400_accuracy_qualified=False, native_failure_causality_proven=False,
                      scope='Four cached reference-state matrix/roundoff diagnostics. Actual failed native iterates and raw history are unavailable; no global representability lower bound or physical validation.')
        write_json(output / 'summary.json', result)
        if not result['passed']:
            raise ValueError('Offline diagnostic identity/precision gate failed.')
        return result
    except Exception as error:
        write_json(output / 'failure.json', dict(passed=False, error_type=type(error).__name__, error=str(error), completed_records=records))
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('registration', 'failed-dir', 'references', 'output'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    result = study(args.registration, args.failed_dir, args.references, args.output)
    print('Offline conditioning diagnosis:', result['passed'])


if __name__ == '__main__':
    main()
