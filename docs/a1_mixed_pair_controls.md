# Coupled mixed JSON BE controls: first attempt failed

### N3g11k coupled mixed BE control — first case failed, 21 December 2026

The first closed two-cell negative-critical one-step control failed in the native
solver; the crossing-positive case was not launched. The first rejection at t=0
was "Error kept increasing" after17 Newton iterations, reducing the requested
dt5.552264338e-8 day to0.2 of that value. Later retries reached101 iterations and
rank-failure diagnostics. The completed failed console call retained10 Newton
attempt traces, one internal accepted-step trace and26 reported time reductions;
none constitutes the required successful uniform one-step control.

The raw export contains29 initial-placeholder-only series. Actual parsed seed
metadata and a usable native trajectory are unavailable; the accepted-coordinate
dump is from an internal much smaller step, not the intended endpoint. No failed
partial state was scored as the one-step result. Available model/templates,
manufactured inputs, traces, dump, details and failure record are preserved.

One already-budgeted independent80-digit monotone BE root was evaluated from the
**declared script constants**, not claimed actual native metadata. Its head bracket
width is1e-15 m and residual9.733e-19 m³/day.
The critical head differs from its manufactured target by-7.918e-10 m; donor
head offset1.690e-14 m. This verifies the intended reference construction only.
Native material/conservation/head/BE accuracy and transient qualification remain
open. The incomplete raw export was correctly rejected by the standard parser;
no missing series were reconstructed and no second reference/native case ran.

All61 originals, source/object/binary/profile/cache hashes and production pins
pass; qualified63 scalar-static evidence remains unchanged. No engine, physical
equation, tolerance, app or manuscript changed; no push/messages.

Next N3g11k-normalization: predeclare a bounded offline4x4 residual/Jacobian audit
at the declared seed and independent intended root. Compare the existing
algebraic retention row time1day with the unit-consistent step-time normalization
as a numerical row scaling, explicitly proving unchanged G=0 and Schur equations.
Inspect water-rate quantization, retention versus soil residual magnitudes,
conditioning and the actual Newton exit policy. Include donor and head-coordinate
floating spacing; do not assume attainable nanometre head accuracy or infer full
causality from a norm. Only after that assessment should a separately scoped
single-case native control be considered. No automatic retry, tolerance waiver,
full94/application/400/800 history. Other source-initial/full-duration/spatial/N2d/
second-fit/observations/mechanics/FS gates remain open; supervisor active.

Software: hydrology/a1_mixed_pair.py renders the constant-conductance two-cell control and provides an independent monotone Decimal reference; scripts.a1_mixed_pair_control stops before its second case on failure. This experimental renderer is not a production app path. Evidence: Dropbox Progress/64_A1_Mixed_Coupled_BE_Controls_2026-12-21/{Plan.json,Failure_diagnostic_plan.json,Failure_review.json,declared_intended_step_reference.json,native/}.
