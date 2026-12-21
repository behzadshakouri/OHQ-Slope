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


### N3g11g reference refinement — passed, 21 December 2026

Exactly 1,400 new reference steps (200, 400 and 800) pass the predeclared stable-
increment/head-Jacobian controls, internal balance stop 2e-11 m³/day and unchanged
physical gates. Maximum balance residuals are 1.919e-11, 1.975e-11 and 1.902e-11
m³/day; cumulative physical-water errors stay below 1.451e-15 m³. The synthetic
40-node full-fit wet-start case, rainfall, caps and duration remain unchanged.
No native simulations or engine changes were performed in this phase.

The new and retained old 200-step references differ by 3.018e-15 in volumetric
water, 1.605e-9 m³/day in reaction and 3.157e-11 m in head; inherited water-based
head and conductivity bands pass. Before proceeding to finer references, cached
phase55 native200 was audited against the new precise reference: water error
8.200e-15, reaction error 6.739e-9 m³/day (limit 1e-8), raw head error 2.650e-10 m.
All original matched-BE gates pass; the previous artifacts are preserved.

Nested reference water differences are 1.180207412e-6 (200–400) and 6.364656804e-7
(400–800), giving ratio 1.854314299, above the scoped 1.6 gate. Head differences
are 1.142150 mm and 0.905978 mm; head ratio 1.260680875. The provisional finest-
intergrid 1 mm criterion now passes **for this reference case**. The finest head
maximum occurs at node0, t=1.415827406e-5 day; water maximum at node35,
t=4.441811471e-7 day. These are intergrid differences, not a continuous-error
bound, a demonstrated asymptotic head order or physical validation.

All 61 original files, source/object/binary/profile/registration/cache hashes and
production pins pass. JSONL accepted-state records match all final histories;
temporal differences were recalculated independently from retained output. The
runner's initial parse error was corrected before any solve; no scientific run
was repeated or acceptance tolerance relaxed. Old failed cases remain retained.

Next N3g11h: predeclare a bounded homogeneous-candidate native400 then native800
comparison against these precise references, reusing qualified phase55 native200.
Use the same isolated engine15f2cd3, water stop1e-15, reaction origin100, FD1e-8,
verification cost upper100 and all original physical/numerical criteria. Require
an exact uniform raw grid and effective settings, stop at the first failed gate,
preserve NR diagnostics and bound runtime before launch. Compare qualified
200/400/800 differences with their references; apply the same scoped water ratio
and provisional 1 mm head target. Do not rerun qualified200, create more reference
grids or promote a production/app pin. Native finer grids, source-initial/full-
duration/boundary/spatial/material/N2d/second-fit/release/observations/mechanics/FS
remain open. No manuscript changes, external messages or push; supervisor active.

Evidence: Dropbox Progress/57_A1_Precise_Reference_Refinement_2026-12-21/reference/{provenance,summary}.json, per-grid histories, legacy200_compatibility.json and retained_native55_review/. Reproduce with scripts.a1_precise_time_reference using the saved Plan.json paths.
