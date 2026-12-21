# Isolated water state-update control

### N3g11f isolated water stopping control — passed one-step gates, 21 December 2026

New isolated research candidate15f2cd320ab5287f5b67e75a40d2fb90b02992a4 is a direct
child of originald6dc823; only System.h/System.cpp/settings.json change. Optional
water_nr_state_tolerance controls both water Newton small-update exits; default
1e-10 preserves behavior. Transport retains literal1e-10. Strict finite range
1e-16…1e-2, guarded template/direct setters, effective log and snapshot support
are included. Patch0004/manifest are local; original candidate, production262pin
and app remain unchanged. This is not a promoted engine dependency.

A clean separate Qt6.9 release build passes. Native setter guard checks5valid
settings with registered reload/snapshot preservation and10invalid strings through
both direct/template rejection paths, without changing last accepted values.
No hydrologic step runs in that guard. Default1e-10 one-step replay exactly
matches all54accepted coordinates and physical endpoints (differences0), with
same5iterations and same9.999e-5m³/day inaccurate BE defect.

Before any new candidate control, recorded52tail showed proposed1e-14 could
leave~1.316e-8m³/day, above the unchanged1e-8gate. The declared tight control was
therefore selected as1e-15 (estimated~1.316e-9) before testing, with no pilot sweep.
At explicit1e-15 the same physical one-step case takes18iterations and passes:
physical BE defect1.135e-9m³/day, volumetric-water error vs cached independent
root1.715e-16, physical global mass3.553e-15m³, flow-law error1.777e-15m³/day.
Inherited head bands and forward W/K/constraint/nonnegative/cap gates pass.
Physical acceptance tolerances and equations were not relaxed. No new root or
full history was computed; only default and tight one-step controls.

The first qmake invocation used the project cwd; its two newly generated,
untracked files were preserved under Build_setup_correction before any build.
Qmake/build then ran in the explicit isolated build directory. No tracked user
file changed. All61originals, old/new source/object/binary and retained trace/root
hashes pass; both research worktrees clean and production pins unchanged.
Upstream compiler warnings and guard temporary-string warnings are retained.

Next N3g11f-controlled200: predeclare one retry of failed51native200 using this
qualified candidate, explicit water_nr_state_tolerance=1e-15 and unchanged
u0100/FD1e-8/caps/rain/T/dt. Reuse cached50reference200 and passed49/51native50/100;
do not rerun default controls or references. Declare execution-only budget from
observed123.85s old200 and18/5single-step iteration ratio (~446s; ~540s withmargin).
Require every original matched-BE water/reaction/head/K/physical-ledger gate and
record the effective new setting. Stop first failure; no finer grid or physical/
full-temporal-validation claim. The separate1mm pressure-resolution target and
source initial/full-duration/spatial/material/N2d/observations/mechanics/FS remain
open. No app/pin/manuscript promotion, external messages or push; supervisor active.

Evidence in Dropbox Progress/53_A1_Isolated_Water_Stop_Control_2026-12-21: Plan.json, pre-control tight-selection review, Candidate_source.json, build.log, build-setup correction artifacts and controls/ setting guard/default/tight/provenance/summaries. Newsource /mnt/3rd900/Projects/OHQ-water-state-tolerance and separate build; original /mnt/3rd900/Projects/OHQ-water-jacobian preserved. scripts.a1_water_stop_control requires explicit candidate manifest and refuses unrelated source edits.
