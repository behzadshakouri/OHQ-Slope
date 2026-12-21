# Bounded native wet-start history: qualification failure

### N3g11e native wet-start history — failed numerical gates, 21 December 2026

The single planned50step native synthetic wet-start history completed, Full/
refresh/FD1e-6 verified, no time cuts/increases, first activezero cap at step33
matching retained nonlinear BE. Original source nodal rain/caps and nonlinear
material retained; initial suction-0.02m is synthetic, not fitted source initial.
Only observations and a physical_flow diagnostic were added to qualified wet
JSON; a saved structural proof confirms no equation changes. No new reference
integration, refinement or retry.

The history is NOT qualified. Volumetric-water error9.195e-11 exceeds1e-11;
reaction-vs-BE error6.118e-7m³/day exceeds1e-8. Head and K interval gates also
fail. Raw point-head error9.195e-8m is retained. Thresholds are unchanged.
Constitutive forward-water/K, independent flow law, actual rain, constraints,
nonnegative reaction/cap and controller gates pass. Physical global mass
2.843e-14m³ and cumulative local ledger7.520e-12m³ pass, illustrating that good
conservation alone does not establish the required state/reaction accuracy.

A bounded offline scan of preserved50steps finds first failed water step4/node35,
as that free node crosses into positive pressure. Local BE rate defect
9.896e-6m³/day vs physical-output subtraction-ulp estimate3.906e-12m³/day;
worst local defect1.016e-5m³/day at step31/node37. Largest reaction discrepancy
is step33/node0, while its contemporaneous local defect is much smaller; error
history matters. Candidate System.cpp:2760–2785 permits per-block acceptance
when the relative Newton update is <=1e-10*abs(state), even if its balance target
fails. Saved final Newton update vectors are unavailable, so early small-update
acceptance/conditioning is a supported hypothesis, not proven causation.

All native inputs/logs/details/raw histories/comparisons/failed criteria and
Failure_attribution.json are preserved. Original61files and source/object/
profile/retained/registration/binary hashes and production pins pass. Reusable
history gate is committed as a failed-qualification detector; N3g11e remains open.

Next N3g11e-diagnostic: bound an offline tangent-correction/error-history analysis
or a single-step Newton-vector diagnostic at the first failed step before any
settings/equation/source change or suite rerun. Check whether required physical
corrections fall below the native small-update stop scale and separate accumulated
error from cap reaction error. Do not relax water/reaction/head/K gates, promote
the candidate or run refinement while this is unresolved. Synthetic antecedent,
exact complementarity and source lagged active set remain distinct; spatial/
material/full-duration/N2d0.004754748m/observations/mechanics/FS remain open.
No engine/app/pin/manuscript promotion or push; supervisor active.

Evidence in Dropbox Progress/46_A1_Native_Wet_Start_History_2026-12-21: Plan.json, native/summary.json and failure.json, numerical_review.json, raw_observations.txt, comparison_partial.json, solution_details.txt and Failure_attribution.json. scripts.a1_wet_history deliberately exits unsuccessfully when any planned gate fails. Do not reinterpret solver completion as qualification.
