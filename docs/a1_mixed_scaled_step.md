# Step-scaled mixed JSON negative BE control

### N3g11k step-scaled negative BE control — passed, 21 December 2026

The mixed JSON profile now passes its first coupled near-saturation transient
control. Exactly one negative-critical two-cell step completed in12 Newton
iterations at the requested uniform dt5.552264338e-8 day, using the same64
physical case, constants, seed, conductance and all original acceptance gates.
Only the two algebraic retention row times changed from1day to nominaldt; two
observations verified the effective row times. Input/template equivalence is
byte-checked apart from those lines, output paths and observations. This is
numerical row scaling with unchanged physical equations, not a tolerance change.

Against the independent80-digit BE root using actual parsed seed constants,
maximum head error is2.099e-9 m (limit1e-8); reported water values match the rounded
reference. Global water difference0, maximum local ledger error7.661e-18 m³,
physical BE rate defect1.380e-10 m³/day (limit1e-8), and Darcy-flow error1.695e-21
m³/day pass. Retention, forward K, coordinate-water/direct-head and auxiliary-flow
errors are0 at reported precision. All original settings and positivity gates
pass; no head clipping, curve regularization or gate waiver occurred.

The reference head bracket width1.001e-15 m and rate residual9.734e-19 m³/day
pass. Actual metadata are available here, unlike failed64. The final logged
normalized residual is7.679e-7, while dxnorm/Xnorm is about5.423e-16: the native
small-update policy is material to the exit. Physical/reference accuracy was
checked independently rather than inferred from this stopping flag. This one
control does not prove general convergence, refinement order or physical validity.

All61 originals, prior failed64/58/62 evidence, source/object/binary/profile/
cache hashes and production pins pass. One native step and one scalar reference
root ran; no positive case, full94, history, engine/app/manuscript change,
external message or push. Scalar63 and this negative BE control are qualified;
full slope and experimental validation remain open.

Next: predeclare one crossing-positive control with this same step-scaled row
profile and original physical/reference/head gates, using the already specified
positive target and manufactured conductance from the verification plan. Do not
change the successful negative case or rerun it. Then assess full94 static
coupling and explicit zero-cap/release controls before any application-history
retry. Source-initial/full-duration/spatial/N2d/second-fit/observations/mechanics/
FS gates remain open; supervisor active.

Software: scripts.a1_mixed_scaled_step copies the exact failed64 input, adds two row-time settings and observations, and reuses the unchanged renderer/auditor/console. Evidence: Dropbox Progress/66_A1_Mixed_Step_Scaled_Control_2026-12-21/{Plan.json,native/input_equivalence.json,native/provenance.json,native/summary.json,native/independent_reference.json,native/native.log,native/raw_observations.txt}. This remains a research verification profile, not an app or production-engine change.
