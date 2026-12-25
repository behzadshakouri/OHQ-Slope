# Step-scaled mixed JSON crossing-positive BE control

### N3g11k crossing-positive step-scaled control — passed, 24 December 2026

A freshly manufactured crossing-positive two-cell control, built from the same
verification-plan formula as the qualified negative-critical case (phase57
reference history, phase13 registration, `history[31]['pressure_m'][35]` as
the donor target), now passes its first coupled near-saturation transient
control with the same step-scaled row profile. Only the two algebraic
retention row times were set to `nominaldt` (not `1day`) at render time, with
two observations verifying the effective row times; physical inputs,
template, conductance derivation and all original acceptance gates are
otherwise unchanged. The successful negative-critical case was not rerun or
modified.

Manufactured target heads are `[3.66840676488277e-05, 0.0049981414581628855] m`,
transferred water `3.717083674229192e-10 m^3`, conductance
`1.3493447922527093 m^2/day`, same `dt=5.552264338147482e-08 day` and same
initial heads/volumes as the qualified negative case (cross-checked byte-for-
byte against phase64's `negative_critical/manufactured.json`).

The native step completed in 13 Newton iterations. Against the independent
80-digit BE root, maximum head error is `9.18e-14 m` (limit `1e-8`); global
water difference is `0`, maximum local ledger error `1.89e-17 m^3`, physical
BE rate defect `3.40e-10 m^3/day` (limit `1e-8`), and Darcy-flow error
`8.67e-19 m^3/day` pass. Retention, forward K, coordinate-water/direct-head
and auxiliary-flow errors are `0` at reported precision. Reference bracket
width `1.00e-15 m` and residual `9.94e-15 m^3/day` pass. All original
settings, positivity and effective-row-time gates pass; no head clipping,
curve regularization or gate waiver occurred.

All 61 originals, prior failed64/58/62 evidence, source/object/binary/
profile/cache hashes and production pins pass. One native step and one
scalar reference root ran; no full94, history, engine/app/manuscript change,
external message or push. The negative and crossing-positive step-scaled
controls are now both qualified; full-slope static coupling and experimental
validation remain open.

A pre-existing path drift was found and fixed: the Dropbox evidence root was
renamed from `RSNZ paper` to `RSNZ paper (OHQ - Slope)` after phase65 was
recorded, so phase65's retained-file provenance still carries absolute paths
under the old name. A compatibility symlink `~/Dropbox/RSNZ paper ->
~/Dropbox/RSNZ paper (OHQ - Slope)` was added so historical integrity chains
resolve; no provenance content was altered or regenerated.

Next: assess full94 static coupling and explicit zero-cap/release controls
before any application-history retry. Source-initial/full-duration/spatial/
N2d/second-fit/observations/mechanics/FS gates remain open; supervisor
active.

Software: `scripts.a1_mixed_scaled_step_positive` manufactures the
crossing-positive endpoint directly from phase13 registration + phase57
reference history (reusing the unchanged `hydrology.a1_mixed_pair.render`
and `scripts.a1_mixed_pair_control.assess`), applies the row-time scaling at
render time, and runs one native integration. Evidence: Dropbox
`Progress/67_A1_Mixed_Crossing_Positive_Control_2026-12-24/native/{provenance.json,manufactured.json,input_equivalence.json,native.log,raw_observations.txt,numerical_review.json,summary.json}`.
This remains a research verification profile, not an app or production-engine
change.
