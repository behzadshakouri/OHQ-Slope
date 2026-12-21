# Controlled wet retry: grid mismatch, not qualified

### N3g11f controlled retry — accepted-grid mismatch, 21 December 2026

The single planned retry on isolated15f2cd3 with explicit water state-stop1e-15
completed within budget, but accepted201steps instead of prescribed200. The
uniform-grid gate correctly stopped before matched-BE accuracy comparison. It
is NOT qualified and no interpolation or post-hoc reference was manufactured.
Original failed51states and cached reference200 remain intact.

Actual NR traces explain the cadence: accepted step120needed62iterations and
step121needed72. Existing nr_niteration_upper=40 is a work-cost timestep
heuristic: after such accepted steps it multiplies the next dt by0.75. Steps
121/122/123therefore used0.75/0.5625/0.75 of the nominal dt; later growth restored
the initial cap, and final step201used0.9375dt to reach T. Source read-only branch
at System.cpp:1779–1794 and trace/raw-grid correlation agree. Hard iteration limit
100was not exceeded. Solver summary reported retry reductions/increases0; those
counters do not describe accepted-step cost adaptation. Raw cadence is decisive.

The stricter solve used945Jacobian assemblies and184.92s residual evaluation,
within declared540s wall budget. Full/refresh/FD1e-8 and effective water control
1e-15 are recorded. Grid mismatch prevents any claim that tighter stopping passes
or fails the cached uniform200water/reaction/head/K gates. Actual adaptive-history
accuracy remains unassessed; no new reference solve/native retry occurred after
this first gate failed. All61originals, old/new source/object/binary/profile/
retained-cache hashes and production pins pass; no app or manuscript change.

Next N3g11f-uniform-policy: predeclare one uniform verification retry with explicit
nr_niteration_upper=100, matching the unchanged hard iteration limit100. This
prevents cost-based shrinking after a successfully accepted <=100iteration step;
failure-based cuts remain enabled. Keep water state-stop1e-15, all physical
thresholds, physicalT/dt/rain/caps, u0100/FD1e-8 and wall budget unchanged. Prove
the new model differs from retained54only by this declared work-cost setting;
reuse53controls and reference200, capture ITERLOG as well as NRLOG/NRVEC, and
stop any failed grid or numerical gate. This is an explicit verification timestep
policy, not relaxation of Newton accuracy or production defaults. Do not raise
the hard failure limit or run a parameter sweep. Pressure1mm target and second-
fit/release/source-full-duration/boundary/spatial/material/N2d/observations/
mechanics/FS remain open. No promotion, messages or push; supervisor active.

Evidence in Dropbox Progress/54_A1_Controlled_Wet200_Retry_2026-12-21: Plan.json, native/provenance.json and failure.json/Run_state.json, raw201steps, complete NR traces, physical_input_proof.json and Grid_failure_review.json. scripts.a1_wet_grid_audit only scans preserved outputs. The planned accuracy audit stopped before comparing different time grids.
