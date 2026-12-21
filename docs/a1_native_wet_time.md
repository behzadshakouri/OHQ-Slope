# Native wet time controls:100 passed,200 failed

### N3g11f matched native temporal controls — 100 passed, 200 failed, 21 December 2026

Both planned native runs completed their exact uniform100/200step grids with
Full/refresh/FD1e-8/u0100, no time cuts/increases. Qualified49native50 was retained
without rerun; all references were cached. Execution-only deadlines150/240s
changed, numerical/physical criteria did not. Observed residual-evaluation cost
69.44/123.85s and378/652Jacobian assemblies. Native100logger strict-end NO flag
is preserved separately: raw101states/end-time precision pass the execution gate.

Native100 passes every matched-BE gate: volumetric-water3.919e-12<1e-11,
reaction4.674e-9m³/day<1e-8, inherited head/K bands and activationstep65 match.
Native200 does NOT qualify: water1.353e-10>1e-11, reaction1.111e-4m³/day>1e-8,
head/K bands fail. Raw head error1.976e-5m; activationstep128 still matches.
Its global physical mass4.974e-14m³, local cumulative ledger1.956e-10m³,
constitutive/flow/rain/constraint/nonnegative/cap/control gates pass. Good mass
and correct activation timing do not establish the failed state/reaction accuracy.
No native temporal self-convergence was claimed or computed after this failure.

Bounded saved-flow attribution finds first water failure step13/node35, local
BE defect9.999e-5m³/day vs subtraction-ulp bound1.563e-11m³/day. Worst local
defect1.648e-3m³/day occurs step15/node35. Largest water error occurs step120/
node0; largest reaction error step128/node0, while that step's local defect is
only1.003e-9m³/day, consistent with a history-error contribution. This scan is
not proof of the actual final Newton stopping reason; accepted-update vectors
were not logged. All200failed raw states, matrices of scalar checks, logs and
attribution are preserved; no retry, finer grid or reference reintegration.

History assess gained steps(default50); exact before-source/prepare-AST proof
and offline passed49/failed46compatibility reproduce every original error and
criterion before new native jobs. All61originals, source/object/profile/retained/
registration/binary hashes and production pins pass. Native100 is retained as
qualified; 200and the full temporal task remain open. The independent50reference
1mm pressure-resolution failure remains a separate unresolved gate.

Next N3g11f-diagnostic: predeclare a single saved-step restart at first failed
200step13 (seed savedstep12) with native NRLOG/NRVEC and final-state dump. Compare
its actual accepted residual/update exit evidence and physical seed continuity;
separate replay fidelity, local root accuracy and accumulated historical errors.
Do not run another full history or adjust physical tolerances. If the hardcoded
small-update exit prevents accuracy across resolution, investigate an explicit,
backward-compatible numerical control in a separate isolated research candidate;
keep original/production pins untouched and require default behavior/replay
proof before any new setting. No further blind FD/origin sweeps. Second-fit/
release/source-full-duration/boundary/spatial/material/N2d/observations/mechanics/
FS remain open. No app/manuscript/pin promotion, messages or push; supervisor active.

Evidence in Dropbox Progress/51_A1_Native_Wet_Time_Refinement_2026-12-21: Plan.json, before-steps audit source, native/provenance.json, partial.json, failure.json, native_100/ and native_200/ summaries/raw/comparisons/logs, Execution_review.json and Failure_attribution.json. scripts.a1_native_wet_time stops on the first failed refinement gate. No200qualification or native time-order claim.
