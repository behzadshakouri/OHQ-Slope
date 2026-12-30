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
just a matching subset), a SEPARATE raw/signed pressure diagnostic
(signed_pressure_diagnostic -- same exact comparison, unclipped, reported
alongside but never substituted for the clipped loss), evaluate_candidate
(mirrors score()'s decode + objective + penalty composition; a raised
SolverFailure or a status!='ok' outcome both score as SOLVER_FAILURE_LOSS,
while any other exception, e.g. a bad config or a provenance violation,
propagates uncaught rather than being mistaken for a solver non-
convergence), ArchivedHistoryBackend (a hash-verified replay of one
already-completed run/variant, bound to and checked against that run's own
params_A1.json snapshot via its manifest's source_sha256 -- refuses a
candidate whose decoded parameters do not match that snapshot to within a
documented ULP-scale tolerance (parameters_match), rather than silently
reporting the old fixed history's loss as if freshly computed for a
different candidate), two backend test doubles (AlwaysFailingBackend,
ToyParameterDependentBackend -- the latter's result actually varies with
its input, to exercise that parameters are correctly threaded through),
and a JSON-config-driven CLI (reusing external_cases.new_output's
output/source disjointness guard, plus its own guard against the --config
file itself) that evaluates this on existing completed histories and can
optionally be given declared parameter_provenance/candidate_parameters to
cross-check against what the run/candidate_u actually produce.

Not built (future work, not authorized here): running calibrate_A1.py's own
CMA-ES optimizer or richards2d solver, loading/writing its *.pkl checkpoint
state, fitting new material parameters, or promoting any result into the
native/global pipeline or the app/engine pin.
"""
import argparse
import json
import math
import struct
from pathlib import Path

from validation.external_cases import A1_CASE, new_output
from validation.reference_history import compare, read_history, sha256, validate, write_json

# The only parameter_provenance sub-fields run_task's declared-provenance
# check knows how to verify (see check_declared_provenance). `path` is
# deliberately NOT one of these: it is a machine-specific absolute
# filesystem path (not portable across machines/Dropbox syncs), and the
# run's own manifest-verified source_sha256 already pins the snapshot's
# identity -- any other declared key is rejected rather than silently
# ignored (Progress/301's own A11: "declared parameter `path` must be
# validated/guarded or explicitly unsupported").
_SUPPORTED_PROVENANCE_KEYS = frozenset({'source_file', 'sha256', 'variant'})

SCHEMA = 'ohq-slope.a1-calibration-objective.v1'
SENSORS = ('P2', 'P3', 'P4', 'P5')
HISTORY_SCHEMA = 'ohq-slope.reference-history.v1'
_PARAMETER_KEYS = frozenset({'Ks', 'Ka', 'por', 'psi0', 'layers', 'hp'})

# parameters_match's tolerance, in representable float64 steps (ULPs) per
# field. Chosen from actually measured round-trip divergence, not guessed:
# Progress/301_Codex_A1_Adapter_Final_Review_2026-12-29/review_evidence.json
# found the real archived full/26h candidate decodes with 0 ULPs of
# divergence from its bound params_A1.json snapshot in all 8 fields, and the
# split/20h candidate with 1 ULP in Ks only. A candidate_u perturbation large
# enough to matter is many orders of magnitude more than this: the same
# review's own candidate_u[0] += 1e-8 probe moved the decoded Ks by ~2.9e8
# ULPs. 4 ULPs gives headroom above the observed worst case (1) while
# staying far below anything a genuinely different candidate could produce.
MAX_PARAMETER_ULPS = 4


def _ulps_between(a, b):
    """Representable float64 steps between a and b (0 for bit-identical
    values, 1 for adjacent representable doubles), via the standard
    sign-and-magnitude-to-ordered-integer mapping (Bruce Dawson, "Comparing
    Floating Point Numbers"). Correct across the zero crossing, though no
    physical parameter here is negative."""
    sign_flip = 0x8000000000000000
    ai, bi = struct.unpack('<q', struct.pack('<d', a))[0], struct.unpack('<q', struct.pack('<d', b))[0]
    if ai < 0:
        ai = sign_flip - ai
    if bi < 0:
        bi = sign_flip - bi
    return abs(ai - bi)


def _validate_parameters_shape(parameters):
    """Raises unless `parameters` is exactly a decode_parameters()-shaped
    dict: the 5 scalar keys plus 'layers' with exactly 3 finite elements,
    all values finite. Catches, for example, a 1-element layers list before
    it reaches a zip()-based comparison, which would otherwise silently
    truncate to it instead of raising (found in Progress/301's review)."""
    if not isinstance(parameters, dict) or set(parameters) != _PARAMETER_KEYS:
        raise ValueError(f'Expected a decode_parameters()-shaped dict with keys {sorted(_PARAMETER_KEYS)}.')
    layers = parameters['layers']
    if not isinstance(layers, (list, tuple)) or len(layers) != 3:
        raise ValueError(f"'layers' must have exactly 3 elements, got {layers!r}.")
    scalars = [parameters[k] for k in ('Ks', 'Ka', 'por', 'psi0', 'hp')] + list(layers)
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in scalars):
        raise ValueError(f'All parameter values must be finite numbers: {parameters!r}.')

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


def parameters_match(a, b, max_ulps=MAX_PARAMETER_ULPS):
    """True if two decode_parameters()-shaped dicts agree to within
    max_ulps representable float64 steps in every field -- see
    MAX_PARAMETER_ULPS for why a ULP-scale bound, and not a relative/
    absolute tolerance, is the appropriate policy here."""
    _validate_parameters_shape(a)
    _validate_parameters_shape(b)
    scalars = ('Ks', 'Ka', 'por', 'psi0', 'hp')
    if not all(_ulps_between(a[k], b[k]) <= max_ulps for k in scalars):
        return False
    return all(_ulps_between(x, y) <= max_ulps for x, y in zip(a['layers'], b['layers']))


def _finite_pressure_rows(rows, variant):
    """Rows for one model variant, pressure-only, restricted to SENSORS,
    with ORIGINAL (unclipped) values. Does not mutate `rows`. Shared by the
    clipped source objective below and the raw signed diagnostic, so both
    validate identically before either transforms or compares anything.
    Runs reference_history's own full-history validate() on ALL of `rows`
    first (shape/unit/finite/duplicate-time), not just the subset this
    function goes on to filter to -- both because a caller that bypassed
    read_history() (which already validates on load) must not have a
    malformed row elsewhere in the same history silently skipped just
    because it fell outside this function's own filter, and because it
    must run BEFORE any clip: max(-inf, 0.0) is exactly 0.0 in Python, an
    ordinary-looking finite result, so clipping an unvalidated value first
    would silently launder a non-finite archived value into one instead
    of rejecting it."""
    validate(rows)
    return [dict(r) for r in rows
            if r['variant'] == variant and r['quantity'] == 'pore_pressure' and r['location_id'] in SENSORS]


def _clipped_pressure_rows(rows, variant):
    """_finite_pressure_rows (whose validate() call already guarantees
    every value, including this one, is finite before any clip runs),
    then clipped to >=0 (the source's max(interpolated pressure, 0)
    observation operator)."""
    return [dict(r, value=max(r['value'], 0.0)) for r in _finite_pressure_rows(rows, variant)]


def _observation_rows(rows):
    """Mirrors _finite_pressure_rows's own full-history validate() first,
    for the same reason: a direct caller must not have a malformed row
    elsewhere in `rows` silently skipped just because it is not an
    'observations' row."""
    validate(rows)
    return [dict(r) for r in rows if r['variant'] == 'observations'
            and r['quantity'] == 'pore_pressure' and r['location_id'] in SENSORS]


def _require_all_sensors(result, what):
    """compare() alone only requires the two sides' keys to agree, so a
    sensor missing from BOTH sides would otherwise pass silently on the
    remaining subset; both the clipped objective and the raw diagnostic
    below need this same explicit completeness check."""
    present = {d['location_id'] for d in result['by_location']}
    missing = sorted(set(SENSORS) - present)
    if missing:
        raise ValueError(f'{what} is missing sensor(s) {missing}; need all of {SENSORS}.')


def archived_pressure_objective(history_rows, model_variant, through_h):
    """Pooled pressure RMSE (kPa) between an archived model variant (clipped
    to >=0 pore pressure over P2-P5) and the archived 'observations'
    variant, through_h inclusive. Exact (sensor, time)-key matching via
    validation.reference_history.compare -- no interpolation or regridding,
    because an already-completed archived history shares the observations'
    own time grid. Also carries compare()'s signed `bias` per sensor/
    pooled, reported separately from the (unsigned) RMSE used as the loss
    term -- not a claim that either floor is itself a physical sensor law.
    See signed_pressure_diagnostic for the UNCLIPPED counterpart -- a
    diagnostic only, never a substitute for this loss term."""
    through_h = _validate_through_h(through_h)
    model_rows = _clipped_pressure_rows(history_rows, model_variant)
    obs_rows = _observation_rows(history_rows)
    result = compare(model_rows, obs_rows, model_variant, 'observations', through_h=through_h)
    _require_all_sensors(result, 'Archived pressure objective')
    return result


def signed_pressure_diagnostic(history_rows, model_variant, through_h):
    """Diagnostic ONLY -- never used as, or substitutable for, the loss term
    archived_pressure_objective returns. The SAME exact (sensor, time)-keyed
    comparison, but on the ORIGINAL signed model pressure with no
    positive-part clip, so a negative modeled pressure shows up as a large
    signed error instead of being floored to near-zero and hidden (e.g. the
    real xu2022_a1_rainfall full_raw/26h history: clipped source RMSE
    0.88 kPa, raw signed RMSE 12.9 kPa -- the clip is doing real work, not
    reported here as a claim about which is a 'truer' physical value;
    calibrate_A1.py's own score() clips, and archived_pressure_objective,
    not this function, is what reproduces that loss)."""
    through_h = _validate_through_h(through_h)
    model_rows = _finite_pressure_rows(history_rows, model_variant)
    obs_rows = _observation_rows(history_rows)
    result = compare(model_rows, obs_rows, model_variant, 'observations', through_h=through_h)
    _require_all_sensors(result, 'Signed pressure diagnostic')
    return result


class SolverFailure(Exception):
    """A backend raises this when a candidate's forward evaluation could not
    complete; evaluate_candidate converts it to status='failed' with
    SOLVER_FAILURE_LOSS. Any OTHER exception (bad config, unit mismatch,
    a provenance/contract violation) is deliberately left to propagate
    uncaught -- those are not 'the solver failed to converge' and must
    never be scored as if they were."""


def check_candidate_matches_bound_parameters(parameters, backend):
    """Pure comparison (no I/O, no scoring): do these ALREADY-DECODED
    parameters match `backend`'s own bound snapshot, to within the same
    ULP policy `parameters_match` always uses? Raises the backend's
    standard mismatch message. Extracted from ArchivedHistoryBackend.
    evaluate's own first check (confirmed behavior-preserving by its own
    unchanged test suite) so it is the ONE implementation, reused by
    `evaluate` itself and by the pure candidate_u-level preflight below --
    never duplicated, per Codex's 330 review."""
    if not parameters_match(parameters, backend.bound_parameters):
        raise ValueError(
            f"Candidate parameters do not match this archived run's bound snapshot "
            f"({backend.variant!r} <- params_A1.json[{backend.snapshot_key!r}]) to within "
            f'{MAX_PARAMETER_ULPS} ULPs; this backend is a fixed parameter-audit fixture, '
            'not a candidate-specific solve.')


def check_candidate_u_matches_bound_parameters(candidate_u, backend):
    """Pure, full preflight from a raw candidate_u (what a catalog entry
    actually stores): decode_parameters then check_candidate_matches_bound_
    parameters. No backend.evaluate, no objective/RMSE, no bootstrap -- the
    only I/O involved is whatever constructing `backend` already did.
    Catches a registered candidate that does not genuinely match this
    archived run's bound parameters BEFORE any job could be queued, whether
    or not the catalog entry also declares an (optional) parameter_
    provenance/candidate_parameters -- per Codex's 330 review, that
    declaration-gated check (check_declared_provenance) supplements this
    one, and cannot replace it: a candidate_u with no declaration at all
    was previously unchecked against the archive it claims to belong to."""
    decoded = decode_parameters(candidate_u)
    check_candidate_matches_bound_parameters(decoded, backend)
    return decoded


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
        self.snapshot_path = snapshot_path
        self.snapshot_hash = expected_hash
        self.snapshot_key = snapshot_key
        self.rows = read_history(self.run_dir / 'history.csv')

    def evaluate(self, parameters, through_h):
        _validate_parameters_shape(parameters)
        check_candidate_matches_bound_parameters(parameters, self)
        through_h = _validate_through_h(through_h)
        detail = archived_pressure_objective(self.rows, self.variant, through_h)
        raw_diagnostic = signed_pressure_diagnostic(self.rows, self.variant, through_h)
        rmse = detail['pooled']['pore_pressure']['rmse']
        if not (math.isfinite(rmse) and rmse >= 0):
            raise ValueError(f'Backend produced a non-finite or negative RMSE: {rmse!r}.')
        return dict(status='ok', pooled_rmse_kPa=rmse, detail=detail,
                    raw_signed_pressure_diagnostic=raw_diagnostic)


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
                loss=loss_term + penalty, detail=outcome.get('detail'),
                raw_signed_pressure_diagnostic=outcome.get('raw_signed_pressure_diagnostic'))


def check_declared_provenance(config, backend):
    """config may OPTIONALLY declare parameter_provenance (what it believes
    the bound snapshot is: source_file/sha256/variant) and/or
    candidate_parameters (what it believes candidate_u decodes to). Neither
    is required, but if either is present it is verified against the
    backend's ACTUAL binding / the ACTUAL decode of candidate_u, rather than
    read and silently ignored -- found in Progress/301's review: a declared
    parameter_provenance with an all-zero hash and the wrong variant, and a
    declared candidate_parameters with Ks=99, both passed through
    unexamined.

    Public (per Codex's 328 review, mirroring why validate_config was made
    public for 325): needs only an already-constructed ArchivedHistoryBackend
    (cheap local I/O -- manifest/history/snapshot reads and hashes, never a
    solve or score), so backend.archived_catalog's resolve_entry can run it
    as a preflight too, catching a declared-but-wrong provenance before any
    job is queued, not only when a stage actually executes."""
    provenance = config.get('parameter_provenance')
    if provenance is not None:
        unsupported = sorted(set(provenance) - _SUPPORTED_PROVENANCE_KEYS)
        if unsupported:
            raise ValueError(f'parameter_provenance declares unsupported field(s) {unsupported}; '
                              f'only {sorted(_SUPPORTED_PROVENANCE_KEYS)} can be verified.')
        actual = dict(source_file='params_A1.json', sha256=backend.snapshot_hash, variant=backend.snapshot_key)
        for key, actual_value in actual.items():
            if key in provenance and provenance[key] != actual_value:
                raise ValueError(
                    f"Declared parameter_provenance[{key!r}]={provenance[key]!r} does not match "
                    f'the actual bound snapshot {key}={actual_value!r}.')
    declared_candidate = config.get('candidate_parameters')
    if declared_candidate is not None:
        _validate_parameters_shape(declared_candidate)
        actual_candidate = decode_parameters(config['candidate_u'])
        if not parameters_match(declared_candidate, actual_candidate):
            raise ValueError('Declared candidate_parameters does not match what candidate_u actually '
                              'decodes to; refusing to silently carry contradictory provenance.')


def run_task(config):
    """config: case_id, run (completed history folder), model_variant,
    through_h_inclusive, candidate_u, and optionally parameter_provenance/
    candidate_parameters (see check_declared_provenance). Always uses
    ArchivedHistoryBackend -- a fixed parameter-audit against an existing
    completed history, never a new solve. Returns the same explicit report
    evaluate_candidate does, plus source-hash/case-id provenance, the
    actual parameter_snapshot that was bound (path/sha256/variant -- always
    exported, whether or not the config declared one), and an explicit
    `mode` label."""
    backend = ArchivedHistoryBackend(config['run'], config['model_variant'], config.get('case_id', A1_CASE))
    check_declared_provenance(config, backend)
    report = evaluate_candidate(config['candidate_u'], backend, config['through_h_inclusive'])
    report['mode'] = 'archived_history_audit_not_candidate_simulation'
    report['case_id'] = backend.case_id
    report['run'] = str(backend.run_dir)
    report['model_variant'] = config['model_variant']
    report['history_sha256'] = backend.manifest['history_sha256']
    report['parameter_snapshot'] = dict(source_file='params_A1.json', path=str(backend.snapshot_path),
                                         sha256=backend.snapshot_hash, variant=backend.snapshot_key)
    return report


def _assert_disjoint_from_config(output, config_path):
    """Mirrors external_cases.new_output's own output/source disjointness
    check (and case_report.py's own local second-source copy of it) for a
    SECOND declared input path new_output does not know about: the
    --config file itself. `output` must already be resolved; this resolves
    `config_path`."""
    config_path = Path(config_path).resolve()
    if output == config_path or config_path in output.parents or output in config_path.parents:
        raise ValueError('Output directory and --config file must be disjoint.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--config', required=True, help='JSON task config (see run_task docstring).')
    parser.add_argument('--output', required=True, help='Output directory; must not already exist, '
                         'and must be disjoint from both the run folder named in --config and the '
                         '--config file itself.')
    args = parser.parse_args(argv)
    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text())
    try:
        report = run_task(config)
        run_dir = Path(config['run']).resolve()  # new_output only resolves `output`, not `source`
        resolved_output = Path(args.output).resolve()
        _assert_disjoint_from_config(resolved_output, config_path)
        output = new_output(args.output, source=run_dir)
        write_json(output / 'report.json', report)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
