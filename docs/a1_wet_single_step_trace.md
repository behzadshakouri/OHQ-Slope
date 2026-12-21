# Actual native Newton stopping-exit evidence

### N3g11f actual one-step Newton exit proof — 21 December 2026

One native restart of failed200step13, seeded from actual savedstep12, reproduces
original endpoint water to1.076e-16volumetric. Parsed native initial-water/volume
constants reproduce physical seed water exactly. Same original candidate, actual
rain/caps, u0100/FD1e-8 and T/200; no engine/source/pin changes or full-history
retry. One independent local physical-pressure BE root was computed and accepted
under existing reference criteria.

The actual native trace ends after5Newton iterations with argmaxF=node35:
Fphysical=9.998482e-5m³/day, while required physical accuracy is1e-8. Accepted
state-vs-local-BE water error2.036e-11 and head1.179e-6m. The last maximum absolute
coordinate update is3.131019e-9; smallest accepted coordinate41.195268 gives
small-update threshold4.119527e-9. Therefore every component update is below
its1e-10*abs(state) stop bound, even though only14/54blocks meet reconstructed
residual balance. All54blocks qualify for the balance-OR-small-update exit.
Global logged dxnorm/Xnorm=3.057731e-14 also triggers the global small-update
exit; logged relative residual remains1.466945e-5. Dumped accepted state and
reconstructed physical residual match actual trace within6.417e-12m³/day.

This directly verifies the weak stopping exit for this replay; it is stronger
than the earlier reconstructed-next-step hypothesis. It does not qualify the
inaccurate native result or prove every failed state has the same cause. Native
100 remains qualified and200 remains failed; historical/pressure-time gates stay.

The native/root computations completed, but report serialization initially failed
on a NumPy bool. Exact executed code and failure.json are preserved. An explicit
Python-bool recording fix was compiled; separate cached review independently
rechecked the saved residual and completed the report without repeating either
native or reference solve. Original trace provenance was not overwritten. All61
originals, executed physics profile, candidate source/objects/binary, input/cache
hashes and production pins pass.

Next N3g11f-stop-control: scope a separate isolated research candidate exposing
an explicit positive relative state-update stopping tolerance, default1e-10 to
preserve established behavior. Production/original candidate pins stay unchanged.
Test default one-step replay equivalence first, then explicitly tighter stopping
on this same one-step control with existing physical gates. Preserve source/
object/build provenance, reject invalid setting values and log the effective
setting. Do not run another200step history until the bounded default/tight control
passes. A declared numerical stopping control is warranted; further blind FD/
origin sweeps or relaxing physical acceptance is not. No manuscript/app promotion,
messages or push; second-fit/release/source-full-duration/boundary/spatial/material/
N2d/observations/mechanics/FS remain open; supervisor active.

Evidence in Dropbox Progress/52_A1_Wet_Single_Step_NR_Trace_2026-12-21: Plan.json, JSON_recording_resolution_scope.json, exact before-fix source, trace/native.log and accepted_eta_sv0.txt, parsed constants/raw endpoint, independent_root.json/state_residual_review.json and separate review/provenance.json/summary.json. scripts.a1_wet_single_step_trace runs only one diagnostic step; scripts.a1_wet_trace_review audits immutable completed artifacts. Diagnostic success is not native numerical accuracy.
