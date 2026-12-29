"""Source-compatible A1 calibration parameter decode and pressure objective.

Reproduces, in this project's own architecture, the parameter decode and
pooled-pressure-RMSE objective that the delivered
Milad_delivery_2026-12-20/code_packages/A1_validated_code/A1_validated_code/
calibrate_A1.py computes inside its score(u, tend):

    z = lo + clip(u, 0, 1) * (hi - lo)                      # decode
    e = max(interp(model, t), 0) - observations[t]           # P2-P5, t<=tend
    v = sqrt(mean(e**2))                                     # (or 20.0 on solver failure)
    score = v + 2*sum(max(u-1, 0) + max(-u, 0))               # + boundary penalty

Only the decode and the (sensor, time)-keyed pressure comparison are
reproduced here. No forward solve is run: this module evaluates the
objective against already-completed, hash-verified archived histories (see
ArchivedHistoryBackend) or a synthetic test double, never a new simulation.
calibrate_A1.py's own CMA-ES optimizer and *.pkl checkpoint state are out of
scope -- see the module docstring's "Scope" section below.

Why not `import richards2d` / `from common import *` directly: richards2d
is the actual forward FEM solver (heavy, and a new run is explicitly out of
scope here); common.py's obs() reads Fig8_*.csv via a relative glob from the
process's current working directory, which this project does not rely on.
The decode formula itself (calibrate_A1.py's lo/hi arrays and par()) was
independently verified by AST-extracting just that assignment/function --
see Progress/296_Codex_Integration_Unblock_Review_2026-12-29/
review_mesh_and_A1_oracles.py -- and decode_parameters() below reproduces
it against that review's own numeric oracles in
tests/test_a1_calibration_objective.py.

Scope
-----
Built: decode_parameters, boundary_penalty, the archived-history pressure
objective (via validation.reference_history.compare -- exact time-key
matching, no interpolation/regridding, since archived histories already
share the observations' time grid; all four of SENSORS are required, not
just a matching subset), evaluate_candidate (mirrors score()'s decode +
objective + penalty composition; a raised SolverFailure or a status!='ok'
outcome both score as SOLVER_FAILURE_LOSS, while any other exception, e.g.
a bad config or a provenance violation, propagates uncaught rather than
being mistaken for a solver non-convergence), ArchivedHistoryBackend (a
hash-verified replay of one already-completed run/variant, bound to and
checked against that run's own params_A1.json snapshot via its manifest's
source_sha256 -- refuses a candidate whose decoded parameters do not match
that snapshot, rather than silently reporting the old fixed history's loss
as if freshly computed for a different candidate), two backend test
doubles (AlwaysFailingBackend, ToyParameterDependentBackend -- the latter's
result actually varies with its input, to exercise that parameters are
correctly threaded through), and a JSON-config-driven CLI (reusing
external_cases.new_output's output/source disjointness guard) that
evaluates this on existing completed histories.

Not built (future work, not authorized here): running calibrate_A1.py's own
CMA-ES optimizer or richards2d solver, loading/writing its *.pkl checkpoint
state, fitting new material parameters, or promoting any result into the
native/global pipeline or the app/engine pin.
"""
import argparse
import json
import math
from pathlib import Path

from validation.external_cases import A1_CASE, new_output
from validation.reference_history import compare, read_history, sha256, write_json

SCHEMA = 'ohq-slope.a1-calibration-objective.v1'
SENSORS = ('P2', 'P3', 'P4', 'P5')
HISTORY_SCHEMA = 'ohq-slope.reference-history.v1'

# (name, is_log, lo, hi) per normalized parameter, in calibrate_A1.py's own
# lo/hi order. is_log=True means the bound is log-space (lo/hi below are the
# already-exponentiated, physical-unit bounds; the log is taken here).
PARAMETER_BOUNDS = (
    ('Ks', True, 0.005, 0.3),
    ('Ka', True, 0.3, 30.0),
    ('por', False, 0.30, 0.45),
    ('psi0', False, 5.0, 20.0),
    ('layer0', True, 0.05, 20.0),
    ('layer1', True, 0.05, 20.0),
    ('layer2', True, 0.05, 20.0),
    ('hp', False, 0.0, 0.6),
)

# calibrate_A1.py's score() falls back to this value when R.solve() raises;
# kept as a named constant so a failed evaluation is never mistaken for a
# low-error success.
SOLVER_FAILURE_LOSS = 20.0


def _validate_u(u):
    if len(u) != len(PARAMETER_BOUNDS):
        raise ValueError(f'Expected {len(PARAMETER_BOUNDS)} normalized parameters, got {len(u)}.')
    if not all(math.isfinite(ui) for ui in u):
        raise ValueError(f'All {len(PARAMETER_BOUNDS)} normalized parameters must be finite: {list(u)!r}.')


def _validate_through_h(through_h):
    through_h = float(through_h)
    if not (math.isfinite(through_h) and through_h > 0):
        raise ValueError(f'through_h_inclusive must be finite and positive, got {through_h!r}.')
    return through_h


def decode_parameters(u):
    """calibrate_A1.py's par(u): u is clipped to [0,1] per component before
    the log/linear scale. That clip is part of the decode (so a decoded
    parameter is always within its physical bounds); it is distinct from
    boundary_penalty, which scores the RAW u."""
    _validate_u(u)
    values = []
    for ui, (_, is_log, lo, hi) in zip(u, PARAMETER_BOUNDS):
        clipped = min(1.0, max(0.0, ui))
        lo_z, hi_z = (math.log(lo), math.log(hi)) if is_log else (lo, hi)
        z = lo_z + clipped * (hi_z - lo_z)
        values.append(math.exp(z) if is_log else z)
    Ks, Ka, por, psi0, layer0, layer1, layer2, hp = values
    return dict(Ks=Ks, Ka=Ka, por=por, psi0=psi0, layers=[layer0, layer1, layer2], hp=hp)


def boundary_penalty(u):
    """calibrate_A1.py's 2*sum(max(u-1,0)+max(-u,0)) over the raw, unclipped
    u -- how far out of [0,1] the candidate truly is."""
    _validate_u(u)
    return 2.0 * sum(max(ui - 1.0, 0.0) + max(-ui, 0.0) for ui in u)


def parameters_match(a, b, rel_tol=1e-6, abs_tol=1e-9):
    """True if two decode_parameters()-shaped dicts agree within a tolerance
    wide enough for decode round-trip rounding (~1e-15 relative, observed)
    but far tighter than any two physically distinct candidates would be."""
    scalars = ('Ks', 'Ka', 'por', 'psi0', 'hp')
    if not all(math.isclose(a[k], b[k], rel_tol=rel_tol, abs_tol=abs_tol) for k in scalars):
        return False
    return all(math.isclose(x, y, rel_tol=rel_tol, abs_tol=abs_tol)
               for x, y in zip(a['layers'], b['layers']))


def _clipped_pressure_rows(rows, variant):
    """Rows for one model variant, pressure-only, restricted to SENSORS,
    with each value clipped to >=0 (the source's max(interpolated
    pressure, 0) observation operator). Does not mutate `rows`. The
    pre-clip value is validated finite first: max(nan, 0.0) returns nan in
    Python (order-dependent -- max(0.0, nan) returns 0.0), so clipping alone
    would not reliably sanitize a non-finite archived value into one; this
    rejects it instead of letting it silently reach the comparison."""
    out = []
    for r in rows:
        if r['variant'] != variant or r['quantity'] != 'pore_pressure' or r['location_id'] not in SENSORS:
            continue
        if not math.isfinite(r['value']):
            raise ValueError(f"Non-finite archived pressure value for {r['location_id']} at "
                              f"t={r['time_h']}h (variant {variant!r}); refusing to clip it.")
        out.append(dict(r, value=max(r['value'], 0.0)))
    return out


def _observation_rows(rows):
    return [dict(r) for r in rows if r['variant'] == 'observations'
            and r['quantity'] == 'pore_pressure' and r['location_id'] in SENSORS]


def archived_pressure_objective(history_rows, model_variant, through_h):
    """Pooled pressure RMSE (kPa) between an archived model variant (clipped
    to >=0 pore pressure over P2-P5) and the archived 'observations'
    variant, through_h inclusive. Exact (sensor, time)-key matching via
    validation.reference_history.compare -- no interpolation or regridding,
    because an already-completed archived history shares the observations'
    own time grid. Requires all four of SENSORS to actually appear in the
    matched result: compare() on its own only requires the two sides' keys
    to agree, so a sensor missing from BOTH sides would otherwise pass
    silently on the remaining subset. Also carries compare()'s signed `bias`
    per sensor/pooled, reported separately from the (unsigned) RMSE used as
    the loss term -- not a claim that either floor is itself a physical
    sensor law."""
    through_h = _validate_through_h(through_h)
    model_rows = _clipped_pressure_rows(history_rows, model_variant)
    obs_rows = _observation_rows(history_rows)
    result = compare(model_rows, obs_rows, model_variant, 'observations', through_h=through_h)
    present = {d['location_id'] for d in result['by_location']}
    missing = sorted(set(SENSORS) - present)
    if missing:
        raise ValueError(f'Archived pressure objective is missing sensor(s) {missing}; need all of {SENSORS}.')
    return result


class SolverFailure(Exception):
    """A backend raises this when a candidate's forward evaluation could not
    complete; evaluate_candidate converts it to status='failed' with
    SOLVER_FAILURE_LOSS. Any OTHER exception (bad config, unit mismatch,
    a provenance/contract violation) is deliberately left to propagate
    uncaught -- those are not 'the solver failed to converge' and must
    never be scored as if they were."""


class ArchivedHistoryBackend:
    """Fixed parameter-audit backend: every evaluate() call replays the SAME
    already-completed, hash-verified archived history. This is NOT a
    candidate-specific forward solve: evaluate() verifies the candidate's
    decoded parameters actually match the params_A1.json snapshot that
    produced this run's variant (full_raw<-'full', split_raw<-'split'),
    bound via the run's own manifest source_sha256 -- not merely a comment
    -- and refuses a mismatched candidate rather than silently reporting an
    old fixed history's loss as if it were freshly computed for it. A real
    optimizer backend -- future work, not built here -- would instead run
    richards2d with the decoded parameters and return a newly computed
    history.
    """

    VARIANT_TO_SNAPSHOT_KEY = {'full_raw': 'full', 'split_raw': 'split'}

    def __init__(self, run_dir, variant, case_id=A1_CASE):
        self.run_dir = Path(run_dir).resolve()
        self.variant = variant
        self.case_id = case_id
        if variant not in self.VARIANT_TO_SNAPSHOT_KEY:
            raise ValueError(f'Unsupported archived variant {variant!r}; '
                              f'expected one of {sorted(self.VARIANT_TO_SNAPSHOT_KEY)}.')
        manifest = json.loads((self.run_dir / 'manifest.json').read_text())
        if manifest.get('schema') != HISTORY_SCHEMA or manifest.get('state') != 'completed':
            raise ValueError('ArchivedHistoryBackend requires a completed normalized history run.')
        if manifest.get('case_id') != case_id:
            raise ValueError(f'Case id mismatch: backend is bound to {case_id!r}, run has {manifest.get("case_id")!r}.')
        if sha256(self.run_dir / 'history.csv') != manifest.get('history_sha256'):
            raise ValueError('History hash differs from manifest; refusing stale/edited data.')
        snapshot_path = self.run_dir / 'source_snapshot' / 'params_A1.json'
        if not snapshot_path.is_file():
            raise ValueError(f'Missing bound parameter snapshot: {snapshot_path}')
        expected_hash = manifest.get('source_sha256', {}).get('params_A1.json')
        if not expected_hash or sha256(snapshot_path) != expected_hash:
            raise ValueError('params_A1.json snapshot hash differs from manifest; refusing stale/edited data.')
        snapshot_key = self.VARIANT_TO_SNAPSHOT_KEY[variant]
        snapshot = json.loads(snapshot_path.read_text())
        if snapshot_key not in snapshot:
            raise ValueError(f'params_A1.json snapshot has no {snapshot_key!r} entry.')
        self.manifest = manifest
        self.bound_parameters = snapshot[snapshot_key]
        self.rows = read_history(self.run_dir / 'history.csv')

    def evaluate(self, parameters, through_h):
        if not isinstance(parameters, dict) or set(parameters) != {'Ks', 'Ka', 'por', 'psi0', 'layers', 'hp'}:
            raise ValueError('evaluate() requires a decode_parameters()-shaped dict.')
        if not parameters_match(parameters, self.bound_parameters):
            raise ValueError(
                f"Candidate parameters do not match this archived run's bound snapshot "
                f"({self.variant!r} <- params_A1.json[{self.VARIANT_TO_SNAPSHOT_KEY[self.variant]!r}]); "
                'this backend is a fixed parameter-audit fixture, not a candidate-specific solve.')
        through_h = _validate_through_h(through_h)
        detail = archived_pressure_objective(self.rows, self.variant, through_h)
        rmse = detail['pooled']['pore_pressure']['rmse']
        if not (math.isfinite(rmse) and rmse >= 0):
            raise ValueError(f'Backend produced a non-finite or negative RMSE: {rmse!r}.')
        return dict(status='ok', pooled_rmse_kPa=rmse, detail=detail)


class AlwaysFailingBackend:
    """Test double exercising the status='failed' dict path with no real
    solver (as opposed to ToyParameterDependentBackend, which exercises the
    raised-SolverFailure path)."""

    def evaluate(self, parameters, through_h):
        return dict(status='failed', detail='synthetic failure for testing')


class ToyParameterDependentBackend:
    """Test double whose result actually depends on the candidate parameters
    (unlike ArchivedHistoryBackend, which is deliberately parameter-
    independent), to exercise that evaluate_candidate correctly threads
    decoded parameters through to a backend that uses them. Deterministic
    and reviewable; not a physical model and not a real forward solve.
    Raises SolverFailure (rather than returning a 'failed' dict) when Ks
    exceeds fail_above_Ks, exercising that path without a real solver."""

    def __init__(self, fail_above_Ks=None):
        self.fail_above_Ks = fail_above_Ks

    def evaluate(self, parameters, through_h):
        if self.fail_above_Ks is not None and parameters['Ks'] > self.fail_above_Ks:
            raise SolverFailure(f"toy backend: Ks={parameters['Ks']} exceeds {self.fail_above_Ks}")
        rmse = abs(parameters['Ks'] - 0.05) + abs(parameters['psi0'] - 10.0) / through_h
        return dict(status='ok', pooled_rmse_kPa=rmse, detail='toy backend, not a physical model')


def evaluate_candidate(u, backend, through_h):
    """Mirrors calibrate_A1.py's score(u, tend): decode u, ask `backend` to
    evaluate at the decoded parameters for this window, and add the
    boundary penalty on raw u. A backend-raised SolverFailure (or a
    status!='ok' outcome dict) scores as SOLVER_FAILURE_LOSS, matching the
    source's own except-clause fallback -- never treated as a successful
    low-error evaluation. Any OTHER exception from `backend.evaluate`
    (malformed config, a provenance/contract violation) is NOT caught here:
    those are not 'the solver failed to converge' and must not be silently
    turned into a failed-solver loss."""
    parameters = decode_parameters(u)
    through_h = _validate_through_h(through_h)
    try:
        outcome = backend.evaluate(parameters, through_h)
    except SolverFailure as exc:
        outcome = dict(status='failed', detail=f'SolverFailure: {exc}')
    if outcome['status'] == 'ok':
        pooled_rmse = outcome['pooled_rmse_kPa']
        if not (math.isfinite(pooled_rmse) and pooled_rmse >= 0):
            raise ValueError(f'Backend reported a non-finite or negative RMSE: {pooled_rmse!r}.')
        loss_term = pooled_rmse
    else:
        pooled_rmse = None
        loss_term = SOLVER_FAILURE_LOSS
    penalty = boundary_penalty(u)
    return dict(schema=SCHEMA, status=outcome['status'], candidate_u=list(u), parameters=parameters,
                through_h_inclusive=through_h, sensors=list(SENSORS), pressure_unit='kPa',
                observation_operator='source_A1_positive_part_pressure',
                pooled_rmse_kPa=pooled_rmse, boundary_penalty=penalty,
                solver_failure_loss_used=(SOLVER_FAILURE_LOSS if outcome['status'] != 'ok' else None),
                loss=loss_term + penalty, detail=outcome.get('detail'))


def run_task(config):
    """config: case_id, run (completed history folder), model_variant,
    through_h_inclusive, candidate_u. Always uses ArchivedHistoryBackend --
    a fixed parameter-audit against an existing completed history, never a
    new solve. Returns the same explicit report evaluate_candidate does,
    plus source-hash/case-id provenance and an explicit `mode` label."""
    backend = ArchivedHistoryBackend(config['run'], config['model_variant'], config.get('case_id', A1_CASE))
    report = evaluate_candidate(config['candidate_u'], backend, config['through_h_inclusive'])
    report['mode'] = 'archived_history_audit_not_candidate_simulation'
    report['case_id'] = backend.case_id
    report['run'] = str(backend.run_dir)
    report['model_variant'] = config['model_variant']
    report['history_sha256'] = backend.manifest['history_sha256']
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--config', required=True, help='JSON task config (see run_task docstring).')
    parser.add_argument('--output', required=True, help='Output directory; must not already exist, '
                         'and must be disjoint from the run folder named in --config.')
    args = parser.parse_args(argv)
    config = json.loads(Path(args.config).read_text())
    try:
        report = run_task(config)
        run_dir = Path(config['run']).resolve()  # new_output only resolves `output`, not `source`
        output = new_output(args.output, source=run_dir)
        write_json(output / 'report.json', report)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
