"""Run a sealed polygon-cell diagnostic; no experimental rainfall or FS."""
import argparse
import hashlib
import json
from pathlib import Path

from hydrology.column import DEFAULT, BINARY, ENGINE, ROOT
from hydrology.polygon_diagnostic import sealed_trial


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('geometry', type=Path, help='JSON with polygon_m vertices in metres')
    parser.add_argument('--columns', type=int, default=4)
    parser.add_argument('--layers', type=int, default=7)
    parser.add_argument('--total-head-m', type=float,
                        help='Constant total hydraulic head; omit for sealed redistribution')
    parser.add_argument('--flux-formulation', choices=['two_point','corrected_diagnostic'],default='two_point')
    parser.add_argument('--step-seconds',type=int,choices=[15,30],default=30)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    native_folder = args.output.parent/(args.output.stem+'_files')
    if args.output.exists() or native_folder.exists():
        parser.error('Choose a new output path; prior study outcomes are preserved.')
    geometry = json.loads(args.geometry.read_text())
    spec = dict(DEFAULT, formulation='cell_centred', rainfall_mm_h=0., rain_duration_h=0.,
                duration_h=.25, output_interval_h=.05, solver_step_h=args.step_seconds/3600)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = sealed_trial(native_folder, geometry['polygon_m'], args.columns, args.layers,
                              spec=spec, total_head_m=args.total_head_m,
                              flux_formulation=args.flux_formulation)
    except Exception as error:
        args.output.write_text(json.dumps(dict(state='failed', passed=False, error=str(error),
                                              scope='Sealed polygon diagnostic only'),indent=2)+'\n')
        raise
    criteria = dict(conservation=result['water_balance_max_residual_m3'] < 1e-10,
                    per_cell_ledgers=result['per_cell_endpoint_ledger_max_residual_m3'] < 1e-10,
                    moisture_bounds=all(spec['theta_res']<v<1 for name,series in result['raw'].items()
                                        if name.startswith('theta_') for _,v in series))
    if args.total_head_m is not None:
        criteria.update(hydrostatic_head=result['max_head_drift_m'] < 1e-8,
                        zero_face_flow=result['max_face_flow_m3_day'] < 1e-8)
    result.update(state='completed', criteria=criteria, passed=all(criteria.values()), spec=spec,
                  provenance=dict(geometry_sha256=hashlib.sha256(args.geometry.read_bytes()).hexdigest(),
                      binary_sha256=hashlib.sha256(BINARY.read_bytes()).hexdigest(),
                      source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in [ROOT/'hydrology/polygon_diagnostic.py',ROOT/'validation/polygon_mesh.py',
                                    Path(__file__),ROOT/'hydrology/polygon_flux.py',ROOT/'components/polygon_flux.json',
                                    ENGINE/'resources/unsaturated_soil.json']},
                      build=json.loads((BINARY.parent/'build.json').read_text())))
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    if not result['passed']:
        raise SystemExit('Sealed polygon check failed; report and native files retained.')


if __name__ == '__main__': main()
