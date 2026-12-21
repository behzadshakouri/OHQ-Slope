# Stable physical-water increment reference controls

### N3g11g precise reference functional controls — passed, 21 December 2026

Reference-only stable water increments and analytic pressure Jacobian pass bounded
controls without changing physical constitutive/flux/cap equations or any native
engine. log1p/expm1 evaluate retention increments before subtracting bulk water;
compressible increment is Ss*(positiveh-positiveoldh). Forward ElementLaw W/K/F
remain unchanged. Head Jacobian includes gravity and all3vertex K derivatives.
The declared A1domain has n*m>1; at zero, the right storage branch is selected
while activezero heads are fixed. No classical inverse-water Jacobian atzero,
general parameter-domain or nonlinear uniqueness claim is made.

26increment pairs across bothfits agree with80digit Decimal/exact-binary inputs
to max relative4.477e-16. Naive bulk subtraction loses10nonzero increments.
Eight head-Jacobian controls agree with independent five-point differences to
1.444e-9relative; original negative analytic/positive constant-K operators agree
to2.492e-16 and column conservation2.375e-16relative. Manufactured mixed-sign/
activezero root passes head1.987e-14m, water1.111e-16m³, reaction1.445e-13m³/day.
Independent positive-QP limit agrees head1.591e-15m/reaction6.484e-13m³/day;
its rate residual2.407e-12m³/day. Exactly2reference root controls, no histories.

New reference internal stop is explicitly2e-11m³/day (old2e-9 retained), with
unchanged physical acceptance1e-8 and original mass/cap/complementarity gates.
Scanning350cached old50/100/200steps without re-solving gives stable-balance
max1.175e-9/1.899e-9/2.161e-9m³/day, still inside original physical gate. Naive
versus stable storage-rate differences reach5.807e-10/1.099e-9/1.976e-9m³/day.
Those old roots do not meet the new internal stop and are not relabeled. This
quantifies the reference precision issue before smaller dt is attempted.

All61originals, source/profile/registration/cached-history hashes and production
pins pass. Existing55native200qualification against its original reference is
retained; no native result or manuscript was changed. The1mm pressure-resolution
gate remains open; functional reference controls are not physical validation.

Next N3g11g-refinement: predeclare exactly three more-precise reference histories
200(compatibility/precision audit),400and800 on the same full-fit synthetic case.
Use the qualified stable increment/head-Jacobian/internal2e-11 method, bound
per-step/global physical checks and preserve every failed artifact. Compare new200
against old200and retained55native200 before400/800; require original matched-
reference water/reaction/head/K gates and record any reference-driven discrepancy.
Only then assess200/400/800self-convergence and the unchanged provisional1mm
pressure criterion. Do not run native400/800 or rerun passednativecases; no
unbounded grid sweep. Source-initial/full-duration/boundary/spatial/material/N2d/
second-fit/release/observations/mechanics/FS remain open; no promotion, messages
or push; supervisor active.

Evidence in Dropbox Progress/56_A1_Precise_Reference_Controls_2026-12-21: Plan.json, controls/provenance.json/summary.json, scalar.json, Jacobians.json, roots.json and cached_balance.json. scripts.a1_precise_reference_controls performs no native or whole-history solve. The80digit check applies to increment arithmetic; forward residual evaluation remains the existing double-precision law.
