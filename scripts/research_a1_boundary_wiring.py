#!/usr/bin/env python3
"""Evaluate the bounded canonical-support A1 research wiring.

Uses attributed accepted worker230 definitions and proposed240 boundary
coefficients from an explicitly supplied research folder. This is a frozen,
synthetic-state experiment with unresolved terms, not a physical solver.
Imports do not read research artifacts, run experiments or write outputs.
"""
from pathlib import Path
import argparse
import ast
import json
import math
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hydrology.a1_boundary_residual import build_registry, supply, build_interior_registry, supply_interior, assemble_storage_rate_validated, boundary_branch
from hydrology.a1_rainfall_map import assign

def evaluate(research_root):
    """Return the four synthetic-state records; read only, no output writes.

    Requires the preserved 230/233/240/243 research artifacts. Historical
    geometry definitions retain their original local project dependencies.
    Every incomplete cell stays None and global_complete remains False.
    """
    r = Path(research_root).resolve()
    src = r / 'Progress/233_Codex_Evaluator_and_Physical_Residual_Review_2026-12-27/worker230_source_snapshot.py'
    body = []
    for n in ast.parse(src.read_text()).body:
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and (n.value.func.id == 'print'):
            break
        body.append(n)
    ns = {}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(src), 'exec'), ns)
    ns['ROOT'] = r
    can = json.loads((r / 'Progress/240_N3_Canonical_Operator_Consolidated_Full_Precision_2026-12-27/consolidated_registry.json').read_text())
    reference = json.loads((r / 'Progress/243_Codex_Physical_Storage_Wiring_2026-12-27/wiring_records.json').read_text())
    out = {}
    for fit in ['full', 'split']:
        (v, mesh, solve, reg) = ns['load_199'](fit)
        cls = {i: ns['classify_face'](v, mesh, i, f) for (i, f) in enumerate(v['basis']['faces'])}
        states = ns['make_states'](fit, v)
        ns['tune_switch_fixture'](v, mesh, solve, reg, fit, cls, states)
        mapping = assign(mesh, reg['rainfall'], reg['unit_width_m'], 'source_reference')
        rain = {x['boundary_face_index']: x['rate_m3_day'] for x in mapping['items'] if x['kind'] == 'geometric_crest'}
        corner = {mapping['corner_owner_cell']: mapping['source_corner_rate_m3_day']}
        fitrows = {}
        for (state_name, state) in states.items():
            br = build_registry(mesh)
            physical = {}
            for (bid, bf) in enumerate(mesh['boundary_faces']):
                if br[bid]['resolved']:
                    physical[bid] = dict(boundary_id=bid, qB=0.0, HB=None, resolved=True, role=bf['role'])
                    continue
                x = can[fit][str(bid)]
                if x['route'] == 'unresolved':
                    physical[bid] = dict(boundary_id=bid, qB=None, HB=None, resolved=False, role=bf['role'])
                    continue
                z = sum((pt[1] for pt in bf['endpoints_m'])) / 2
                cap = z + (reg['variants'][fit]['crest_pressure_cap_m'] if bf['role'] == 'crest_rain_with_head_cap' else 0.0)
                AB = bf['length_m'] * reg['unit_width_m']
                B = boundary_branch(state[x['owner']], state[x['other']], rain.get(bid, 0.0), x.get('a_prime_effective', x['a_prime']), x['b_prime'], AB, cap)
                supply(br, bid, B['qB'], 'Codex249proposedcanonical')
                physical[bid] = dict(boundary_id=bid, resolved=True, role=bf['role'], **B)
            ir = build_interior_registry(v['basis']['faces'])
            perface = []
            maxanti = maxraw = maxdiff = 0.0
            for (fi, f) in enumerate(v['basis']['faces']):
                (primary, status, owners) = cls[fi]
                vals = []
                reason = None
                if status != 'resolved':
                    perface.append(dict(face=fi, resolved=False, reason='original_geometry_cone'))
                    continue
                for (own, info) in owners.items():
                    if info['kind'] == 'boundary' and info['role'] != 'inclined_base_sealed':
                        matches = [bid for (bid, bf) in enumerate(mesh['boundary_faces']) if bf['cell'] == own and bf['role'] == info['role'] and all((abs(sum((pt[j] for pt in bf['endpoints_m'])) / 2 - info['point'][j]) < 1e-10 for j in [0, 1]))]
                        assert len(matches) == 1
                        bid = matches[0]
                        if not physical[bid]['resolved']:
                            reason = 'canonical_boundary_unknown:' + str(bid)
                            break
                        HB = physical[bid]['HB']
                        A = info['a'] * info['beta']
                        bar = info['b'] * (state[own] - HB)
                        q = A * (state[own] - state[info['other']]) + bar
                        ans = dict(A1=A, bar1=bar, q1=q, HB=HB, role=info['role'])
                    else:
                        ans = ns['eval_side'](v, mesh, solve, reg, fit, own, info, state)
                    delta = state[own] - state[info['other']]
                    HB = ans['HB'] if info['kind'] == 'boundary' else state[info['support']]
                    raw = info['a'] * info['beta'] * delta + info['b'] * (state[own] - HB)
                    maxraw = max(maxraw, abs(raw - ans['q1']))
                    vals.append(dict(owner=own, other=info['other'], kind=info['kind'], beta=info['beta'], **ans))
                if reason:
                    perface.append(dict(face=fi, resolved=False, reason=reason))
                    continue
                (a, b) = vals
                (p, q) = f['cells']
                delta = state[p] - state[q]
                area = f['face_area']
                Q = ns['balanced_flux'](a['q1'], b['q1'], a['bar1'], b['bar1'], a['A1'], b['A1'], delta) * area
                rev = ns['balanced_flux'](b['q1'], a['q1'], b['bar1'], a['bar1'], b['A1'], a['A1'], -delta) * area
                assert math.isfinite(Q)
                maxanti = max(maxanti, abs(Q + rev))
                supply_interior(ir, fi, Q, 'Codex249canonicalHBvariant')
                perface.append(dict(face=fi, resolved=True, cells=[p, q], primary=primary, area=area, Q=Q, Q_reverse=rev, sides=vals))
            (rate, mask) = assemble_storage_rate_validated(
                len(v['cent']), br, ir, corner,
                expected_interior_ids=range(len(v['basis']['faces'])))
            expected = {0, 1, 127, 136, 137} if fit == 'full' else {0, 1}
            assert mask == expected
            expectedfaces = {0, 232, 249} if fit == 'full' else {0}
            unknown = {x['face'] for x in perface if not x['resolved']}
            assert unknown == expectedfaces
            rr = reference[fit]['states'][state_name]['storage_rates']
            diffs = [abs(x - y) for (x, y) in zip(rate, rr) if x is not None and y is not None]
            fitrows[state_name] = dict(global_complete=False, heads=[state[i] for i in range(len(state))], storage_rates=rate, incomplete_cells=sorted(mask), unknown_faces=sorted(unknown), face_records=perface, boundary_records=list(physical.values()), corner_source=corner, max_integrated_antisymmetry_error=maxanti, max_raw_side_reconstruction_error=maxraw, max_rate_difference_vs243_on_common_complete_cells=max(diffs), physical_qB_difference_vs243=max((abs(physical[x['boundary_id']]['qB'] - x['qB']) for x in reference[fit]['states'][state_name]['boundary_records'] if x['qB'] is not None)))
        out[fit] = {'states': fitrows}
    return out

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--research-root', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path, help='New directory; existing paths are never overwritten')
    args = parser.parse_args(argv)
    if args.output_dir.exists():
        parser.error('--output-dir must be a new directory')
    records = evaluate(args.research_root)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    output = args.output_dir / 'canonical_wiring_records.json'
    output.write_text(json.dumps(records, indent=2) + '\n')
    print(output)
    return 0
if __name__ == '__main__':
    raise SystemExit(main())
