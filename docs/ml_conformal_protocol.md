# ML/conformal scenario protocol and CQR scaffolding (offline, no engine dependency)

`validation/ml_scenario_protocol.py` and `validation/ml_conformal.py` implement
the frozen scenario/parameter/train-calibration-test split protocol and the
conformalized-quantile-regression (CQR) evaluation scaffolding for the paper's
ML/conformal contribution (priority 5 in
`Status_review_after_Claude_2026-12-25.md`). Per that review: "Protocol/
evaluation infrastructure can proceed in parallel; numerical claims need a
qualified forward case." Full94 native coupling (priority 1) is not qualified
yet, so this module is tested only against a synthetic placeholder target
(`synthetic_target`), never against real OHQ/GeoStudio output. No claim about
this project's own soil, slope, or paper results follows from this module.

## Scenario protocol

`build_scenario_set(n_scenarios, seed)` draws a Latin hypercube over
`PARAMETER_RANGES` (K_sat, theta_sat, a rainfall-intensity multiplier, and
initial head -- ranges chosen from values already in active discussion this
week, not claimed as calibrated priors) and assigns each scenario to `train`
(50%), `calibration` (25%) or `test` (25%).

**Exchangeability, stated precisely** (Codex phase113 review corrected an
earlier overclaim here): the scenarios themselves are a space-filling LHS
design, not an i.i.d. sample -- LHS stratifies each parameter dimension on
purpose, so draws are dependent by construction. What split-CQR's
marginal-coverage guarantee actually needs is that calibration and test
*scores* be exchangeable; that holds here because, conditional on this one
fixed design, the train/calibration/test labels are assigned by a uniformly
random shuffle, so every equal-size calibration/test partition of these
particular scenarios is equally likely. This says nothing about robustness
to a shifted design (a different rainfall or moisture regime, say) or about
conditional (as opposed to marginal) coverage -- those remain open and are
not established by this scaffold.

`SEED`, the ranges, and the split fractions are frozen: changing them after
seeing a result needs its own recorded justification, not a silent edit.
`assert_frozen_protocol_unchanged` re-derives a given scenario set from its
own seed and checks both the parameters and the exact per-scenario split
membership (not merely split category counts, which a swapped pair of
labels would still pass), so silent drift in a particular set is caught,
not assumed absent.

That regenerate-and-compare check alone cannot catch every kind of drift,
though: it rebuilds using whatever `SEED`/`PARAMETER_RANGES`/`N_SCENARIOS`/
`SPLIT_FRACTIONS` currently are, so if those module-level values
themselves were silently edited, a scenario set built after the edit would
regenerate identically to itself and pass -- the edit would never be
visible to this check (Codex follow-up review,
`Progress/116_Codex_ML_Correction_Review_2026-12-26`).
`assert_frozen_protocol_unchanged` therefore also calls
`assert_configuration_matches_frozen_manifest`, which compares the live
configuration against `validation/frozen_protocol_manifest.json` -- a file
written once, independently of the code, when the protocol was first
established -- so an in-code configuration edit is caught even though a
freshly-built scenario set would otherwise agree with itself.

**Generic reproducibility helper vs. strict canonical-study verifier**
(Codex follow-up review, `Progress/117_Codex_PWP_v2_Review_2026-12-26`).
`assert_frozen_protocol_unchanged` accepts *any* scenario_set that
reproduces itself from its own stated seed/size -- including a small test
fixture (`n_scenarios=40, seed=17`, say, as several unit tests use). That
is correct for what it claims (the set IS reproducible) but it does not
mean such a set is the paper's actual 500-scenario, `seed=20261226`
canonical study design; conflating the two would let a non-canonical set
be certified as if it were the frozen study. Two additions keep these
distinct:

- `validation/canonical_scenario_design_v1.csv`, produced once by
  `export_canonical_design()`: every one of the 500 canonical scenarios,
  with a stable `scenario_id` (0-based array position), its four
  parameters, and its split label, in a human-readable, persisted form --
  not only ever regenerated live. Its sha256 and path are recorded in
  `frozen_protocol_manifest.json` alongside a `protocol_version` tag and
  `generator` name/version.
- `assert_canonical_design_unchanged()` checks that file two ways: against
  its own recorded digest (catching direct tampering of the exported
  file), and against a *fresh* regeneration from the live
  `build_scenario_set`/`latin_hypercube` code at the canonical seed/size
  (catching a silent algorithm-level change even when every configuration
  constant is untouched -- a gap no amount of comparing two live
  regenerations to each other can close; verified with a test that tweaks
  `latin_hypercube` by one part in a million under an otherwise-identical
  configuration and confirms the mismatch is caught).
- `assert_is_canonical_study_design(scenario_set)` is the strict verifier:
  it rejects outright any scenario_set whose `seed` or scenario count
  doesn't match the manifest's recorded canonical values (closing the
  exact gap Codex's probe demonstrated -- a self-consistent 40-row,
  seed=17 design must not pass as "the" canonical study), then checks its
  actual content against the persisted canonical export.

Use `assert_frozen_protocol_unchanged` for routine reproducibility checks
on any scenario_set (tests included); use `assert_is_canonical_study_design`
only when the claim being made is that a given set IS the paper's frozen
study design.

**Supplying a custom manifest_path is validated at every layer, not
assumed.** (Codex follow-up review,
`Progress/118_Codex_Canonical_Manifest_Review_2026-12-26`.) An earlier
version of `assert_canonical_design_unchanged(path=..., manifest_path=...)`
called `assert_configuration_matches_frozen_manifest()` with no argument,
so it always validated the repository's *default* manifest regardless of
what `manifest_path` the caller supplied -- a copied manifest with a
deliberately wrong `protocol_version`/`parameter_units` was wrongly
accepted, because that mismatch was never actually checked against. It
also defaulted its CSV `path` independently of `manifest_path`, rather
than resolving it from the given manifest's own `canonical_design_path`
field. Both are fixed: `manifest_path` is forwarded to
`assert_configuration_matches_frozen_manifest`, and when `path` is not
given explicitly it is resolved relative to `manifest_path` -- so a
caller validating a custom manifest gets that manifest's configuration
and that manifest's design file checked, not the repository's default
pair by accident.

**`export_canonical_design` refuses to silently clobber a different
existing design.** The same review found that calling it twice at the
same path with different `n_scenarios`/`seed` silently replaced the
first export with the second, mode `'w'` giving no warning. It now reads
any existing file first and raises `FileExistsError` if the content
would change, unless `overwrite=True` is passed explicitly; re-exporting
the identical design is still a silent no-op, proven byte-identical
before any write -- not a textual comparison, since `csv.DictWriter`'s
`\r\n` line terminator does not survive a `read_text()` round-trip
(`read_text()`'s universal-newline translation collapses it to `\n` on
read even though the bytes on disk are untouched), which would otherwise
make every re-export of the same design look spuriously different.

**Scope.** The scaffold currently carries one scalar target per
four-parameter scenario row -- adequate for this synthetic placeholder, but
it does not yet enforce a rainfall-history/trajectory/family grouping or a
leakage check. Before a real FS(t) trajectory data adapter is qualified,
that grouping and leakage check need to be designed, and it must be decided
explicitly whether the eventual coverage claim is pointwise-marginal,
scenario-level, or simultaneous-trajectory coverage -- this scalar-row
scaffold's coverage result establishes none of the three beyond itself.

## CQR scaffolding

`knn_quantile_surrogate` is a deliberately simple k-nearest-neighbour quantile
regressor -- a placeholder so the conformal/evaluation code has something
concrete to run against. It is a lazy learner with no separate model-fit
step (it just stores the training arrays); the smoke test's timing fields
(`calibration_query_seconds_mean`, `test_query_seconds_per_batch_mean`) time
its per-batch quantile *query* cost, not a fit -- there is no paired
forward-solver runtime or surrogate-speed comparison in this scaffold yet.
The paper's own eventual surrogate choice is a separate, future decision;
swapping it in later does not require touching the CQR or metric code, only
the function that produces calibration/test quantile predictions.

`conformalize_cqr` implements split-CQR (Romano, Patterson & Candès 2019):
it inflates (or shrinks) the surrogate's predicted interval by the
`(1-alpha)(1+1/n)`-quantile of calibration-set conformity scores -- exactly,
using the one-based rank `k = ceil((n+1)(1-alpha))` and the k-th smallest
score (not an approximation via a fractional level passed to
`numpy.quantile`, which uses a different index and previously gave the
wrong rank -- Codex phase113 review). When `k` exceeds the number of
calibration points, the correction is unbounded (`+inf`, i.e. an
infinitely wide, trivially-covering interval), raised explicitly rather
than silently clipped to the largest available score. `cal_lo`, `cal_hi`,
`cal_y` must be equal-length, finite, with `cal_lo <= cal_hi`; `alpha` must
be in `(0, 1)` -- all validated, not assumed.

**Empty/inverted intervals.** A sufficiently negative correction can invert
a query interval (`lo > hi`); this is a legitimate output of the
construction, not an error. The policy, applied consistently by `picp`,
`mpiw` and `interval_score`: `picp` never counts an inverted interval as
covering (and never drops it from the denominator -- `(y>=lo)&(y<=hi)`
already cannot hold when `lo>hi`); `mpiw` clips each point's width at 0
before averaging, so an empty set reports zero size, never a negative one;
`interval_score`'s width term is clipped the same way, but its miss-penalty
terms use `lo`/`hi` exactly as given (never reordered), so an inverted
interval is scored as a large miss, not hidden inside a small or negative
number. A conservative, non-shrinking treatment of empty sets is a
different, separately-documented method, not an invisible variant of this
one. Gneiting & Raftery's properness result is proved for ordered
intervals only; the inverted-interval treatment above is a reasonable,
explicit extension for this scaffold, not itself a proven proper scoring
rule in that case (Codex follow-up review,
`Progress/116_Codex_ML_Correction_Review_2026-12-26`).

`picp`, `mpiw`, and `interval_score` (Gneiting & Raftery
2007) are the evaluation metrics named in the priorities review.

## Smoke test

`run_smoke_test` repeats the noise draw + evaluate cycle (scenario
params/split held fixed, only the synthetic noise redrawn) and reports mean
metrics over the repeats -- a single draw at this sample size is too noisy to
validate a marginal-coverage guarantee on its own.
`tests/test_ml_conformal.py::SmokeTestMarginalCoverage` checks the
conformalized PICP lands within 0.04 of the nominal target (0.90 for
alpha=0.10); run it with
`python3 -m unittest discover -s tests -p test_ml_conformal.py -v`.

This is a qualitative sanity check, not proof of correctness -- the exact
rank/insufficient-n/split-freeze/empty-interval regression tests above are
the correctness evidence. All repeats share one fixed covariate design (the
same params and the same train/calibration/test split), so the cross-repeat
spread the result reports (`picp_std`, and `picp_sem_same_design_repeats_only
= picp_std/sqrt(n_repeats)`) is a conditional-design smoke test, not a
theorem check over new designs, and understates the true design-level
uncertainty a full redraw of params+split would show. With the exact rank
(this review's fix), a typical run lands around 0.875 mean conformalized
PICP against a 0.90 target (it was around 0.884 under the previous,
slightly-too-conservative rank bug -- the exact rank gives a tighter,
less-conservative correction, so this drop is the expected direction, not a
regression); that gap is not asserted here to be "pure sampling noise" -- it
is within the test's stated 0.04 tolerance, and the reported SEM is offered
so a reader can judge the gap's size themselves, not as a substitute for
that judgment. The 0.04 tolerance was not loosened in response to this
review or any other observed run; it was already wide enough to cover both
the old and the corrected value.

## What this is not

Not a trained surrogate for this project's actual hydrology, not a fitted
calibration, and not a physical-validation claim. No sklearn or other new
dependency -- numpy only, matching what this repo already uses elsewhere.
