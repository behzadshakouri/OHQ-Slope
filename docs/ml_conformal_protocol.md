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
(50%), `calibration` (25%) or `test` (25%) by an i.i.d. shuffle, which split
conformal prediction's marginal-coverage guarantee requires. `SEED`, the
ranges, and the split fractions are frozen: changing them after seeing a
result needs its own recorded justification, not a silent edit.
`assert_frozen_protocol_unchanged` re-derives the set from its own seed and
checks it matches, so silent drift is caught, not assumed absent.

## CQR scaffolding

`knn_quantile_surrogate` is a deliberately simple k-nearest-neighbour quantile
regressor -- a placeholder so the conformal/evaluation code has something
concrete to run against. The paper's own eventual surrogate choice is a
separate, future decision; swapping it in later does not require touching the
CQR or metric code, only the function that produces calibration/test quantile
predictions. `conformalize_cqr` implements split-CQR (Romano, Patterson &
Candès 2019): it inflates (or shrinks) the surrogate's predicted interval by
the `(1-alpha)(1+1/n)`-quantile of calibration-set conformity scores, giving a
distribution-free marginal coverage guarantee regardless of how good the base
quantile surrogate is. `picp`, `mpiw`, and `interval_score` (Gneiting & Raftery
2007) are the evaluation metrics named in the priorities review.

## Smoke test

`run_smoke_test` repeats the noise draw + fit + evaluate cycle (scenario
params/split held fixed, only the synthetic noise redrawn) and reports mean
metrics over the repeats -- a single draw at this sample size is too noisy to
validate a marginal-coverage guarantee on its own.
`tests/test_ml_conformal.py::SmokeTestMarginalCoverage` checks the
conformalized PICP lands within 0.04 of the nominal target (0.90 for
alpha=0.10); run it with
`python3 -m unittest discover -s tests -p test_ml_conformal.py -v`.

## What this is not

Not a trained surrogate for this project's actual hydrology, not a fitted
calibration, and not a physical-validation claim. No sklearn or other new
dependency -- numpy only, matching what this repo already uses elsewhere.
