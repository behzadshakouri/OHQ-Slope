# Homogeneous native time refinement: first attempt failed

### N3g11h native refinement — blocked by native400, 21 December 2026

The bounded homogeneous native400 attempt failed. Its first nonuniform accepted
step is 31 (dt=1.11045287e-08 day, versus 5.55226433815e-08 nominal).
The earliest unsuccessful Newton attempt starts at t=1.6656793e-06 day,
uses dt=5.55226433815e-08 day and reaches 101 logged iterations;
its final maximum-residual node is 35. The partial solution log explicitly records the iteration-limit rejection and
reduction to 0.2 of the nominal step. NRLOG/NRVEC/ITERLOG timing is internally
consistent; raw timestamps are unavailable.
The trace identifies a convergence/retry problem; finite-difference conditioning
is a hypothesis requiring separate evidence, not an established cause.

The log retains 87 accepted ITERLOG entries, 10
rejected Newton attempts and one final interrupted attempt. The last logged
accepted time is 1.7110715e-06 of 2.22090573526e-05 day. The process reached
its 545-second timeout while Newton was active; the configured engine allowance
was 540 seconds. The engine did not finalize raw observations or a completion
summary. The first 30 ITERLOG entries have the nominal cadence, but their
full physical states, prefix accuracy, local/global conservation and uniform400
matched-reference accuracy cannot be evaluated from these traces. Missing raw
outputs were not reconstructed. Native400 and native temporal refinement are
**not qualified**; native800 was not launched and no references were recomputed.

Same isolated engine15f2cd3, water state stop1e-15, FD1e-8, reaction origin100,
Full/refresh and cost upper100 were retained. Input equivalence independently
confirms only initial dt, execution allowance and output paths changed from55;
physical components/initial state match byte-for-byte. All61 originals and
candidate/source/object/binary/profile/registration/cache hashes and production
pins pass. Available partial solution details, failed inputs, traces and the timeout
record are preserved. The final interrupted attempt is distinguished from
rejected attempts; the initial audit and its source are retained before this
recording correction. No native/reference solve was repeated. Phase55 native200 and phase57 precise references remain qualified;
no tolerance, equation, engine pin, manuscript or prior result was changed.

A single read-only parser control on retained phase55 native200 also passes:
200 accepted attempts, no rejection/interruption, raw timestamp reconciliation,
water error8.200e-15 and reaction error6.739e-9 m³/day against precise200. This
exercises the available-raw branch without repeating a simulation; phase58 raw
outputs remain unavailable. See retained55_audit_control/summary.json.

Next N3g11h-diagnosis: save a bounded offline conditioning/derivative audit at the
cached precise400 states bracketing the first failure, including node35 storage
branch/near-zero inverse sensitivity and full spatial/controller Jacobian.
Compare the current1e-8 secant with the independent pressure Jacobian/capacity
mapping where differentiable; report finite-radius behavior at zero separately.
Inspect the exact native failure reason before proposing a numerical change.
No full-history rerun, new engine, tolerance relaxation or FD sweep is authorized
by this failed attempt. A subsequent single-step replay, if needed, requires its
own saved finite scope and causal acceptance criteria. Other source-initial/full-
duration/spatial/material/N2d/second-fit/observations/mechanics/FS gates remain
open. No push or external message; supervisor remains active.

Evidence: Dropbox Progress/58_A1_Homogeneous_Native_Time_Refinement_2026-12-21/{Plan.json,Failure_diagnostic_plan.json,native/failure.json,native/native_400/,attempt_review/}. scripts.a1_homogeneous_native_time stops before800 on failure; scripts.a1_wet_attempt_audit is read-only and performs no native/reference integration.
