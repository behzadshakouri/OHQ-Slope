"""Source-compatible A1 hydrology-only source evaluation protocol.

Reproduces, in this project's own architecture, the sensor-level
fit/calibration/held-out statistical family that the delivered
Milad_delivery_2026-12-20/code_packages/A1_validated_code/A1_validated_code/
validate.py computes inside its stat(o, m, rng, peak):

    e = m - o
    bias, mae, rmse, max_abs = mean(e), mean(|e|), sqrt(mean(e^2)), max(|e|)
    nrmse = 100 * rmse / peak                      # peak = WHOLE 0-26h record max
    r2 = corr(o, m)**2 (undefined if either side has zero variance)
    nse = 1 - sum(e^2) / sum((o - mean(o))^2)
    kge = Gupta et al. (2009) (undefined if r2 undefined or mean(o) <= 0)
    (slope, intercept) = stats.linregress(o, m) -- the ordinary-least-
        squares fit of m on o (undefined under the SAME zero-variance gate
        as r/r2)
    onset(u, lvl=0.5) = first interpolated crossing of lvl (None if u never
        exceeds lvl) -- computed once per sensor over the WHOLE 0-26h fit-
        window series (not per-period), for both the observed and 'full'-
        model series, alongside their peak and t=26h ('u26') values
    (ci_lo, ci_hi) = 95% RMSE CI, moving-block bootstrap: contiguous
        non-wrapping blocks of 8 samples, ceil(n/8) starts, concatenate then
        truncate to n, 1000 draws, a SINGLE shared np.random.default_rng(1)
        threaded across the whole P2->P5 / fit->cal->blind traversal.

Scoped to pressure at P2-P5 against the ALREADY-COMPLETED, hash-verified
archived A1 history -- never a new forward solve. validate.py itself
launches solvers at import/top level (`import richards2d as R` triggers
R.solve at call time, and the module's own top-level code runs a full
sim() on import) and is NEVER executed here; only its extracted stat()
formula is reproduced, independently verified against
Progress/303_Codex_A1_Adapter_Acceptance_and_Hydrology_Protocol_2026-12-29/
source_hydrology_stat_oracles.json (an attributed AST extraction of the
real stat(), computed on the real completed archive, scipy-free -- see
oracle_provenance.json: the host's installed numpy (2.2.6) is ABI-
incompatible with the scipy version validate.py's own environment assumed,
so the scipy-dependent regression slope/intercept were excluded from THAT
oracle). Worker314 (29 Dec 2026, self-directed) closed this specific gap
without needing scipy or an oracle run at all: slope/intercept are the
UNIQUE ordinary-least-squares solution (see _linregress), so a closed-form
numpy computation is mathematically identical to, not an approximation
of, what stats.linregress itself would return -- cross-verified against
numpy.polyfit and numpy.linalg.lstsq (two independent numpy code paths)
plus hand-derived synthetic cases. Worker315 (29 Dec 2026, self-directed)
likewise closed the onset/peak/u26 gap: validate.py's own onset() is
plain numpy (np.flatnonzero + np.interp, no scipy call in the source
either), so it needed neither scipy nor an oracle -- see _onset_time, also
hand-verified in tests/test_a1_hydrology_protocol.py.

Scope
-----
Built: sensor_period_statistics / source_hydrology_protocol (the bounded
304 family above, for P2-P5 pore pressure only); a raw-vs-positive-part
variant relationship guard (_verify_positive_part_relationship -- exact
equality, not a tolerance band, since the real archive's own variants
satisfy it bit-for-bit) so a variant name cannot silently substitute a
different observation operator; a source quarter-hour-grid registration
check (_assert_registered_grid, against _QUARTER_HOUR_GRID) so a
model/observation PAIR agreeing with EACH OTHER on a short or irregular
set of times cannot silently pass -- the block bootstrap's own block-of-8
is only "2h" on the actual uniform grid; a raw/signed diagnostic PERSISTED
per sensor/period (_raw_signed_diagnostic, reusing reference_history
.compare directly on the *_raw variant -- not a new raw-stat/bootstrap
family, and not a duplicate of a1_calibration_objective's own separate
signed_pressure_diagnostic) explicitly kept separate from the clipped
source metrics; explicit null+reason for every statistic that can be
undefined (zero variance/mean/peak, or fewer than 8 samples for the block
bootstrap -- never a bare NaN or a fabricated zero/pass); the closed-form,
scipy-free regression slope/intercept (_linregress, Worker314) and onset/
peak/u26 diagnostics (_onset_time, Worker315) under that same explicit
null+reason convention; explicit
methodological limits carried as data (METHODOLOGICAL_LIMITS, in every
report, not just this docstring); source_pass_fit/source_pass_held_out
criterion flags (fit requires BOTH the full-mesh and fine-mesh fit-window
NRMSE <=15%; held-out requires the split held-out window NRMSE <=15%;
these are SOURCE-PROTOCOL flags, not new native/physical qualification
gates); an inspectable pressure/period view (write_pressure_period_view --
all four sensors, actual time axis, cal/held-out boundary marked); and a
JSON-config-driven CLI (reusing case_report.load_run for completed-run/
hash/schema validation and reference_history.compare as the authoritative
cross-check for each sensor/period's own n/bias/rmse/max_absolute, plus
external_cases.new_output's output/source disjointness guard and its own
--config-file guard) that runs this protocol against an existing completed
history and saves report.json, an effective_config.json, a CSV table, a
markdown summary and the pressure/period view PNG.

Worker (30 Dec 2026): validate.py's Shapiro normality closed. The prior
scipy/numpy ABI mismatch (`oracle_provenance.json`'s own
"numpy.dtype size changed... installed numpy 2.2.6 versus scipy version
requirement <1.25") was a fixable user-local environment gap, not a
missing input: installed a numpy-2.x-compatible scipy (1.15.3) into user
site-packages, ahead of the broken system one on sys.path, touching
nothing system-wide (fully reversible: `pip uninstall --user scipy`).
`pooled_fit_residual_normality` reproduces validate.py's own
`rf = pool('full', T<=26); dict(mean=.., sd=.., shapiro_p=stats.shapiro(rf)
.pvalue)` exactly -- pooling the SAME _matched_arrays fit-period (obs,
model) pairs this module already uses, across all four sensors in SENSORS
order (matching validate.py's own KEYS traversal). Verified against the
real archive and the author's own saved reference_results/stats.json
oracle: mean and sd match to float64 precision (~1e-16); shapiro_p agrees
to ~8 significant figures (1.78905907e-22 here versus 1.78905913e-22
there) -- the one expected, benign source of residual disagreement, since
Shapiro-Wilk's own algorithm is an iterative numerical routine whose last
few digits can differ slightly across scipy/LAPACK builds, unlike the
exact arithmetic mean/sd. validate.py itself never turns shapiro_p into a
pass/fail boolean, so none is invented here either -- reported as a
read-only diagnostic (mean/sd/shapiro_p/n), the same pattern this module
already uses for onset/peak/u26, never folded into source_pass_fit/
source_pass_held_out or any criteria-evaluated count.

Portability fix (Codex's 362 review, 30 Dec 2026): the Shapiro-normality
install above was this worker's own user-site environment, never a repo
dependency -- a module-level `from scipy import stats` made importing
this module, and therefore anything built on it (including, transitively,
backend.server itself, via archived_catalog/a1_archived_workflow), fail
outright on any host without a working scipy. Reproduced directly: a
controlled new process with scipy's import blocked (no environment
mutation) raised ImportError straight out of `import backend.server`.
Fixed with code only, no further package/environment change: scipy.stats
is now imported lazily, only inside the one function that needs it
(_scipy_stats, called by pooled_fit_residual_normality and
write_residual_normality_view), and is None, not an exception, when
unavailable. Every other statistic in this module (bias/MAE/RMSE/NRMSE/
R2/NSE/KGE/bootstrap-CI/slope/intercept/onset/peak/u26) is plain numpy
and is NEVER affected by scipy's absence. When scipy is unavailable,
pooled_fit_residual_normality reports n/mean/sd (pure numpy, still
computed) plus an explicit available=False and shapiro_p=None -- never a
fabricated p-value -- and write_residual_normality_view/
build_and_save_report skip the one figure that needs it, recording that
explicitly rather than silently, so the core archive workflow (catalog,
FS protocol, hydrology protocol's own other statistics, the whole
workflow/frontend) keeps working exactly as before on a host that has
never run this worker's own `pip install --user --upgrade scipy`.

Not built (future work, not authorized here): the Eq. 7 factor-of-safety
reconstruction/depth-fit (built separately in a1_fs_protocol.py); or
validate.py's own native-chart Excel workbook and narrative report text
(pressure/period, pooled and per-sensor residuals, metrics-by-sensor and
parity figures are now built -- see write_pressure_period_view/
write_residual_normality_view/write_sensor_residuals_view/
write_metrics_view/write_parity_view). Running any new forward solve,
fitting new material parameters, or promoting any result into the
native/global pipeline or the app/engine pin.
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from validation.case_report import load_run
from validation.external_cases import A1_CASE, new_output
from validation.reference_history import compare, validate, write_json

SCHEMA = 'ohq-slope.a1-hydrology-protocol.v1'
SENSORS = ('P2', 'P3', 'P4', 'P5')
OBSERVATION_VARIANT = 'observations'

# Archived-history variant names (validation/external_cases.py's A1 import),
# shared with a1_calibration_objective's VARIANT_TO_SNAPSHOT_KEY for the
# non-"_raw" pair.
FIT_VARIANT, FIT_RAW_VARIANT = 'full', 'full_raw'
CAL_HELD_OUT_VARIANT, CAL_HELD_OUT_RAW_VARIANT = 'split', 'split_raw'
FINE_VARIANT, FINE_RAW_VARIANT = 'fine', 'fine_raw'

# Fixed source periods (hours): fit = full 0-26h inclusive, cal = split
# 0-20h inclusive, held_out = split (20,26]h -- after_h exclusive/through_h
# inclusive, exactly reference_history.compare's own window contract.
PERIODS = {
    'fit': dict(after_h=None, through_h=26.0, variant=FIT_VARIANT, raw_variant=FIT_RAW_VARIANT),
    'cal': dict(after_h=None, through_h=20.0, variant=CAL_HELD_OUT_VARIANT, raw_variant=CAL_HELD_OUT_RAW_VARIANT),
    'held_out': dict(after_h=20.0, through_h=26.0, variant=CAL_HELD_OUT_VARIANT, raw_variant=CAL_HELD_OUT_RAW_VARIANT),
}
# The source's own quarter-hour time grid (Milad_delivery_2026-12-20's
# common.py: `T = np.arange(0, 26.01, 0.25)`, 105 points 0..26h inclusive --
# reproduced here as a plain formula, not imported: common.py's own obs()
# does a relative-path CSV glob this project does not rely on, and this is
# the EXPECTED registered-sample grid to check against, never used to
# interpolate/regrid/fabricate a value). Verified exactly equal to the real
# archive's own registered times (every variant, every sensor). Codex's
# A13: a block of 8 samples means 2h ONLY on this actual uniform grid, so
# every sensor/variant must be checked against it directly -- a mere
# model/observation key-agreement check (_matched_arrays) could otherwise
# silently pass with the same sample missing on BOTH sides.
_QUARTER_HOUR_GRID = tuple(round(i*0.25, 10) for i in range(105))
assert len(_QUARTER_HOUR_GRID) == 105 and _QUARTER_HOUR_GRID[0] == 0.0 and _QUARTER_HOUR_GRID[-1] == 26.0

# Methodological limits carried as DATA in every report (Codex's A13), not
# only as README prose -- so a reader of report.json/report.md itself sees
# them, not just this module's own documentation.
METHODOLOGICAL_LIMITS = (
    'The whole-record (0-26h) observed peak is used as the NRMSE denominator for every period, '
    'including cal/held-out -- this intentionally uses information from inside the held-out '
    'window, so this is not a leakage-free independent forecasting validation protocol.',
    'The moving-block bootstrap 95% RMSE CIs are seeded-reproducible interval estimates of this '
    'archived comparison only; they are not forecast or conformal prediction intervals and are '
    'not a claim about future/unseen data.',
    "This reproduces the source script's own archived-history comparison exactly; it is archive "
    'reproduction, not independent physical validation against field data.',
)
# Canonical traversal order for the shared-RNG bootstrap: sensor outer loop,
# then period inner loop, EXACTLY mirroring validate.py's own nested
# dict/list-comprehension order (`for k in KEYS: {p: stat(...) for p, ... in
# S.items()}`, S itself built in fit/cal/blind insertion order). Any other
# order consumes the shared np.random.default_rng(seed) differently and
# silently produces different (but equally valid-looking) bootstrap CI
# endpoints -- this exact order is what the oracle test reproduces
# bit-for-bit (verified against Progress/303's own oracle).
PERIOD_ORDER = ('fit', 'cal', 'held_out')
BOOTSTRAP_BLOCK = 8
BOOTSTRAP_DRAWS = 1000
BOOTSTRAP_SEED = 1
NRMSE_PASS_PCT = 15.0


def _in_window(time_h, after_h, through_h):
    """Mirrors reference_history.compare's / case_report._in_window's own
    exclusive-after/inclusive-through window exactly."""
    return (after_h is None or time_h > after_h) and (through_h is None or time_h <= through_h)


def _pressure_rows(rows, variant):
    return [r for r in rows if r['variant'] == variant and r['quantity'] == 'pore_pressure' and r['location_id'] in SENSORS]


def _series(rows, variant, sensor, after_h=None, through_h=None):
    pts = sorted((r['time_h'], r['value']) for r in rows
                 if r['variant'] == variant and r['quantity'] == 'pore_pressure' and r['location_id'] == sensor
                 and _in_window(r['time_h'], after_h, through_h))
    return pts


def _matched_arrays_with_times(rows, model_variant, sensor, after_h, through_h):
    """Exactly matched (time, observed, model) numpy arrays for one sensor
    over one window, via the same exact time-key matching reference_history
    .compare uses (no interpolation/regridding) -- needed because R2/NSE/
    KGE and the bootstrap all require the raw paired series, not just
    compare()'s own pooled errors. compare() itself is still called in
    sensor_period_statistics as the authoritative cross-check for n/bias/
    rmse/max_absolute, so this never substitutes a weaker duplicate loader
    for those -- it only supplies what compare() does not: the pairs
    themselves (and, since 314's onset/peak/u26 diagnostics need it, the
    shared ascending time axis those pairs share). _matched_arrays is a
    thin wrapper below, so there is exactly one place that does this
    time-key matching."""
    obs = dict(_series(rows, OBSERVATION_VARIANT, sensor, after_h, through_h))
    mod = dict(_series(rows, model_variant, sensor, after_h, through_h))
    if not obs or set(obs) != set(mod):
        raise ValueError(f"{sensor}: observation/model ('{model_variant}') time keys differ or are empty "
                          f'in the requested window.')
    times = sorted(obs)
    return np.array(times), np.array([obs[t] for t in times]), np.array([mod[t] for t in times])


def _matched_arrays(rows, model_variant, sensor, after_h, through_h):
    """Exactly matched (observed, model) numpy arrays -- see
    _matched_arrays_with_times; this wrapper exists because most callers
    never need the time axis itself."""
    _, obs, mod = _matched_arrays_with_times(rows, model_variant, sensor, after_h, through_h)
    return obs, mod


def _verify_positive_part_relationship(rows, variant, raw_variant, sensor):
    """Confirms `variant` is EXACTLY max(`raw_variant`, 0) pointwise for
    this sensor over the WHOLE history (not just one window), so a caller
    cannot silently pass a positive-part variant that does not actually
    correspond to the declared raw variant -- a different observation
    operator under a same-looking name. Exact equality, not a tolerance
    band: the real archive's own serialized full/split/fine variants match
    their _raw counterparts' positive part bit-for-bit (verified directly,
    worst diff 0.0 across every sensor/variant/time); Codex's A13 is
    explicit that no arbitrary acceptance band should be introduced here to
    paper over a genuine difference, were one ever found. This is a guard,
    not a statistic: validate.py's own stat() never runs on raw values
    either, so no separate raw STATISTIC family is computed here -- the
    raw/signed DIAGNOSTIC persisted per period (see
    _raw_signed_diagnostic) reuses compare() directly rather than
    duplicating a1_calibration_objective.signed_pressure_diagnostic's own
    kernel."""
    clipped = dict(_series(rows, variant, sensor))
    raw = dict(_series(rows, raw_variant, sensor))
    if not clipped or set(clipped) != set(raw):
        raise ValueError(f"{sensor}: variants '{variant}'/'{raw_variant}' have missing or mismatched time keys.")
    for t, clipped_v in clipped.items():
        if clipped_v != max(raw[t], 0.0):
            raise ValueError(f"{sensor}: variant '{variant}' is not exactly the positive part of '{raw_variant}' "
                              f'at t={t}h ({clipped_v!r} != max({raw[t]!r}, 0)).')


def _assert_registered_grid(rows, variant, sensor):
    """Checks this sensor's ACTUAL registered times for `variant` against
    the source's own quarter-hour grid (_QUARTER_HOUR_GRID) exactly -- not
    a regridded/fabricated substitute, just confirming what should already
    be there is. Checked once per (sensor, variant) against the FULL
    105-point 0..26h grid: sufficient for every period's own sub-window
    too, since each period is just a contiguous time-filter of this same
    verified series (fit = all of it, cal/held_out = a prefix/suffix)."""
    actual = tuple(t for t, _ in _series(rows, variant, sensor))
    if actual != _QUARTER_HOUR_GRID:
        actual_set = set(actual)
        missing = sorted(set(_QUARTER_HOUR_GRID) - actual_set)
        extra = sorted(actual_set - set(_QUARTER_HOUR_GRID))
        raise ValueError(f"{sensor}/{variant}: registered times are not exactly the source's own quarter-hour "
                          f"grid (common.py's T, {len(_QUARTER_HOUR_GRID)} points, 0..26h); {len(actual)} present, "
                          f"missing={missing[:5]}{'...' if len(missing) > 5 else ''}, "
                          f"unexpected={extra[:5]}{'...' if len(extra) > 5 else ''}.")


def _raw_signed_diagnostic(rows, raw_variant, sensor, after_h, through_h):
    """The ORIGINAL signed (unclipped) pressure error for one sensor/
    window, reusing reference_history.compare directly on the raw variant
    -- stays separate from the positive-part source metrics (Codex's 303/
    A13), and reuses the existing comparison kernel rather than
    duplicating it (no new raw-stat/bootstrap family: just compare()'s own
    n/bias/rmse/max_absolute, persisted alongside the clipped source
    metrics for the SAME period window)."""
    result = compare(_pressure_rows(rows, raw_variant), _pressure_rows(rows, OBSERVATION_VARIANT),
                      raw_variant, OBSERVATION_VARIANT, after_h=after_h, through_h=through_h)
    entry = next(e for e in result['by_location'] if e['location_id'] == sensor)
    return dict(n=entry['n'], bias=entry['bias'], rmse=entry['rmse'], max_absolute=entry['max_absolute'])


def _block_bootstrap_rmse_ci(errors, rng):
    """validate.py's own bootstrap loop, byte-for-byte: contiguous
    non-wrapping blocks of BOOTSTRAP_BLOCK samples, ceil(n/block) starts per
    draw, concatenated then truncated to n, BOOTSTRAP_DRAWS draws, using the
    CALLER's shared rng (see PERIOD_ORDER). None (with a reason) if fewer
    than BOOTSTRAP_BLOCK samples are available -- rng.integers(0, <=0, ...)
    would otherwise raise."""
    n = len(errors)
    if n < BOOTSTRAP_BLOCK:
        return None, None, f'fewer than {BOOTSTRAP_BLOCK} samples ({n}) for the block bootstrap'
    n_blocks = int(math.ceil(n / BOOTSTRAP_BLOCK))
    draws = []
    for _ in range(BOOTSTRAP_DRAWS):
        starts = rng.integers(0, n - BOOTSTRAP_BLOCK + 1, n_blocks)
        idx = (starts[:, None] + np.arange(BOOTSTRAP_BLOCK)).ravel()[:n]
        draws.append(np.sqrt(np.mean(errors[idx]**2)))
    return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5)), None


def _nrmse(rmse, peak):
    if peak > 0:
        return float(100.0*rmse/peak), None
    return None, 'whole-record observed peak is zero'


def _correlation(o, m):
    """r is NaN (with a reason) when either side has zero variance -- the
    SAME gate stat() uses for its own r2 (via np.isfinite(r))."""
    o_std, m_std = o.std(), m.std()
    if o_std > 0 and m_std > 0:
        return float(np.corrcoef(o, m)[0, 1]), None
    zero = [name for name, std in (('observed', o_std), ('model', m_std)) if std == 0]
    return float('nan'), f"zero variance in the {' and '.join(zero)} series"


def _linregress(o, m):
    """validate.py's own sl = stats.linregress(o, m) (o on the x-axis, m on
    y), scipy-free: slope/intercept are the UNIQUE ordinary-least-squares
    solution, so a closed-form computation is not an approximation of
    linregress's own slope/intercept, it IS that same quantity (only
    pvalue/stderr, which this project never uses, would need scipy's own
    t-distribution). Undefined under the SAME gate stat() already applies
    to r/r2 (the source's own `if o.std() > 0 and m.std() > 0 else None`),
    so a zero-variance series cannot fabricate a slope/intercept either."""
    o_std, m_std = o.std(), m.std()
    if o_std > 0 and m_std > 0:
        var_o = float(np.mean((o - o.mean())**2))
        cov_om = float(np.mean((o - o.mean())*(m - m.mean())))
        slope = cov_om/var_o
        return slope, float(m.mean()) - slope*float(o.mean()), None
    zero = [name for name, std in (('observed', o_std), ('model', m_std)) if std == 0]
    return None, None, f"zero variance in the {' and '.join(zero)} series"


def _onset_time(times, values, lvl=0.5):
    """validate.py's own onset(u, lvl=0.5): `i = np.flatnonzero(u > lvl);
    j = i[0]; interp(lvl, [u[j-1],u[j]], [T[j-1],T[j]]) if j>0 else 0.0`,
    scipy-free (plain numpy, no scipy call in the source either). Returns
    None (never a fabricated 0.0 or NaN) if the series never exceeds lvl.
    `values[j-1] <= lvl < values[j]` by construction (j is the FIRST
    exceeding index), so the 2-point np.interp call always sees an
    increasing xp pair, exactly mirroring the source's own assumption."""
    exceeds = np.flatnonzero(values > lvl)
    if exceeds.size == 0:
        return None
    j = int(exceeds[0])
    if j == 0:
        return 0.0
    return float(np.interp(lvl, [values[j-1], values[j]], [times[j-1], times[j]]))


def _stat(o, m, rng, peak):
    """validate.py's own stat(o, m, rng, peak), scipy-free (closed-form OLS
    for slope/intercept -- see _linregress), 1:1 with Progress/303's
    extracted_source_stat_no_regression.py plus the 314-added slope/
    intercept. `peak` is ALWAYS the whole 0-26h observation record's own
    max (see sensor_period_statistics), never this window's own max. Every
    statistic that can be undefined carries an explicit `*_undefined_reason`
    (None when defined) instead of a bare NaN or a fabricated zero/pass."""
    e = m - o
    n = len(o)
    rmse = float(np.sqrt(np.mean(e**2)))
    ss = float(np.sum((o - o.mean())**2))
    r, r_reason = _correlation(o, m)
    r2 = float(r**2) if math.isfinite(r) else None
    if ss > 0:
        nse, nse_reason = float(1.0 - np.sum(e**2)/ss), None
    else:
        nse, nse_reason = None, 'whole-window observed series has zero variance'
    if math.isfinite(r) and o.mean() > 0:
        kge = float(1.0 - math.sqrt((r-1.0)**2 + (m.std()/o.std()-1.0)**2 + (m.mean()/o.mean()-1.0)**2))
        kge_reason = None
    else:
        kge, kge_reason = None, r_reason or 'whole-window observed series mean is not positive'
    nrmse_pct, nrmse_reason = _nrmse(rmse, peak)
    ci_lo, ci_hi, ci_reason = _block_bootstrap_rmse_ci(e, rng)
    slope, intercept, slope_reason = _linregress(o, m)
    return dict(n=n, bias=float(e.mean()), mae=float(np.abs(e).mean()), rmse=rmse, max_abs=float(np.abs(e).max()),
                nrmse_pct=nrmse_pct, nrmse_undefined_reason=nrmse_reason,
                r2=r2, r2_undefined_reason=r_reason,
                nse=nse, nse_undefined_reason=nse_reason,
                kge=kge, kge_undefined_reason=kge_reason,
                slope=slope, intercept=intercept, slope_intercept_undefined_reason=slope_reason,
                rmse_ci95_lo=ci_lo, rmse_ci95_hi=ci_hi, rmse_ci95_undefined_reason=ci_reason)


def _cross_check(stat_out, cross_entry, sensor, period):
    """compare()'s own n/bias/rmse/max_absolute, reused as the authoritative
    core-metric cross-check on every sensor/period (not merely computed
    once and ignored)."""
    if (stat_out['n'] != cross_entry['n'] or abs(stat_out['bias']-cross_entry['bias']) > 1e-9
            or abs(stat_out['rmse']-cross_entry['rmse']) > 1e-9
            or abs(stat_out['max_abs']-cross_entry['max_absolute']) > 1e-9):
        raise ValueError(f'{sensor}/{period}: internal n/bias/rmse/max_abs disagree with reference_history.compare.')


def _pooled_fit_residuals(history_rows):
    """validate.py's own `rf = pool('full', T<=26)` -- pooled (model -
    observed) residuals at the fit period, across all four sensors in
    SENSORS order (matching validate.py's own KEYS traversal, via
    np.concatenate exactly like its own pool()). The single source of
    truth shared by pooled_fit_residual_normality and
    write_residual_normality_view, so the figure can never silently
    diverge from the reported statistic."""
    errors = []
    fit = PERIODS['fit']
    for sensor in SENSORS:
        obs, mod = _matched_arrays(history_rows, fit['variant'], sensor, fit['after_h'], fit['through_h'])
        errors.append(mod - obs)
    return np.concatenate(errors)


SCIPY_UNAVAILABLE_REASON = 'scipy is not installed, or is ABI-incompatible with numpy, on this host'


def _scipy_stats():
    """scipy.stats is the ONLY scipy dependency anywhere in this module --
    every other statistic (bias/MAE/RMSE/NRMSE/R2/NSE/KGE/bootstrap-CI/
    slope/intercept/onset/peak/u26) is plain numpy. Imported lazily, here
    and only here, never at module level: importing this module -- and
    anything built on it, including backend.server's own transitive import
    chain via archived_catalog/a1_archived_workflow -- must not require
    scipy just to start (Codex's 362 review: reproduced directly that a
    module-level `from scipy import stats` made `import backend.server`
    fail outright on a host without a working scipy). Returns None, not
    an exception, when scipy is missing or ABI-incompatible, so callers
    degrade this one diagnostic explicitly rather than crash. Catches
    ValueError as well as ImportError, scoped ONLY to this import line
    (Codex's 366 review): the real ABI failure this worker diagnosed
    earlier -- numpy/scipy binary incompatibility -- raises ValueError
    ("numpy.dtype size changed..."), not ImportError; an ImportError-only
    catch would have let that exact original failure mode still escape
    uncaught. Never wraps anything beyond the import itself, so a
    genuine ValueError from later scoring/statistics code is not
    swallowed here."""
    try:
        from scipy import stats
    except (ImportError, ValueError):
        return None
    return stats


def pooled_fit_residual_normality(history_rows):
    """validate.py's own `rf = pool('full', T<=26)` then
    `dict(mean=rf.mean(), sd=rf.std(), shapiro_p=stats.shapiro(rf).pvalue)`.
    A read-only diagnostic, never a pass/fail criterion -- validate.py
    itself never thresholds shapiro_p, so none is invented here. std()
    uses numpy's default ddof=0, matching validate.py's own bare
    `rf.std()` call. n/mean/sd need no scipy (pure numpy pooling) and are
    always reported; only shapiro_p needs scipy, so when it is unavailable
    this returns available=False and shapiro_p=None -- never a fabricated
    p-value -- rather than raising."""
    pooled = _pooled_fit_residuals(history_rows)
    base = dict(n=int(pooled.size), mean=float(pooled.mean()), sd=float(pooled.std()))
    stats = _scipy_stats()
    if stats is None:
        return dict(base, available=False, reason=SCIPY_UNAVAILABLE_REASON, shapiro_p=None)
    return dict(base, available=True, shapiro_p=float(stats.shapiro(pooled).pvalue))


def sensor_period_statistics(history_rows, seed=BOOTSTRAP_SEED):
    """The bounded 304 scope: per-sensor (P2-P5) fit/cal/held-out pressure
    statistics plus the fine-mesh fit-only NRMSE diagnostic, against the
    archived A1 'observations' variant. A SINGLE shared
    np.random.default_rng(seed) is threaded through the canonical
    SENSORS x PERIOD_ORDER traversal (see their own definitions)."""
    validate(history_rows)
    for variant, raw_variant in ((FIT_VARIANT, FIT_RAW_VARIANT),
                                  (CAL_HELD_OUT_VARIANT, CAL_HELD_OUT_RAW_VARIANT),
                                  (FINE_VARIANT, FINE_RAW_VARIANT)):
        for sensor in SENSORS:
            _verify_positive_part_relationship(history_rows, variant, raw_variant, sensor)
            _assert_registered_grid(history_rows, variant, sensor)
            _assert_registered_grid(history_rows, raw_variant, sensor)
    for sensor in SENSORS:
        _assert_registered_grid(history_rows, OBSERVATION_VARIANT, sensor)

    cross_by_period = {period: compare(_pressure_rows(history_rows, spec['variant']),
                                        _pressure_rows(history_rows, OBSERVATION_VARIANT),
                                        spec['variant'], OBSERVATION_VARIANT,
                                        after_h=spec['after_h'], through_h=spec['through_h'])
                        for period, spec in PERIODS.items()}

    rng = np.random.default_rng(seed)
    by_sensor = {}
    for sensor in SENSORS:
        whole_t, whole_o, whole_m = _matched_arrays_with_times(history_rows, FIT_VARIANT, sensor, None, 26.0)
        peak = float(whole_o.max())
        onset_meas, onset_model = _onset_time(whole_t, whole_o), _onset_time(whole_t, whole_m)
        onset_peak_u26 = dict(
            onset_meas_h=onset_meas, onset_model_h=onset_model,
            onset_meas_undefined_reason=None if onset_meas is not None
                else 'observed series never exceeds the 0.5 kPa onset threshold',
            onset_model_undefined_reason=None if onset_model is not None
                else 'model series never exceeds the 0.5 kPa onset threshold',
            peak_meas_kPa=peak, peak_model_kPa=float(whole_m.max()),
            u26_meas_kPa=float(whole_o[-1]), u26_model_kPa=float(whole_m[-1]))
        periods_out = {}
        for period in PERIOD_ORDER:
            spec = PERIODS[period]
            o, m = _matched_arrays(history_rows, spec['variant'], sensor, spec['after_h'], spec['through_h'])
            stat_out = _stat(o, m, rng, peak)
            cross_entry = next(e for e in cross_by_period[period]['by_location'] if e['location_id'] == sensor)
            _cross_check(stat_out, cross_entry, sensor, period)
            stat_out['raw_signed_diagnostic'] = _raw_signed_diagnostic(
                history_rows, spec['raw_variant'], sensor, spec['after_h'], spec['through_h'])
            periods_out[period] = stat_out
        fine_o, fine_m = _matched_arrays(history_rows, FINE_VARIANT, sensor, None, 26.0)
        fine_rmse = float(np.sqrt(np.mean((fine_m-fine_o)**2)))
        fine_nrmse_pct, fine_nrmse_reason = _nrmse(fine_rmse, peak)
        fit_nrmse, held_out_nrmse = periods_out['fit']['nrmse_pct'], periods_out['held_out']['nrmse_pct']
        pass_fit = bool(fit_nrmse is not None and fine_nrmse_pct is not None
                         and fit_nrmse <= NRMSE_PASS_PCT and fine_nrmse_pct <= NRMSE_PASS_PCT)
        pass_held_out = bool(held_out_nrmse is not None and held_out_nrmse <= NRMSE_PASS_PCT)
        by_sensor[sensor] = dict(periods=periods_out, fine_nrmse_pct=fine_nrmse_pct,
                                  fine_nrmse_undefined_reason=fine_nrmse_reason,
                                  source_pass_fit=pass_fit, source_pass_held_out=pass_held_out,
                                  whole_record_observed_peak_kPa=peak,
                                  onset_peak_u26=onset_peak_u26)
    return by_sensor


def source_hydrology_protocol(history_rows, seed=BOOTSTRAP_SEED):
    return dict(schema=SCHEMA, sensors=list(SENSORS), pressure_unit='kPa', bootstrap_seed=seed,
                bootstrap_block=BOOTSTRAP_BLOCK, bootstrap_draws=BOOTSTRAP_DRAWS,
                nrmse_pass_pct=NRMSE_PASS_PCT, limits=list(METHODOLOGICAL_LIMITS),
                periods=dict(fit=dict(after_h_exclusive=None, through_h_inclusive=26.0),
                             cal=dict(after_h_exclusive=None, through_h_inclusive=20.0),
                             held_out=dict(after_h_exclusive=20.0, through_h_inclusive=26.0)),
                by_sensor=sensor_period_statistics(history_rows, seed=seed),
                pooled_fit_residual_normality=pooled_fit_residual_normality(history_rows))


def run_task(config):
    """config: run (a completed normalized-history folder) and optionally
    case_id (defaults to A1_CASE) / bootstrap_seed. Loads and hash-verifies
    the run exactly as case_report.load_run does (reused, not duplicated),
    then runs source_hydrology_protocol over its own history. There is no
    candidate/backend choice here (unlike a1_calibration_objective's
    ArchivedHistoryBackend): this reproduces the source's own fixed
    evaluation protocol on an already-completed run, not a parameter-
    audited candidate evaluation."""
    manifest, rows = load_run(config['run'])
    case_id = config.get('case_id', A1_CASE)
    if manifest['case_id'] != case_id:
        raise ValueError(f"Case id mismatch: task expects {case_id!r}, run has {manifest['case_id']!r}.")
    protocol = source_hydrology_protocol(rows, seed=config.get('bootstrap_seed', BOOTSTRAP_SEED))
    return dict(schema=SCHEMA, mode='archived_history_source_protocol_not_candidate_simulation',
                case_id=case_id, run=str(Path(config['run']).resolve()), run_backend=manifest['backend'],
                history_sha256=manifest['history_sha256'], protocol=protocol)


def _fmt(value, spec='.4g'):
    return 'undefined' if value is None else format(value, spec)


def write_csv_table(output, protocol):
    path = output/'sensor_period_statistics.csv'
    fields = ('sensor', 'period', 'n', 'bias_kPa', 'mae_kPa', 'rmse_kPa', 'max_abs_kPa', 'nrmse_pct',
              'r2', 'nse', 'kge', 'slope', 'intercept', 'rmse_ci95_lo_kPa', 'rmse_ci95_hi_kPa',
              'raw_signed_bias_kPa', 'raw_signed_rmse_kPa', 'raw_signed_max_abs_kPa')
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for sensor, entry in protocol['by_sensor'].items():
            for period in PERIOD_ORDER:
                s = entry['periods'][period]
                raw = s['raw_signed_diagnostic']
                writer.writerow(dict(sensor=sensor, period=period, n=s['n'], bias_kPa=s['bias'], mae_kPa=s['mae'],
                                      rmse_kPa=s['rmse'], max_abs_kPa=s['max_abs'], nrmse_pct=s['nrmse_pct'],
                                      r2=s['r2'], nse=s['nse'], kge=s['kge'],
                                      slope=s['slope'], intercept=s['intercept'],
                                      rmse_ci95_lo_kPa=s['rmse_ci95_lo'], rmse_ci95_hi_kPa=s['rmse_ci95_hi'],
                                      raw_signed_bias_kPa=raw['bias'], raw_signed_rmse_kPa=raw['rmse'],
                                      raw_signed_max_abs_kPa=raw['max_absolute']))
            writer.writerow(dict(sensor=sensor, period='fine_0_26h_diagnostic', n='', bias_kPa='', mae_kPa='',
                                  rmse_kPa='', max_abs_kPa='', nrmse_pct=entry['fine_nrmse_pct'],
                                  r2='', nse='', kge='', slope='', intercept='',
                                  rmse_ci95_lo_kPa='', rmse_ci95_hi_kPa='',
                                  raw_signed_bias_kPa='', raw_signed_rmse_kPa='', raw_signed_max_abs_kPa=''))
    return path


def write_markdown_summary(output, report):
    protocol = report['protocol']
    lines = [f"# A1 hydrology-only source evaluation protocol: {report['case_id']}", '',
              'Label: **source-protocol reproduction** of a subset of '
              "validate.py's own stat() -- not physical validation, not a new solve. "
              'Out of scope: FS reconstruction, figures/Excel workbook.', '',
              f"Run: `{report['run']}` (backend `{report['run_backend']}`, "
              f"history `{report['history_sha256'][:12]}...`)",
              f"Bootstrap: seed={protocol['bootstrap_seed']}, block={protocol['bootstrap_block']}, "
              f"draws={protocol['bootstrap_draws']}; NRMSE pass <= {protocol['nrmse_pass_pct']}%.",
              '', 'Pressure/period view: `pressure_period_view.png`.', '',
              '| sensor | period | n | bias (kPa) | RMSE (kPa) | NRMSE (%) | R2 | NSE | KGE | slope | intercept | '
              'raw signed bias (kPa) | raw signed RMSE (kPa) |',
              '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for sensor, entry in protocol['by_sensor'].items():
        for period in PERIOD_ORDER:
            s = entry['periods'][period]
            raw = s['raw_signed_diagnostic']
            lines.append(f"| {sensor} | {period} | {s['n']} | {_fmt(s['bias'])} | {_fmt(s['rmse'])} | "
                          f"{_fmt(s['nrmse_pct'])} | {_fmt(s['r2'])} | {_fmt(s['nse'])} | {_fmt(s['kge'])} | "
                          f"{_fmt(s['slope'])} | {_fmt(s['intercept'])} | "
                          f"{_fmt(raw['bias'])} | {_fmt(raw['rmse'])} |")
        lines.append(f"| {sensor} | fine (0-26h diagnostic) | | | | {_fmt(entry['fine_nrmse_pct'])} | | | | | | | |")
        lines.append(f"| {sensor} | **source_pass_fit={entry['source_pass_fit']}, "
                      f"source_pass_held_out={entry['source_pass_held_out']}** | | | | | | | | | | | |")
    lines += ['', '## Onset / peak / end-of-record diagnostics', '',
               'Whole 0-26h record, fit-window (`full`) model series only -- validate.py\'s own '
               'onset(o[k])/onset(M[\'full\'][k]) (first 0.5 kPa threshold crossing, linearly '
               'interpolated) plus peak and t=26h value. Not a pass/fail criterion.', '',
               '| sensor | onset meas (h) | onset model (h) | peak meas (kPa) | peak model (kPa) | '
               'u(26h) meas (kPa) | u(26h) model (kPa) |',
               '|---|---|---|---|---|---|---|']
    for sensor, entry in protocol['by_sensor'].items():
        d = entry['onset_peak_u26']
        lines.append(f"| {sensor} | {_fmt(d['onset_meas_h'])} | {_fmt(d['onset_model_h'])} | "
                      f"{_fmt(d['peak_meas_kPa'])} | {_fmt(d['peak_model_kPa'])} | "
                      f"{_fmt(d['u26_meas_kPa'])} | {_fmt(d['u26_model_kPa'])} |")
    pn = protocol['pooled_fit_residual_normality']
    lines += ['', '## Pooled fit-period residual normality (diagnostic only, not a pass/fail criterion)', '',
              "validate.py's own `rf = pool('full', T<=26)` then Shapiro-Wilk on the pooled "
              '(model - observed) residuals across all four sensors -- reported as-is, never '
              'thresholded into a criterion.', '',
              f"n={pn['n']}, mean={pn['mean']:.6g} kPa, sd={pn['sd']:.6g} kPa, "
              + (f"shapiro_p={pn['shapiro_p']:.6g}" if pn['available']
                 else f"shapiro_p unavailable ({pn['reason']})")]
    lines += ['', '## Methodological limits', '']
    lines += [f'- {limit}' for limit in protocol['limits']]
    lines.append('')
    (output/'report.md').write_text('\n'.join(lines))


def write_pressure_period_view(output, history_rows):
    """One inspectable pressure/period view (Codex's 303/A13): all four
    sensors' observations vs. the fit-window ('full') and cal/held-out-
    window ('split') model series, actual time axis in hours, the
    cal/held-out boundary (t=20h) marked and the held-out window (20,26]h
    shaded. Mirrors case_report.write_plots's own style; not one of
    validate.py's own publication figures (still out of scope)."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(9, 6), sharex=True)
    for ax, sensor in zip(axes.ravel(), SENSORS):
        t_obs, v_obs = zip(*_series(history_rows, OBSERVATION_VARIANT, sensor))
        t_full, v_full = zip(*_series(history_rows, FIT_VARIANT, sensor))
        t_split, v_split = zip(*_series(history_rows, CAL_HELD_OUT_VARIANT, sensor))
        ax.axvspan(20.0, 26.0, color='#999999', alpha=0.15, lw=0)
        ax.axvline(20.0, color='gray', lw=0.8, ls=':')
        ax.plot(t_obs, v_obs, color='black', lw=1.4, label='observations')
        ax.plot(t_full, v_full, color='#d55e00', ls='--', lw=1.1, label='full (fit, 0-26h)')
        ax.plot(t_split, v_split, color='#0072b2', ls='-.', lw=1.0, label='split (cal 0-20h / held-out (20,26]h)')
        ax.set_title(sensor, fontsize=9, loc='left')
        ax.set_xlabel('Time (h)')
        ax.set_ylabel('Pore pressure (kPa)')
    axes.ravel()[0].legend(fontsize=6.5, frameon=False, loc='upper left')
    fig.suptitle('Source-protocol archive replay (not physical validation); shaded = held-out (20,26]h',
                 fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    path = output/'pressure_period_view.png'
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def write_residual_normality_view(output, history_rows):
    """validate.py's own fig_residuals -- the pooled fit-period residual
    histogram with a normal density overlay, plus a normal Q-Q plot
    (scipy.stats.probplot). Visualizes the SAME pooled array
    pooled_fit_residual_normality reports (via the shared
    _pooled_fit_residuals helper, so the figure can never silently
    diverge from that already-tested statistic); read-only diagnostic,
    not a pass/fail criterion. Unlike validate.py's own fig_residuals,
    this does not also plot per-sensor fit/held-out residual series --
    that is a separate figure, write_sensor_residuals_view (which, unlike
    this one, needs no scipy and so is never skipped).
    Returns None, writing nothing, if scipy is unavailable -- the caller
    must check pooled_fit_residual_normality(...)['available'] first and
    report the gap explicitly, rather than this function crashing or
    fabricating a figure from no data."""
    stats = _scipy_stats()
    if stats is None:
        return None
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    pooled = _pooled_fit_residuals(history_rows)
    mean, sd = float(pooled.mean()), float(pooled.std())
    shapiro_p = float(stats.shapiro(pooled).pvalue)

    fig, (ax_hist, ax_qq) = plt.subplots(1, 2, figsize=(9, 4))
    ax_hist.hist(pooled, bins=20, density=True, color='#0072b2', alpha=0.75, edgecolor='white')
    if sd > 0:
        xs = np.linspace(pooled.min(), pooled.max(), 200)
        ax_hist.plot(xs, stats.norm.pdf(xs, mean, sd), color='#d55e00', lw=1.4,
                     label=f'N({mean:.3g}, {sd:.3g}²)')
        ax_hist.legend(fontsize=7, frameon=False)
    ax_hist.set_xlabel('Pooled fit-period residual, model - observed (kPa)')
    ax_hist.set_ylabel('Density')
    ax_hist.set_title(f'Histogram (n={pooled.size}, Shapiro p={shapiro_p:.2e})', fontsize=9)

    stats.probplot(pooled, dist='norm', plot=ax_qq)
    ax_qq.set_title('Normal Q-Q plot', fontsize=9)
    ax_qq.get_lines()[0].set(markerfacecolor='#0072b2', markeredgecolor='#0072b2', markersize=3)
    ax_qq.get_lines()[1].set(color='#d55e00')

    fig.suptitle('Pooled fit-period (0-26h, all sensors) residual normality -- diagnostic only, '
                  'not a pass/fail criterion', fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    path = output/'residual_normality_view.png'
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def write_sensor_residuals_view(output, history_rows):
    """validate.py's own fig_residuals -- the per-sensor fit/held-out
    residual (model - observed) boxplot half; write_residual_normality_
    view covers only the pooled histogram/Q-Q half. Uses the SAME
    _matched_arrays fit/held_out (obs, model) pairs this module already
    uses for sensor_period_statistics -- no new computation. Unlike
    write_residual_normality_view this never needs scipy (a plain
    matplotlib boxplot), so it is never skipped for scipy unavailability.
    Reproduces validate.py's own exact layout: fit-period boxes (orange)
    at positions 1..4, a gap, then held-out boxes (blue) at positions
    5.6..8.6, x-tick labels repeating the sensor names twice, no fliers
    drawn (matching validate.py's own showfliers=False)."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fit, held_out = PERIODS['fit'], PERIODS['held_out']
    fit_residuals, held_out_residuals = [], []
    for sensor in SENSORS:
        o_fit, m_fit = _matched_arrays(history_rows, fit['variant'], sensor, fit['after_h'], fit['through_h'])
        fit_residuals.append(m_fit - o_fit)
        o_ho, m_ho = _matched_arrays(history_rows, held_out['variant'], sensor,
                                      held_out['after_h'], held_out['through_h'])
        held_out_residuals.append(m_ho - o_ho)
    n = len(SENSORS)
    positions = list(range(1, n+1)) + [n + 1.6 + i for i in range(n)]

    fig, ax = plt.subplots(figsize=(7.4, 3.2))
    bp = ax.boxplot(fit_residuals + held_out_residuals, positions=positions, widths=0.6,
                     patch_artist=True, showfliers=False)
    for i, box in enumerate(bp['boxes']):
        box.set_facecolor('#d55e00' if i < n else '#0072b2')
        box.set_alpha(0.6)
    ax.axhline(0.0, color='black', lw=0.7)
    ax.set_xticks(positions)
    ax.set_xticklabels(list(SENSORS)*2, fontsize=8)
    ax.set_ylabel('Residual, model - observed (kPa)')
    ax.set_title('Per-sensor residuals: fit 0-26h (orange) | held-out 20-26h (blue)', fontsize=9, loc='left')
    fig.suptitle('Source-protocol archive replay (not physical validation)', fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    path = output/'sensor_residuals_view.png'
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


NSE_DISPLAY_FLOOR = -4.0


def write_metrics_view(output, history_rows, protocol=None):
    """validate.py's own fig_metrics -- NRMSE (dashed line: the same
    NRMSE_PASS_PCT=15% criterion already used for source_pass_fit/
    source_pass_held_out, never a new threshold) and Nash-Sutcliffe
    efficiency by sensor, for the fit and the held-out period. Values are
    read directly from the already-computed/already-tested by_sensor
    statistics (nrmse_pct/nse), never recomputed here. NSE bars below
    NSE_DISPLAY_FLOOR are clipped to it for readability (matching the
    source's own "NSE below -4 is clipped" caption) with the true value
    annotated in text next to the bar, so no information is hidden."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    if protocol is None:
        protocol = source_hydrology_protocol(history_rows)
    by_sensor = protocol['by_sensor']
    x = np.arange(len(SENSORS))
    width = 0.35
    colors = dict(fit='#d55e00', held_out='#0072b2')

    fig, (ax_nrmse, ax_nse) = plt.subplots(2, 1, figsize=(8, 6.5), sharex=True)
    for i, period in enumerate(('fit', 'held_out')):
        values = [by_sensor[s]['periods'][period]['nrmse_pct'] for s in SENSORS]
        ax_nrmse.bar(x + (i-0.5)*width, values, width, color=colors[period], label=period)
    ax_nrmse.axhline(NRMSE_PASS_PCT, color='gray', lw=1.0, ls='--',
                      label=f'{NRMSE_PASS_PCT:g}% criterion')
    ax_nrmse.set_ylabel('NRMSE (%)')
    ax_nrmse.legend(fontsize=7.5, frameon=False)
    ax_nrmse.set_title('NRMSE by sensor', fontsize=9, loc='left')

    for i, period in enumerate(('fit', 'held_out')):
        raw = [by_sensor[s]['periods'][period]['nse'] for s in SENSORS]
        clipped = [max(v, NSE_DISPLAY_FLOOR) if v is not None else 0.0 for v in raw]
        bars = ax_nse.bar(x + (i-0.5)*width, clipped, width, color=colors[period], label=period)
        for bar_, v in zip(bars, raw):
            if v is not None and v < NSE_DISPLAY_FLOOR:
                ax_nse.annotate(f'{v:.3g}', (bar_.get_x()+bar_.get_width()/2, NSE_DISPLAY_FLOOR),
                                 ha='center', va='bottom', fontsize=7, rotation=90, color='white',
                                 xytext=(0, 3), textcoords='offset points')
    ax_nse.axhline(0.0, color='gray', lw=0.6)
    ax_nse.set_ylim(bottom=NSE_DISPLAY_FLOOR - 0.6)
    ax_nse.set_ylabel('NSE')
    ax_nse.set_title(f'Nash-Sutcliffe efficiency by sensor (values below {NSE_DISPLAY_FLOOR:g} '
                      f'clipped, true value annotated)', fontsize=9, loc='left')
    ax_nse.set_xticks(x)
    ax_nse.set_xticklabels(SENSORS)
    ax_nse.legend(fontsize=7.5, frameon=False)

    fig.suptitle('Source-protocol archive replay (not physical validation)', fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    path = output/'metrics_view.png'
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def write_parity_view(output, history_rows, protocol=None):
    """validate.py's own fig_parity -- model versus measured pore-water
    pressure. Black dashed: 1:1 line. Orange circles + solid line: fit
    (0-26h) points and their already-computed regression of model on
    observed (by_sensor[...]['periods']['fit']['slope'/'intercept'],
    never refit here). Blue triangles: held-out points (20-26h, 0-20h
    parameters) -- no regression line, matching the source (only the fit
    gets one). A sensor whose fit slope/intercept is None (zero-variance
    model series, e.g. P2) draws no regression line and says so, rather
    than fabricating one. Timing errors appear as loops around the 1:1
    line."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    if protocol is None:
        protocol = source_hydrology_protocol(history_rows)
    by_sensor = protocol['by_sensor']

    fig, axes = plt.subplots(2, 2, figsize=(8, 8))
    for ax, sensor in zip(axes.ravel(), SENSORS):
        fit, held_out = PERIODS['fit'], PERIODS['held_out']
        o_fit, m_fit = _matched_arrays(history_rows, fit['variant'], sensor, fit['after_h'], fit['through_h'])
        o_ho, m_ho = _matched_arrays(history_rows, held_out['variant'], sensor,
                                      held_out['after_h'], held_out['through_h'])
        ax.scatter(o_fit, m_fit, s=14, color='#d55e00', label='fit (0-26h)', zorder=3)
        ax.scatter(o_ho, m_ho, s=18, marker='^', facecolors='none', edgecolors='#0072b2',
                   label='held-out (20-26h)', zorder=3)

        all_vals = np.concatenate([o_fit, m_fit, o_ho, m_ho])
        lo, hi = float(all_vals.min()), float(all_vals.max())
        pad = 0.05*(hi-lo) if hi > lo else 1.0
        lo, hi = lo-pad, hi+pad
        ax.plot([lo, hi], [lo, hi], color='black', lw=1.0, ls='--', label='1:1', zorder=2)

        slope = by_sensor[sensor]['periods']['fit']['slope']
        intercept = by_sensor[sensor]['periods']['fit']['intercept']
        if slope is not None:
            xs = np.array([lo, hi])
            ax.plot(xs, slope*xs + intercept, color='#d55e00', lw=1.2,
                     label=f'fit regression (slope={slope:.2g})', zorder=2)
        else:
            ax.text(0.03, 0.95, 'fit regression undefined\n(zero-variance series)',
                    transform=ax.transAxes, fontsize=6.5, va='top', color='#555555')

        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        ax.set_aspect('equal', adjustable='box')
        ax.set_title(sensor, fontsize=9, loc='left')
        ax.set_xlabel('Measured (kPa)')
        ax.set_ylabel('Model (kPa)')
    axes.ravel()[0].legend(fontsize=6, frameon=False, loc='lower right')
    fig.suptitle('Source-protocol archive replay (not physical validation); model vs. measured, '
                 'per sensor', fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    path = output/'parity_view.png'
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def _load_openpyxl():
    """openpyxl is optional (case_report.py's own _load_openpyxl pattern,
    mirrored here): only write_pressure_chart_workbook needs it, so every
    other export in this module must keep working with it uninstalled.
    Call this before any output is created, so a missing dependency
    leaves nothing behind."""
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError('write_pressure_chart_workbook requires the optional openpyxl package, '
                          'which is not installed.') from exc
    return openpyxl


def write_pressure_chart_workbook(output, history_rows):
    """validate.py's own native-chart Excel workbook (`<case>_validation_
    data.xlsx`'s Pressure_timeseries sheet plus its per-sensor ScatterChart
    on a separate Charts sheet) -- reproduced with REAL openpyxl chart
    objects bound to this sheet's own cells, not a PNG image, and no new
    computation: the exact same OBSERVATION_VARIANT/FIT_VARIANT/
    CAL_HELD_OUT_VARIANT series every statistic and figure in this module
    already uses, over the full (unwindowed) record. The split-calibrated
    model's own prediction already extends through 26h (see
    PERIODS['held_out'], which slices the SAME 'split' variant to
    (20,26]h), so measured/fit/cal genuinely share one 0-26h time axis --
    asserted explicitly below, never assumed, so a future variant with a
    gap fails loudly here rather than silently misaligning a row.
    Mirrors validate.py's own chart construction line for line: a
    ScatterChart per sensor, no markers, explicit series titles, the
    shared time column as x, stacked vertically on one Charts sheet."""
    openpyxl = _load_openpyxl()
    from openpyxl.chart import Reference, ScatterChart, Series
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Pressure_timeseries'
    series_labels = ('Measured', 'Model fit 0-26h', 'Model cal 0-20h')
    header = ['time_h']
    for sensor in SENSORS:
        header += [f'{sensor}_{suffix}' for suffix in ('measured', 'model_fit_0_26h', 'model_cal_0_20h')]
    ws.append(header)

    per_sensor, shared_times = {}, None
    for sensor in SENSORS:
        obs = _series(history_rows, OBSERVATION_VARIANT, sensor)
        fit = _series(history_rows, FIT_VARIANT, sensor)
        cal = _series(history_rows, CAL_HELD_OUT_VARIANT, sensor)
        times = tuple(t for t, _ in obs)
        if tuple(t for t, _ in fit) != times or tuple(t for t, _ in cal) != times:
            raise ValueError(f'{sensor}: observation/fit/cal time grids differ; cannot share one time column.')
        if shared_times is None:
            shared_times = times
        elif times != shared_times:
            raise ValueError('Sensors do not share a common time grid; cannot build one shared-axis sheet.')
        per_sensor[sensor] = (dict(obs), dict(fit), dict(cal))

    for t in shared_times:
        row = [t]
        for sensor in SENSORS:
            obs_d, fit_d, cal_d = per_sensor[sensor]
            row += [obs_d[t], fit_d[t], cal_d[t]]
        ws.append(row)

    n = len(shared_times)
    charts = wb.create_sheet('Charts')
    for i, sensor in enumerate(SENSORS):
        chart = ScatterChart()
        chart.title = f'{sensor}: pore-water pressure'
        chart.x_axis.title, chart.y_axis.title = 'Time (h)', 'u (kPa)'
        chart.height, chart.width = 7.5, 14
        x_ref = Reference(ws, min_col=1, min_row=2, max_row=n + 1)
        for j, label in enumerate(series_labels):
            col = 2 + i*3 + j
            y_ref = Reference(ws, min_col=col, min_row=2, max_row=n + 1)
            series = Series(y_ref, x_ref, title=label)
            series.marker.symbol = 'none'
            chart.series.append(series)
        chart.x_axis.delete, chart.y_axis.delete = False, False
        charts.add_chart(chart, f'A{1 + i*16}')

    path = output/'pressure_timeseries_workbook.xlsx'
    wb.save(path)
    return path


def _assert_disjoint_from_config(output, config_path):
    """Mirrors external_cases.new_output's / case_report._assert_disjoint's
    / a1_calibration_objective._assert_disjoint_from_config's own
    disjointness condition, applied here to the --config file itself."""
    config_path = Path(config_path).resolve()
    if output == config_path or config_path in output.parents or output in config_path.parents:
        raise ValueError('Output directory and --config file must be disjoint.')


def build_and_save_report(config, output):
    """config's optional xlsx (default False) gates
    write_pressure_chart_workbook only: openpyxl is an optional dependency
    (case_report.py's own --xlsx pattern, mirrored here), so the baseline
    export (xlsx not requested) must keep working with it uninstalled --
    never unconditional, which would repeat the exact mandatory-optional-
    dependency regression this project already fixed once for scipy (see
    SCIPY_UNAVAILABLE_REASON). When xlsx=True IS requested, a missing
    openpyxl must fail this export loudly (via _load_openpyxl's own
    ValueError), before effective_config.json/report.json ever claim a
    completed export -- never silently finish without the requested
    file."""
    report = run_task(config)
    run_dir = Path(config['run']).resolve()
    _, history_rows = load_run(run_dir)
    xlsx = config.get('xlsx', False)
    if xlsx:
        _load_openpyxl()  # readiness before any output exists: fail now, create nothing (case_report.py's own pattern)
    output = new_output(output, source=run_dir)
    effective_config = dict(run=str(run_dir), case_id=report['case_id'],
                             bootstrap_seed=report['protocol']['bootstrap_seed'], xlsx=xlsx)
    write_json(output/'effective_config.json', effective_config)
    write_json(output/'report.json', report)
    write_csv_table(output, report['protocol'])
    write_markdown_summary(output, report)
    write_pressure_period_view(output, history_rows)
    write_residual_normality_view(output, history_rows)
    write_sensor_residuals_view(output, history_rows)
    write_metrics_view(output, history_rows, protocol=report['protocol'])
    write_parity_view(output, history_rows, protocol=report['protocol'])
    if xlsx:
        write_pressure_chart_workbook(output, history_rows)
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
