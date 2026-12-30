"""Source-compatible A1 Eq. 7 factor-of-safety source evaluation protocol.

Reproduces, in this project's own architecture, the factor-of-safety
statistical family that the delivered
Milad_delivery_2026-12-20/code_packages/A1_validated_code/A1_validated_code/
validate.py computes from Eq. 7 of Xu, Ueda & Uzuoka (2022, Landslides
19:119-136):

    FS = FS0 * (1 - u4/(gamma*hs4)/2)      # A1: P1 not available (CFG['p1']=False)
    FS0 = mean(measured FS[T < 8h])
    gamma, hs4 = 16.17 kN/m3, 1.07 m       # literal constants in validate.py

and its own fstat(v, ref, window) comparison, a DIFFERENT and simpler
family from a1_hydrology_protocol.py's stat() (no bootstrap, no
NRMSE-vs-peak, no NSE/KGE):

    e = v[window] - ref[window]
    n, rmse, bias, mae, max_abs = ...
    max_rel = 100 * max(|e| / ref[window])   # the ACTUAL pass/fail criterion, <=15%
    r2 = corr(ref, v)**2 (undefined if either side has zero variance)

Scoped to location 'slope', quantity 'factor_of_safety', against the
ALREADY-COMPLETED, hash-verified archived A1 history -- the SAME archive
a1_hydrology_protocol.py uses for pressure. That archive already carries
factor_of_safety/slope observations/full/split/fine variants (the
ORIGINAL validate.py run's own Eq. 7 output, verified bit-for-bit equal to
recomputing Eq. 7 from the archived pore_pressure/P4 full/split variants
-- worst diff 0.0 -- so they are reused here via reference_history
.compare, never recomputed); only 'check_measured_0_26' (Eq. 7 applied to
the MEASURED pressure, not a model) and fs_depth_fit require this module
to apply Eq. 7 itself.

Independently verified against the ORIGINAL validate.py run's own
stats.json (Milad_delivery_2026-12-20/.../A1_validated_code/
reference_results/stats.json -- the actual author output, read for
verification only, never as a runtime input of this module) in
tests/test_a1_fs_protocol.py: every field of fs/fs_at_failure/
fs_depth_fit this module reproduces matches that file bit-for-bit
(excluding paper_analytical_0_26, out of scope -- see below).

Scope
-----
Built: fs0 derivation from the archived measured-FS observations; Eq. 7
FS-from-measured-pressure reconstruction (A1's P1-unavailable branch
only); fstat (n/rmse/bias/mae/max_abs/max_rel/r2/passed, pass <=15% max
relative error); the four source comparisons (check_measured_0_26,
fit_0_26, cal_0_20, blind_20_26); fs_at_failure (FS values at t=23.1h,
linearly interpolated); fs_depth_fit (least-squares hs4 re-fit
diagnostic, A1's P1-unavailable branch); a source quarter-hour-grid
registration check (mirrors a1_hydrology_protocol.py's own, applied here
to factor_of_safety/slope and pore_pressure/P4); a JSON-config-driven CLI
reusing case_report.load_run, writing report.json, an effective_config
.json, a CSV table, a markdown summary, an inspectable FS/period view
PNG, and methodological limits carried as data.

Built, as an optional extra, never required: paper_analytical_0_26,
validate.py's own res['fs']['paper_analytical_0_26'] =
fstat(ana, paper, (T<=26)&(T>=3.4)), where `ana` is the delivered
Fig15_A1_analytical.csv (29 points, a published analytical FS curve)
linearly interpolated (np.interp's own constant-endpoint-hold
extrapolation) onto this archive's own quarter-hour grid, and `paper` is
the SAME measured/observations FS series every other period here
compares against. This is a check on the relationship between two
pieces of already-published reference data, never a model evaluation --
computed only when an explicit `analytical_csv` path is supplied (to
run_task's config / source_fs_protocol), never fabricated when absent,
and kept as a separate top-level report key, never inside
PERIOD_ORDER/by_period/periods, so every existing period, the
cross-check loop, the CSV table, and a1_archived_workflow.py's own
strict by_period key-set check are all unaffected whether or not it is
configured. Independently verified against the ORIGINAL validate.py
run's own stats.json (same oracle file as every other period) in
tests/test_a1_fs_protocol.py.

Hash identity (Codex's A37/362 review, reproduced directly before
fixing): calling this module directly (run_task/source_fs_protocol/
paper_analytical_statistics), as opposed to through
backend.archived_catalog's own resolve_entry (which independently
hash-verifies a registered supplemental_reference before ever setting
analytical_csv in its resolved config), a config carrying a bare
`analytical_csv` path plus an `analytical_csv_expected_sha256` that
does NOT match the file's real bytes was previously scored anyway --
the expected-hash field was accepted but silently never read back out
of config, let alone compared against anything. Reproduced directly:
run_task(dict(run=..., analytical_csv=<real file>,
analytical_csv_expected_sha256='0'*64)) returned a normal report
scored against the real file's own (different) hash. Fixed: when
`analytical_csv_expected_sha256` is given, `_load_analytical_csv`/
`read_analytical_curve` now verify it BEFORE any interpolation or
scoring, raising ValueError on a mismatch -- the same behavior
archived_catalog's own resolve_entry already had internally, now also
enforced by this module's own public interface so no caller, catalog
or direct/CLI, can bypass it. A caller wanting the FULL scientific-
identity descriptor (schema/purpose/case_id/units, not just a bare
hash) can instead pass `supplemental_reference` (the same shape
backend.archived_catalog's own entries already use, reusing
validation.analytical_reference.load_reference/
validate_reference_descriptor -- no second parser); the already-
verified curve this returns is scored directly from its own captured
bytes, never by reopening the path unverified a second time.
`analytical_csv` alone (no hash, no descriptor) remains the original,
explicitly-unverified legacy diagnostic path, unchanged. Supplying
BOTH `analytical_csv`/`analytical_csv_expected_sha256` AND
`supplemental_reference` together is rejected outright, never silently
resolved by precedence.

Not built (future work, not authorized here): the A2 case's P1 branch
(CFG['p1']=True path -- this A1 archive has no P1 series at all, by
design, matching validate.py's own CFG['A1']['p1']=False); any new
forward solve, GeoStudio-derived slip-depth recalculation, or promotion
into the native/global pipeline or app/engine pin.
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from validation.analytical_reference import load_reference
from validation.case_report import load_run
from validation.external_cases import A1_CASE, new_output
from validation.reference_history import compare, validate, write_json

SCHEMA = 'ohq-slope.a1-fs-protocol.v1'
LOCATION = 'slope'
QUANTITY = 'factor_of_safety'
PRESSURE_QUANTITY = 'pore_pressure'
PRESSURE_SENSOR = 'P4'  # A1: CFG['p1'] = False; only P4 feeds Eq. 7 (no P1 in this archive at all)
OBSERVATION_VARIANT = 'observations'
FIT_VARIANT = 'full'
CAL_HELD_OUT_VARIANT = 'split'
FINE_VARIANT = 'fine'

# Eq. 7 constants, literal in validate.py: GAM, HS1, HS4 = 16.17, 0.61, 1.07.
# HS1_M is unused by fs_from_pressure (A1 has no P1 series) but is still
# reported in fs_depth_fit's output as 'geometry_hs_P1', exactly as the
# source script's own res['fs_depth_fit'] does.
GAMMA_KN_M3 = 16.17
HS1_M = 0.61
HS4_M = 1.07

FS0_WINDOW_THROUGH_H = 8.0  # fs0 = mean(measured FS[T < 8h]) -- strict less-than
FS_FAILURE_TIME_H = 23.1  # validate.py's CFG['A1']['t_fail']
MAX_REL_PASS_PCT = 15.0

PERIODS = {
    'check_measured_0_26': dict(after_h=None, through_h=26.0),
    'fit_0_26': dict(after_h=None, through_h=26.0),
    'cal_0_20': dict(after_h=None, through_h=20.0),
    'blind_20_26': dict(after_h=20.0, through_h=26.0),
}
PERIOD_ORDER = ('check_measured_0_26', 'fit_0_26', 'cal_0_20', 'blind_20_26')
# paper_analytical_0_26 is deliberately NOT a period here: it compares two
# pieces of published reference data (never this project's own candidate
# series), so it has no archived FS variant to cross-check against and no
# place in PERIOD_ORDER/by_period -- see paper_analytical_statistics.
PAPER_ANALYTICAL_LABEL = 'paper_analytical_0_26'
PAPER_ANALYTICAL_AFTER_H = 3.4  # validate.py's own (T>=3.4) -- inclusive, applied literally on time values
PAPER_ANALYTICAL_THROUGH_H = 26.0  # validate.py's own (T<=26) -- inclusive
# Which archived FS variant backs each period's own candidate series.
# check_measured_0_26 has no stored variant -- its candidate is this
# module's own Eq. 7 reconstruction from measured pressure (see
# fs_period_statistics), cross-checked only by the oracle test, since
# reference_history.compare has nothing stored to compare it against.
_CROSS_CHECK_VARIANT = {'fit_0_26': FIT_VARIANT, 'cal_0_20': CAL_HELD_OUT_VARIANT, 'blind_20_26': CAL_HELD_OUT_VARIANT}

# The source's own quarter-hour time grid (see a1_hydrology_protocol.py's
# identical constant/rationale): common.py's `T = np.arange(0, 26.01, 0.25)`,
# 105 points 0..26h inclusive, reproduced as a plain formula.
_QUARTER_HOUR_GRID = tuple(round(i*0.25, 10) for i in range(105))
assert len(_QUARTER_HOUR_GRID) == 105 and _QUARTER_HOUR_GRID[0] == 0.0 and _QUARTER_HOUR_GRID[-1] == 26.0

METHODOLOGICAL_LIMITS = (
    "Eq. 7's slip depth (hs4=1.07 m) and unit weight (16.17 kN/m3) are literal constants from "
    'the source script, not independently re-derived from geometry here; fs_depth_fit is a '
    'diagnostic LEAST-SQUARES re-fit against the measured pressure for comparison, not a '
    'replacement for the literal constants used in fit_0_26/cal_0_20/blind_20_26.',
    "P1 pressure is not part of this A1 archive (validate.py's own CFG['A1']['p1']=False); "
    'Eq. 7 is applied here using P4 pressure alone, exactly as the source script does for A1.',
    'check_measured_0_26 compares Eq. 7 applied to MEASURED pressure against the measured FS '
    'curve -- a check on the formula/constants themselves, not a model evaluation.',
    'blind_20_26 evaluates the 0-20h-calibrated model only on (20,26]h -- a genuine held-out '
    'window, but still against the same single archived realization, not independent field data.',
    'paper_analytical_0_26 (computed only when analytical_csv is configured) compares two pieces '
    "of already-published reference data against each other -- Xu et al.'s own analytical FS curve "
    'vs. their own measured FS curve -- never this project\'s own candidate series, and never a '
    'model evaluation; when analytical_csv is omitted it is explicitly recorded as unavailable '
    '(with a reason), never fabricated.',
)


def _in_window(time_h, after_h, through_h):
    return (after_h is None or time_h > after_h) and (through_h is None or time_h <= through_h)


def _fs_rows(rows, variant):
    return [r for r in rows if r['variant'] == variant and r['quantity'] == QUANTITY and r['location_id'] == LOCATION]


def _pressure_rows(rows, variant):
    return [r for r in rows if r['variant'] == variant and r['quantity'] == PRESSURE_QUANTITY
            and r['location_id'] == PRESSURE_SENSOR]


def _series(rows, quantity, location, variant, after_h=None, through_h=None):
    return sorted((r['time_h'], r['value']) for r in rows
                  if r['variant'] == variant and r['quantity'] == quantity and r['location_id'] == location
                  and _in_window(r['time_h'], after_h, through_h))


def _assert_registered_grid(rows, quantity, location, variant):
    """Mirrors a1_hydrology_protocol.py's own grid-registration guard
    (Codex's A13): checks the ACTUAL registered times against the source's
    own quarter-hour grid exactly, not a regridded/fabricated substitute."""
    actual = tuple(t for t, _ in _series(rows, quantity, location, variant))
    if actual != _QUARTER_HOUR_GRID:
        actual_set = set(actual)
        missing = sorted(set(_QUARTER_HOUR_GRID) - actual_set)
        extra = sorted(actual_set - set(_QUARTER_HOUR_GRID))
        raise ValueError(f"{location}/{quantity}/{variant}: registered times are not exactly the source's own "
                          f"quarter-hour grid ({len(_QUARTER_HOUR_GRID)} points, 0..26h); {len(actual)} present, "
                          f"missing={missing[:5]}{'...' if len(missing) > 5 else ''}, "
                          f"unexpected={extra[:5]}{'...' if len(extra) > 5 else ''}.")


def _windowed_matched(ref_series, val_series, after_h, through_h, label):
    """Exactly matched (measured, candidate) numpy arrays over one window,
    via plain time-key matching -- no interpolation/regridding."""
    ref_w = {t: v for t, v in ref_series.items() if _in_window(t, after_h, through_h)}
    val_w = {t: v for t, v in val_series.items() if _in_window(t, after_h, through_h)}
    if not ref_w or set(ref_w) != set(val_w):
        raise ValueError(f'{label}: measured/candidate time keys differ or are empty in the requested window.')
    times = sorted(ref_w)
    return np.array([ref_w[t] for t in times]), np.array([val_w[t] for t in times])


def compute_fs0(history_rows):
    """fs0 = mean(measured FS[T < 8h]) -- validate.py's own `paper[T<8].mean()`."""
    paper = dict(_series(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT))
    early = [v for t, v in paper.items() if t < FS0_WINDOW_THROUGH_H]
    if not early:
        raise ValueError('No measured FS samples with t < 8h; cannot derive fs0.')
    fs0 = float(np.mean(early))
    if not math.isfinite(fs0) or fs0 <= 0:
        raise ValueError(f'fs0 must be finite and positive for Eq. 7 normalization (used as both a '
                          f'multiplicative prefactor and a depth-fit denominator); got {fs0!r}.')
    return fs0


def fs_from_pressure(p4_values, fs0):
    """Eq. 7, A1's P1-unavailable branch: FS = fs0*(1 - u4/(gamma*hs4)/2).
    Unguarded division, exactly mirroring validate.py's own unconditional
    arithmetic: GAMMA_KN_M3*HS4_M is a fixed positive literal, never zero."""
    return fs0*(1.0 - (np.asarray(p4_values, dtype=float)/(GAMMA_KN_M3*HS4_M))/2.0)


def _correlation(ref, val):
    """r is NaN (with a reason) when either side has zero variance -- the
    same gate validate.py's own fstat uses for its r2."""
    ref_std, val_std = ref.std(), val.std()
    if ref_std > 0 and val_std > 0:
        return float(np.corrcoef(ref, val)[0, 1]), None
    zero = [name for name, std in (('measured', ref_std), ('candidate', val_std)) if std == 0]
    return float('nan'), f"zero variance in the {' and '.join(zero)} series"


def fstat(val, ref):
    """validate.py's own fstat(v, ref, s), already windowed by the caller.
    max_rel (pointwise, 100*max(|e|/ref)) is the ACTUAL pass criterion, not
    NRMSE-vs-whole-record-peak -- a1_hydrology_protocol.py's pressure
    stat() is a different and unrelated family. Division by `ref` exactly
    mirrors the source's own unconditional arithmetic for a VALID (strictly
    positive) reference FS series -- real archived FS stays well above
    zero throughout (~1.1-1.6), so this never degenerates in practice.
    Codex's 306 review: dividing by a nonpositive reference silently flips
    the error fraction's sign, so e.g. fstat(ones(3), -ones(3)) would
    otherwise report max_rel=-200% and a fabricated passed=True. A
    nonpositive value anywhere in the reference window makes max_rel/passed
    explicitly undefined (null + reason) instead -- never abs(ref), an
    epsilon, or any other silent denominator change."""
    e = val - ref
    r, r_reason = _correlation(ref, val)
    r2 = float(r**2) if math.isfinite(r) else None
    if np.any(ref <= 0):
        max_rel, max_rel_reason, passed = None, 'reference FS has a nonpositive value in this window; the percentage-error criterion is undefined.', None
    else:
        max_rel = float(100.0*np.max(np.abs(e)/ref))
        max_rel_reason, passed = None, bool(max_rel <= MAX_REL_PASS_PCT)
    return dict(n=len(ref), rmse=float(np.sqrt(np.mean(e**2))), bias=float(e.mean()), mae=float(np.abs(e).mean()),
                max_abs=float(np.abs(e).max()), max_rel_pct=max_rel, max_rel_undefined_reason=max_rel_reason,
                r2=r2, r2_undefined_reason=r_reason, passed=passed)


def fs_period_statistics(history_rows):
    """The four source comparisons (check_measured_0_26, fit_0_26,
    cal_0_20, blind_20_26). fit_0_26/cal_0_20/blind_20_26 are cross-
    checked against reference_history.compare on the archived FS variants
    directly; check_measured_0_26 has no stored variant to cross-check
    against (it is this module's own Eq. 7 reconstruction), so it is
    verified only by the oracle test against the original author's
    stats.json."""
    validate(history_rows)
    for variant in (OBSERVATION_VARIANT, FIT_VARIANT, CAL_HELD_OUT_VARIANT, FINE_VARIANT):
        _assert_registered_grid(history_rows, QUANTITY, LOCATION, variant)
    for variant in (OBSERVATION_VARIANT, FIT_VARIANT, CAL_HELD_OUT_VARIANT):
        _assert_registered_grid(history_rows, PRESSURE_QUANTITY, PRESSURE_SENSOR, variant)

    fs0 = compute_fs0(history_rows)
    paper_series = dict(_series(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT))
    full_series = dict(_series(history_rows, QUANTITY, LOCATION, FIT_VARIANT))
    split_series = dict(_series(history_rows, QUANTITY, LOCATION, CAL_HELD_OUT_VARIANT))
    p4_obs_series = dict(_series(history_rows, PRESSURE_QUANTITY, PRESSURE_SENSOR, OBSERVATION_VARIANT))
    measured_recon_series = {t: float(fs_from_pressure(v, fs0)) for t, v in p4_obs_series.items()}
    candidate_series = dict(check_measured_0_26=measured_recon_series, fit_0_26=full_series,
                             cal_0_20=split_series, blind_20_26=split_series)

    periods_out = {}
    for period in PERIOD_ORDER:
        spec = PERIODS[period]
        ref, val = _windowed_matched(paper_series, candidate_series[period], spec['after_h'], spec['through_h'], period)
        periods_out[period] = fstat(val, ref)

    for period, variant in _CROSS_CHECK_VARIANT.items():
        spec = PERIODS[period]
        result = compare(_fs_rows(history_rows, variant), _fs_rows(history_rows, OBSERVATION_VARIANT),
                          variant, OBSERVATION_VARIANT, after_h=spec['after_h'], through_h=spec['through_h'])
        entry = next(e for e in result['by_location'] if e['location_id'] == LOCATION)
        stat_out = periods_out[period]
        if (stat_out['n'] != entry['n'] or abs(stat_out['bias']-entry['bias']) > 1e-9
                or abs(stat_out['rmse']-entry['rmse']) > 1e-9 or abs(stat_out['max_abs']-entry['max_absolute']) > 1e-9):
            raise ValueError(f'{period}: internal n/bias/rmse/max_abs disagree with reference_history.compare.')

    return fs0, periods_out


def _load_analytical_csv(path, expected_sha256=None):
    """Reads a two-column (time_h, FS) CSV -- the shape of the delivered
    Fig15_A1_analytical.csv (29 points) -- in FILE order, never silently
    re-sorted: strictly increasing, unique, finite times/values and >=2
    rows are enforced (Codex 342's own validation spec for this loader),
    so a malformed or corrupted supplemental file is rejected outright
    rather than silently reordered or coerced. Returns (times, values,
    sha256). expected_sha256, when given, is verified against the
    actual bytes BEFORE parsing (Codex's A37/362 review: previously
    accepted by callers but never actually checked here -- see the
    module docstring); raises ValueError on a mismatch, never scores
    the wrong file."""
    from validation.analytical_reference import read_analytical_curve
    curve = read_analytical_curve(path, expected_sha256)
    return np.asarray(curve.times_h), np.asarray(curve.fs), curve.source_sha256


def paper_analytical_statistics(history_rows, analytical_csv=None, analytical_csv_expected_sha256=None,
                                 curve=None, supplemental_reference=None):
    """validate.py's own res['fs']['paper_analytical_0_26'] =
    fstat(ana, paper, (T<=26)&(T>=3.4)): `ana` is the delivered
    Fig15_A1_analytical.csv (a published analytical FS curve) linearly
    interpolated (np.interp's own constant-endpoint-hold extrapolation,
    unchanged) onto this archive's own quarter-hour grid; `paper` is the
    SAME measured/observations FS series check_measured_0_26 etc. compare
    against. A check on the relationship between two pieces of already-
    published reference data, never this project's own candidate series.
    The window is applied literally on time values (not via
    _in_window's after_h/through_h semantics) to match the source's own
    inclusive '>=3.4' boundary exactly, with no reliance on how that
    would translate onto this particular discrete grid.

    Exactly one data source: `curve` (an already hash-verified
    AnalyticalCurve, e.g. from validation.analytical_reference.
    load_reference -- scores those exact captured bytes, never
    reopening the path a second time unverified) or `analytical_csv` (a
    bare path, the original unverified-legacy diagnostic, optionally
    pinned via analytical_csv_expected_sha256, verified BEFORE scoring
    -- Codex's A37/362 review). `supplemental_reference`, when given
    instead of a pre-loaded `curve`, is the full descriptor (reused by
    load_reference) and is recorded on the result for provenance, but
    callers normally pass an already-loaded `curve` instead (see
    source_fs_protocol) so the hash check happens exactly once."""
    if sum(x is not None for x in (curve, analytical_csv)) != 1:
        raise ValueError(f'{PAPER_ANALYTICAL_LABEL}: supply exactly one of curve or analytical_csv.')
    _assert_registered_grid(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT)
    paper_series = dict(_series(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT))
    if curve is not None:
        if analytical_csv_expected_sha256 is not None:
            raise ValueError(f'{PAPER_ANALYTICAL_LABEL}: analytical_csv_expected_sha256 is not used with curve '
                              f'-- curve is already hash-verified by its own loader.')
        src_times, src_values, source_sha256 = np.asarray(curve.times_h), np.asarray(curve.fs), curve.source_sha256
        source_path = curve.source_path
    else:
        src_times, src_values, source_sha256 = _load_analytical_csv(analytical_csv, analytical_csv_expected_sha256)
        source_path = str(Path(analytical_csv).resolve())
    grid_times = sorted(paper_series)
    analytical_on_grid = {t: float(np.interp(t, src_times, src_values)) for t in grid_times}
    windowed = [t for t in grid_times if PAPER_ANALYTICAL_AFTER_H <= t <= PAPER_ANALYTICAL_THROUGH_H]
    if not windowed:
        raise ValueError(f'{PAPER_ANALYTICAL_LABEL}: no grid points in the '
                          f'[{PAPER_ANALYTICAL_AFTER_H}, {PAPER_ANALYTICAL_THROUGH_H}]h window.')
    ref = np.array([paper_series[t] for t in windowed])
    val = np.array([analytical_on_grid[t] for t in windowed])
    stats = fstat(val, ref)
    return dict(stats, label=PAPER_ANALYTICAL_LABEL, after_h_inclusive=PAPER_ANALYTICAL_AFTER_H,
                through_h_inclusive=PAPER_ANALYTICAL_THROUGH_H, source_path=source_path,
                source_sha256=source_sha256, source_points=len(src_times),
                source_time_range_h=[float(src_times[0]), float(src_times[-1])],
                max_source_gap_h=float(np.diff(src_times).max()),
                scored_time_range_h=[windowed[0], windowed[-1]],
                interpolation_operator='numpy.interp linear interpolation with constant endpoint hold',
                held_endpoint_scored_times_h=[t for t in windowed if t < src_times[0] or t > src_times[-1]],
                scored_curve=[dict(time_h=t, fs=float(value)) for t, value in zip(windowed, val)],
                supplemental_reference=supplemental_reference)


def fs_at_failure(history_rows, fs0):
    """FS values at t=23.1h (validate.py's CFG['A1']['t_fail']), linearly
    interpolated onto the measured/full/split series -- validate.py's own
    `np.interp(CFG['t_fail'], T, ...)`."""
    paper_series = dict(_series(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT))
    full_series = dict(_series(history_rows, QUANTITY, LOCATION, FIT_VARIANT))
    split_series = dict(_series(history_rows, QUANTITY, LOCATION, CAL_HELD_OUT_VARIANT))
    times = sorted(paper_series)
    t_arr = np.array(times)
    paper_arr = np.array([paper_series[t] for t in times])
    full_arr = np.array([full_series[t] for t in times])
    split_arr = np.array([split_series[t] for t in times])
    return dict(t=FS_FAILURE_TIME_H, paper=float(np.interp(FS_FAILURE_TIME_H, t_arr, paper_arr)),
                fit=float(np.interp(FS_FAILURE_TIME_H, t_arr, full_arr)),
                blind_model=float(np.interp(FS_FAILURE_TIME_H, t_arr, split_arr)),
                fs0=fs0, min_paper=float(paper_arr.min()), min_fit=float(full_arr.min()))


def _undefined_depth_fit(reason):
    return dict(hs_P1=None, hs_P4=None, rmse_with_fitted_depths=None,
                geometry_hs_P1=HS1_M, geometry_hs_P4=HS4_M, depth_fit_undefined_reason=reason)


def fs_depth_fit(history_rows, fs0):
    """Least-squares hs4 re-fit against the MEASURED pressure and FS (a
    diagnostic of the unpublished depths, not a model evaluation), A1's
    P1-unavailable branch: (fs0-FS)/fs0*2 = u4*b/gamma, b=1/hs4. Codex's
    306 review: an all-zero measured-pressure record (zero regressor norm)
    previously produced hs_P4=NaN/rmse=NaN by silent division; this is now
    explicit null + reason instead, never NaN/Infinity in a successful
    report -- never a changed material constant, denominator epsilon or
    solver tolerance."""
    paper_series = dict(_series(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT))
    p4_obs_series = dict(_series(history_rows, PRESSURE_QUANTITY, PRESSURE_SENSOR, OBSERVATION_VARIANT))
    if not paper_series or set(paper_series) != set(p4_obs_series):
        raise ValueError('fs_depth_fit: measured FS and measured P4 pressure time keys differ or are empty.')
    times = sorted(paper_series)
    paper = np.array([paper_series[t] for t in times])
    p4 = np.array([p4_obs_series[t] for t in times])
    x = p4/GAMMA_KN_M3
    norm = float(np.sum(x**2))
    if not math.isfinite(norm) or norm <= 0:
        return _undefined_depth_fit('measured P4 pressure is identically zero (or non-finite) over the whole '
                                     'record; the depth-fit regressor has zero norm.')
    yv = 2.0*(fs0 - paper)/fs0
    co = float((x @ yv)/norm)
    if not math.isfinite(co) or co == 0:
        return _undefined_depth_fit('fitted coefficient is zero or non-finite; hs4 = 1/coefficient is undefined.')
    hs_p4 = 1.0/co
    fitted = fs0*(1.0 - (x*co)/2.0)
    rmse = float(np.sqrt(np.mean((fitted - paper)**2)))
    if not math.isfinite(hs_p4) or not math.isfinite(rmse):
        return _undefined_depth_fit('fitted depth or RMSE is non-finite.')
    return dict(hs_P1=None, hs_P4=hs_p4, rmse_with_fitted_depths=rmse,
                geometry_hs_P1=HS1_M, geometry_hs_P4=HS4_M, depth_fit_undefined_reason=None)


def check_analytical_identity_shape(analytical_csv, analytical_csv_expected_sha256, supplemental_reference,
                                     label):
    """Enforces one coherent analytical-reference identity form, reused
    by source_fs_protocol/run_task and by a1_archived_workflow.
    validate_config (Codex's A37/362 and, for the two cases below, A40/
    370 reviews -- both reproduced directly before fixing): a full
    descriptor alone (no loose path, no loose pin -- a loose pin
    alongside a valid descriptor was previously silently ignored, never
    checked against anything, despite looking like a second identity
    check); a loose path alone or with its own analytical_csv_expected_
    sha256 (the original, explicitly-unverified-unless-pinned legacy
    form); or nothing at all. A loose analytical_csv_expected_sha256
    with no analytical_csv (previously silently accepted, with the pin
    simply never read back out of config -- Codex's exact '0'*64
    reproduction) is rejected: a pin with no path to verify it against
    is never a case this project fabricates meaning for."""
    if supplemental_reference is not None and (analytical_csv is not None
                                                 or analytical_csv_expected_sha256 is not None):
        raise ValueError(f'{label}: supplemental_reference may not be combined with analytical_csv or '
                          f'analytical_csv_expected_sha256 -- supply exactly one identity form.')
    if analytical_csv_expected_sha256 is not None and analytical_csv is None:
        raise ValueError(f'{label}: analytical_csv_expected_sha256 requires analytical_csv -- a pin with no '
                          f'path to verify it against is never silently accepted.')


def source_fs_protocol(history_rows, analytical_csv=None, analytical_csv_expected_sha256=None,
                        supplemental_reference=None, case_id=None):
    """analytical_csv/supplemental_reference are optional and, when
    given, strictly additive: they add paper_analytical_0_26 (and its
    _unavailable_reason sibling, always None when configured) as
    top-level report keys only -- PERIOD_ORDER/by_period/periods are
    completely unaffected, so every existing caller (including
    a1_archived_workflow.py's own strict by_period key-set check)
    behaves identically with or without it.

    Supply at most one identity form: analytical_csv (a bare path,
    optionally paired with analytical_csv_expected_sha256 -- verified
    BEFORE scoring) or supplemental_reference (the full versioned
    descriptor; requires case_id, reuses validation.analytical_reference.
    load_reference so the hash/schema/purpose/units/case_id are all
    verified together, once, before the already-verified curve is
    scored). Any other combination is rejected outright by
    check_analytical_identity_shape -- mixed/unsupported pin fields must
    never be silently resolved by precedence or silently ignored."""
    check_analytical_identity_shape(analytical_csv, analytical_csv_expected_sha256, supplemental_reference,
                                     'source_fs_protocol')
    fs0, periods_out = fs_period_statistics(history_rows)
    if supplemental_reference is not None:
        if not case_id:
            raise ValueError('source_fs_protocol: case_id is required to verify supplemental_reference.')
        descriptor, curve = load_reference(supplemental_reference, case_id)
        paper_analytical = paper_analytical_statistics(history_rows, curve=curve,
                                                         supplemental_reference=descriptor)
        paper_analytical_unavailable_reason = None
    elif analytical_csv is not None:
        paper_analytical = paper_analytical_statistics(
            history_rows, analytical_csv=analytical_csv,
            analytical_csv_expected_sha256=analytical_csv_expected_sha256)
        paper_analytical_unavailable_reason = None
    else:
        paper_analytical = None
        paper_analytical_unavailable_reason = ('No analytical_csv configured for this run; '
            'paper_analytical_0_26 (a comparison of two pieces of already-published reference data, '
            'not a model evaluation) is omitted, not fabricated.')
    return dict(schema=SCHEMA, location=LOCATION, gamma_kN_m3=GAMMA_KN_M3, geometry_hs4_m=HS4_M,
                geometry_hs1_m=HS1_M, fs0=fs0, max_rel_pass_pct=MAX_REL_PASS_PCT,
                limits=list(METHODOLOGICAL_LIMITS),
                periods=dict(check_measured_0_26=dict(after_h_exclusive=None, through_h_inclusive=26.0),
                             fit_0_26=dict(after_h_exclusive=None, through_h_inclusive=26.0),
                             cal_0_20=dict(after_h_exclusive=None, through_h_inclusive=20.0),
                             blind_20_26=dict(after_h_exclusive=20.0, through_h_inclusive=26.0)),
                by_period=periods_out, fs_at_failure=fs_at_failure(history_rows, fs0),
                fs_depth_fit=fs_depth_fit(history_rows, fs0),
                paper_analytical_0_26=paper_analytical,
                paper_analytical_0_26_unavailable_reason=paper_analytical_unavailable_reason)


def run_task(config):
    """config: run (a completed normalized-history folder), optionally
    case_id (defaults to A1_CASE), and optionally EITHER analytical_csv
    (a path to Fig15_A1_analytical.csv or an equivalent two-column
    time_h,FS file, optionally paired with analytical_csv_expected_
    sha256 -- verified BEFORE scoring, Codex's A37/362 review) OR
    supplemental_reference (the full versioned descriptor; see
    source_fs_protocol). Loads and hash-verifies the run exactly as
    case_report.load_run does (reused, not duplicated)."""
    manifest, rows = load_run(config['run'])
    case_id = config.get('case_id', A1_CASE)
    if manifest['case_id'] != case_id:
        raise ValueError(f"Case id mismatch: task expects {case_id!r}, run has {manifest['case_id']!r}.")
    protocol = source_fs_protocol(rows, analytical_csv=config.get('analytical_csv'),
                                   analytical_csv_expected_sha256=config.get('analytical_csv_expected_sha256'),
                                   supplemental_reference=config.get('supplemental_reference'), case_id=case_id)
    return dict(schema=SCHEMA, mode='archived_history_source_protocol_not_candidate_simulation',
                case_id=case_id, run=str(Path(config['run']).resolve()), run_backend=manifest['backend'],
                history_sha256=manifest['history_sha256'], protocol=protocol)


def _fmt(value, spec='.4g'):
    return 'undefined' if value is None else format(value, spec)


def write_csv_table(output, protocol):
    path = output/'fs_period_statistics.csv'
    fields = ('period', 'n', 'bias', 'mae', 'rmse', 'max_abs', 'max_rel_pct', 'r2', 'passed')
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for period in PERIOD_ORDER:
            s = protocol['by_period'][period]
            writer.writerow(dict(period=period, n=s['n'], bias=s['bias'], mae=s['mae'], rmse=s['rmse'],
                                  max_abs=s['max_abs'], max_rel_pct=s['max_rel_pct'], r2=_fmt(s['r2']),
                                  passed=s['passed']))
        # Appended only when configured (Codex 342 point 3: reuse the
        # existing fs_csv route rather than adding a new one); never a
        # fifth PERIOD_ORDER entry -- by_period's own key-set stays exactly
        # the 4 periods (see a1_archived_workflow's strict check).
        pa = protocol.get('paper_analytical_0_26')
        if pa is not None:
            writer.writerow(dict(period=PAPER_ANALYTICAL_LABEL, n=pa['n'], bias=pa['bias'], mae=pa['mae'],
                                  rmse=pa['rmse'], max_abs=pa['max_abs'], max_rel_pct=pa['max_rel_pct'],
                                  r2=_fmt(pa['r2']), passed=pa['passed']))
    return path


def write_markdown_summary(output, report):
    protocol = report['protocol']
    lines = [f"# A1 Eq. 7 factor-of-safety source evaluation protocol: {report['case_id']}", '',
              'Label: **source-protocol reproduction** of a subset of '
              "validate.py's own fs/fs_at_failure/fs_depth_fit -- not physical validation, not a "
              'new solve.', '',
              f"Run: `{report['run']}` (backend `{report['run_backend']}`, "
              f"history `{report['history_sha256'][:12]}...`)",
              f"fs0={protocol['fs0']:.6g}, gamma={protocol['gamma_kN_m3']} kN/m3, "
              f"hs4={protocol['geometry_hs4_m']} m; max-relative-error pass <= {protocol['max_rel_pass_pct']}%.",
              '', 'FS/period view: `fs_period_view.png`.', '',
              '| period | n | bias | RMSE | max abs | max rel (%) | R2 | passed |',
              '|---|---|---|---|---|---|---|---|']
    for period in PERIOD_ORDER:
        s = protocol['by_period'][period]
        lines.append(f"| {period} | {s['n']} | {_fmt(s['bias'])} | {_fmt(s['rmse'])} | {_fmt(s['max_abs'])} | "
                      f"{_fmt(s['max_rel_pct'])} | {_fmt(s['r2'])} | {s['passed']} |")
    fa = protocol['fs_at_failure']
    lines += ['', f"## FS at failure (t={fa['t']}h)", '',
              f"paper={fa['paper']:.4g}, fit={fa['fit']:.4g}, blind_model={fa['blind_model']:.4g}, "
              f"fs0={fa['fs0']:.4g}, min_paper={fa['min_paper']:.4g}, min_fit={fa['min_fit']:.4g}"]
    fd = protocol['fs_depth_fit']
    lines += ['', '## Depth-fit diagnostic (measured pressure, least-squares)', '',
              f"hs_P4 (fitted)={_fmt(fd['hs_P4'])} m, geometry_hs_P4 (literal)={fd['geometry_hs_P4']} m, "
              f"rmse_with_fitted_depths={_fmt(fd['rmse_with_fitted_depths'])}; "
              f"hs_P1 not applicable (P1 not in this A1 archive; geometry_hs_P1={fd['geometry_hs_P1']} m "
              'reported for reference only).']
    if fd['depth_fit_undefined_reason'] is not None:
        lines.append(f"Depth fit undefined: {fd['depth_fit_undefined_reason']}")
    pa = protocol['paper_analytical_0_26']
    lines += ['', '## Paper analytical reference (Fig. 15 analytical vs. Fig. 15 experimental)', '']
    if pa is None:
        lines.append(f"Not computed: {protocol['paper_analytical_0_26_unavailable_reason']}")
    else:
        lines += [f"Comparison of two pieces of already-published reference data (Xu et al.'s own "
                  f"analytical FS curve vs. their own measured FS curve), window "
                  f"[{pa['after_h_inclusive']}, {pa['through_h_inclusive']}]h, n={pa['n']} -- never "
                  'this project\'s own candidate series or a model evaluation.',
                  f"rmse={_fmt(pa['rmse'])}, bias={_fmt(pa['bias'])}, max_abs={_fmt(pa['max_abs'])}, "
                  f"max_rel={_fmt(pa['max_rel_pct'])}%, r2={_fmt(pa['r2'])}, passed={pa['passed']}.",
                  f"Source: `{pa['source_path']}` ({pa['source_points']} points, "
                  f"sha256 `{pa['source_sha256'][:12]}...`)"
                  + (f", bound to supplemental_reference descriptor (case_id={pa['supplemental_reference']['case_id']!r})."
                     if pa['supplemental_reference'] is not None else '.'),
                  f"Source time range: {pa['source_time_range_h']} h; maximum source gap: "
                  f"{pa['max_source_gap_h']:.6g} h. Operator: {pa['interpolation_operator']}.",
                  f"Scored time range: {pa['scored_time_range_h']} h; endpoint-held scored times: "
                  f"{pa['held_endpoint_scored_times_h']} h."]
    lines += ['', '## Methodological limits', '']
    lines += [f'- {limit}' for limit in protocol['limits']]
    lines.append('')
    (output/'report.md').write_text('\n'.join(lines))


def write_fs_period_view(output, history_rows, protocol=None):
    """One inspectable FS/period view: measured FS vs. the fit-window
    ('full') and cal/held-out-window ('split') model series, actual time
    axis in hours, the cal/held-out boundary and failure time marked, the
    held-out window shaded. Mirrors a1_hydrology_protocol.py's own
    write_pressure_period_view style."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    t_obs, v_obs = zip(*_series(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT))
    t_full, v_full = zip(*_series(history_rows, QUANTITY, LOCATION, FIT_VARIANT))
    t_split, v_split = zip(*_series(history_rows, QUANTITY, LOCATION, CAL_HELD_OUT_VARIANT))
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.axvspan(20.0, 26.0, color='#999999', alpha=0.15, lw=0)
    ax.axvline(20.0, color='gray', lw=0.8, ls=':')
    ax.axvline(FS_FAILURE_TIME_H, color='#cc3311', lw=0.8, ls=':')
    ax.axhline(1.0, color='gray', lw=0.6)
    ax.plot(t_obs, v_obs, color='black', lw=1.6, label='measured (Fig. 15)')
    ax.plot(t_full, v_full, color='#d55e00', ls='--', lw=1.2, label='full (fit, 0-26h)')
    ax.plot(t_split, v_split, color='#0072b2', ls='-.', lw=1.1, label='split (cal 0-20h / held-out (20,26]h)')
    comparison = (protocol or {}).get(PAPER_ANALYTICAL_LABEL)
    if comparison is not None:
        # Plot the very same windowed values that fstat scored; never reread or
        # interpolate the source a second time during export.
        curve = comparison['scored_curve']
        ax.plot([p['time_h'] for p in curve], [p['fs'] for p in curve],
                color='#777777', ls=':', lw=1.3,
                label='published analytical reference (linear; endpoint held)')
        held_times = set(comparison['held_endpoint_scored_times_h'])
        held_points = [p for p in curve if p['time_h'] in held_times]
        if held_points:
            ax.scatter([p['time_h'] for p in held_points], [p['fs'] for p in held_points],
                       marker='x', s=18, color='#777777',
                       label='analytical endpoint-held samples')
    ax.set_xlabel('Time (h)')
    ax.set_ylabel('Factor of safety')
    ax.legend(fontsize=8, frameon=False, loc='lower left')
    title = ('Source-protocol archive replay (not physical validation); shaded = held-out (20,26]h; '
             'dotted red = t_fail')
    if comparison is not None:
        first, last = comparison['source_time_range_h']
        title += (f"\nAnalytical source {first:g}–{last:g} h; max gap "
                  f"{comparison['max_source_gap_h']:.4g} h; crosses mark endpoint holding")
    fig.suptitle(title, fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    path = output/'fs_period_view.png'
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def write_fs_report_figure(output, history_rows, protocol):
    """validate.py's own fig_fs.png (lines ~148-157 of the delivered
    script), reproduced panel-for-panel: left -- measured/full/split FS
    time histories plus the published analytical curve when available
    (T>=3.4 only), FS=1 reference line, the (20,26]h hold-out shaded;
    centre -- parity (paper FS vs full-fit FS at every one of the 105
    grid times; paper FS vs split/held-out FS for T>20h only), 1:1
    line, titled with the fit period's own R\u00b2; right -- signed
    residuals (full-paper, split-paper) over the WHOLE grid (the
    source's own unmasked plot: the split line covers both its 0-20h
    calibration part and its (20,26]h hold-out part), zero line, the
    hold-out shaded. `protocol` (source_fs_protocol's own bundle, whose
    by_period['fit_0_26']['r2'] titles the centre panel exactly as the
    source script's own res['fs']['fit_0_26']['r2'] does) is REQUIRED,
    not defaulted to a fresh call: per Codex's own write_pressure_
    report_figure (its sibling for Figure 1, committed the same tick),
    a report-only figure writer must never silently rescore its own
    input -- the caller (write_factor_of_safety_section) already holds
    a verified fs_protocol before this is ever called.

    This is a SEPARATE function from write_fs_period_view, not a resize
    of it: that function is an existing, already-used diagnostic (the
    archived workflow's own report figure) with its own established
    meaning and captions, not to be relabelled or reshaped to stand in
    for the delivered report's three-panel figure (per Codex's review
    of the analogous write_pressure_period_view/Figure 1 situation).
    Kept in this module (unlike write_pressure_report_figure's own new,
    standalone a1_pressure_report_figure.py) because write_fs_period_
    view, its own sibling diagnostic, already lives here too -- a
    second, equally defensible grouping (by series/statistic rather
    than by file-per-figure); flagged in this tick's tracking-doc
    update for Codex's own call on which convention the eventual
    shared figure service should standardise on.

    The three series share one registered quarter-hour grid; this is
    re-checked here even though whatever computed `protocol` already
    checked it, because `protocol` and `history_rows` are two separate
    arguments and nothing stops a caller passing a mismatched pair --
    a cheap grid check, not a scorer or forward-model rerun. Per
    Codex's own write_pressure_report_figure (and its own 15:15UTC
    review of this function): output is normalized and an existing
    target refused BEFORE any plotting, and the figure is always
    closed, including on a failed save, never left leaked open."""
    for variant in (OBSERVATION_VARIANT, FIT_VARIANT, CAL_HELD_OUT_VARIANT):
        _assert_registered_grid(history_rows, QUANTITY, LOCATION, variant)
    output = Path(output).resolve()
    path = output / 'fs_report_figure.png'
    if path.exists():
        raise FileExistsError(f'Refusing to replace existing report figure: {path}')
    t_obs, v_obs = (np.array(x) for x in zip(*_series(history_rows, QUANTITY, LOCATION, OBSERVATION_VARIANT)))
    t_full, v_full = (np.array(x) for x in zip(*_series(history_rows, QUANTITY, LOCATION, FIT_VARIANT)))
    t_split, v_split = (np.array(x) for x in
                        zip(*_series(history_rows, QUANTITY, LOCATION, CAL_HELD_OUT_VARIANT)))

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 3, figsize=(10.5, 3.6))
    try:
        ax[0].plot(t_obs, v_obs, color='black', lw=1.8, label='Xu et al. (Fig. 15, experimental)')
        ax[0].plot(t_full, v_full, color='#d55e00', ls='--', lw=1.5, label='Model, calibrated 0-26 h')
        ax[0].plot(t_split, v_split, color='#0072b2', ls='-.', lw=1.3, label='Model, calibrated 0-20 h')
        comparison = protocol.get(PAPER_ANALYTICAL_LABEL)
        if comparison is not None:
            curve = comparison['scored_curve']
            ax[0].plot([p['time_h'] for p in curve], [p['fs'] for p in curve],
                       color='gray', ls=':', lw=1.3, label='Xu et al. analytical (Iverson)')
        ax[0].axhline(1.0, color='gray', lw=0.6)
        ax[0].axvspan(20.0, 26.0, color='#999999', alpha=0.15, lw=0)
        ax[0].set_xlabel('Time (h)')
        ax[0].set_ylabel('Factor of safety')
        ax[0].legend(fontsize=6, frameon=False, loc='lower left')

        held = t_split > 20.0
        lo = min(v_obs.min(), v_full.min(), v_split.min()) - 0.05
        hi = v_obs.max() + 0.05
        ax[1].plot([lo, hi], [lo, hi], 'k-', lw=0.8)
        ax[1].scatter(v_obs, v_full, s=8, c='#d55e00', alpha=0.7)
        ax[1].scatter(v_obs[held], v_split[held], s=14, c='#0072b2', marker='^')
        r2 = protocol['by_period']['fit_0_26']['r2']
        ax[1].set_xlabel('Paper FS')
        ax[1].set_ylabel('Model FS')
        ax[1].set_title(f'R\u00b2 (fit) = {r2:.2f}' if r2 is not None else 'R\u00b2 (fit) undefined')
        ax[1].set_xlim(lo, hi)
        ax[1].set_ylim(lo, hi)
        ax[1].set_aspect('equal')

        ax[2].plot(t_obs, v_full - v_obs, color='#d55e00', lw=1.3, label='fit')
        ax[2].plot(t_obs, v_split - v_obs, color='#0072b2', lw=1.3, ls='-.', label='0-20 h cal. / hold-out')
        ax[2].axhline(0.0, color='black', lw=0.6)
        ax[2].axvspan(20.0, 26.0, color='#999999', alpha=0.15, lw=0)
        ax[2].set_xlabel('Time (h)')
        ax[2].set_ylabel('FS residual (model \u2212 paper)')
        ax[2].legend(fontsize=6.5, frameon=False)

        fig.suptitle('Source-protocol archive replay (not physical validation)', fontsize=8.5)
        fig.tight_layout(rect=(0, 0, 1, 0.94))
        fig.savefig(path, dpi=150)
    finally:
        plt.close(fig)
    return path


def _assert_disjoint_from_config(output, config_path):
    config_path = Path(config_path).resolve()
    if output == config_path or config_path in output.parents or output in config_path.parents:
        raise ValueError('Output directory and --config file must be disjoint.')


def build_and_save_report(config, output):
    report = run_task(config)
    run_dir = Path(config['run']).resolve()
    _, history_rows = load_run(run_dir)
    output = new_output(output, source=run_dir)
    effective_config = dict(run=str(run_dir), case_id=report['case_id'])
    if config.get('analytical_csv') is not None:
        effective_config['analytical_csv'] = str(Path(config['analytical_csv']).resolve())
        if config.get('analytical_csv_expected_sha256') is not None:
            effective_config['analytical_csv_expected_sha256'] = config['analytical_csv_expected_sha256']
    if config.get('supplemental_reference') is not None:
        effective_config['supplemental_reference'] = report['protocol']['paper_analytical_0_26']['supplemental_reference']
    write_json(output/'effective_config.json', effective_config)
    write_json(output/'report.json', report)
    write_csv_table(output, report['protocol'])
    write_markdown_summary(output, report)
    write_fs_period_view(output, history_rows, protocol=report['protocol'])
    return report, output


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
        resolved_output = Path(args.output).resolve()
        _assert_disjoint_from_config(resolved_output, config_path)
        report, output = build_and_save_report(config, args.output)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(dict(output=str(output), case_id=report['case_id']), indent=2))


if __name__ == '__main__':
    main()
