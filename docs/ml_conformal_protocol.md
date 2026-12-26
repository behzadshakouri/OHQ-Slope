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
