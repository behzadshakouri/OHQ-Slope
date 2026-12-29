# End-to-end delivery map

Tracks the completion contract in `Project/End_to_End_Workflow_and_Future_Seismic_Requirements.md`
(Dropbox) against what is actually runnable today. Status is `ready` (built, tested, usable now),
`partial` (built but narrower than the final contract), `blocked` (a real dependency is missing,
named explicitly), or `planned` (not started; not a missing-input excuse).

## Existing live portal/API (`backend/`, `frontend/`, `docs/api.md`)

"Ready" below means software-executable today -- it is not a physical/native-qualification claim
for any case. Per Codex's 310 review: these endpoints accept a caller-submitted scenario object
and return a job id; there is no registry of known/archived cases behind them today.

| Capability | Status | Notes |
|---|---|---|
| OHQ rainfall-column / 2D seepage / ensemble / MCMC jobs over HTTP | ready (software) | `backend/server.py` + `backend/workflow.py`; job folders, case/run identifiers only, no arbitrary paths. Executes a submitted scenario; does not look up a named archived case. |
| Mechanical stability (`python_reference` / `ohq_json` engines) | ready (software) | Same job API; `stability_diagnostic` cross-check included. |
| Hydraulic/mechanical uncertainty ensembles | ready (software) | Bounded sample/evaluation caps enforced server-side. |

This service executes **new** forward runs from a submitted scenario. It has no notion of an
already-completed archived A1 reference history, and no case/run registry at all -- a future
binding (see below) needs that registry built, not merely a new route added to it.

## New shared archived-analysis workflow (this task, `validation/a1_archived_workflow.py`)

| Capability | Status | Notes |
|---|---|---|
| Compose calibration-objective (full 26h / split 20h), hydrology-protocol and FS-protocol audits over one trusted completed run | ready (CLI/library v1) | `run_workflow` / `build_and_save_report` / CLI. Audits ONLY an already-completed history; never calls `backend.workflow.execute`, never starts a solver. Config rejects any unsupported key (seismic included) and enforces each named calibration stage's fixed model_variant/window binding before any stage runs. |
| One consolidated workflow manifest (per-stage software status, export status, artifact location, provenance, scientific criteria) | ready | `workflow_report.json` / `workflow_summary.md`, written only after every per-stage export has actually succeeded; reuses each stage's own writer for its own artifacts, no duplicated metrics. Each stage's own exported subfolder is verified identical to the consolidated report for the same resolved config (catches a seed/config drift between the two, per 311). |
| Execution completeness tracked separately from scientific pass/fail | ready | `scientific_summary.all_stages_completed` / `criteria_evaluated_count`; `all_known_source_criteria_pass` is `None` (incomplete/unknown), never a fabricated `True`, whenever a required stage failed to execute or no criterion was actually evaluated. CLI exits nonzero only on an execution failure, not on a genuine evaluated scientific failure. |
| Known source-criterion failures stay visible at the workflow level | ready | `scientific_summary.known_failing_source_criteria` / `undefined_source_criteria`; a stage's software success never flips a retained failure to a pass. |
| HTTP exposure of this workflow through the existing portal | planned | Deliberately **not** built in this task, per its own scope: "do NOT expose arbitrary paths through HTTP or change server security/current production routing." Future binding needs a **case/run registry** (none exists in `backend/server.py` today, per the note above) plus a route such as `POST /api/archived-workflows` that takes a **registered case/run id** resolved server-side against that registry -- never a client-supplied filesystem path. |
| Front-end page for the workflow | planned | Follows review of the shared service; not a second stack. |
| New solve/optimizer/native/global execution from this workflow | blocked by design, not by a missing input | Explicitly out of v1's bounded scope -- "a fixed archived objective is an audit, never a parameter search." Physical/native hydrology qualification (304's own limits) remains open regardless of this workflow. |
| `paper_analytical_0_26` / `Fig15_A1_analytical.csv` import into the FS-protocol stage | planned | The file and a verified source oracle already exist (Codex's `Progress/308`); this is a deliberate provenance-import task for later, not attempted in this workflow, and not a missing-input blocker. |

## Original Milad scripts

See `Project/Milad_Script_Capability_Coverage.md` for the full per-script table (23 scripts); this
map does not repeat it. The workflow above is the first point where three of those already-covered
capabilities (`calibrate_A1.py`'s scoring, `validate.py`'s hydrology stats, `validate.py`'s Eq. 7 FS
family) are reachable from one call instead of three separate CLIs.

## Future seismic loading

| Item | Status |
|---|---|
| Seismic forcing (pseudo-static or time-dependent), coefficients, liquefaction treatment | **not implemented, not simulated, not exposed anywhere** -- no code in this repository computes or accepts a seismic load today. |
| Clean loading/coupling boundary for a future seismic AUDIT stage | planned | This workflow's per-stage composition (independent stage configs sharing one case/run identity, one provenance check, one manifest) is a seam for adding another audit/status stage over an already-completed history, in the same `software_stage_status`/`scientific_summary` shape. This is NOT the seismic integration itself: per Codex's 310 review, a real seismic effect must feed the underlying hydrology/mechanical backend's own forcing/coupling (with specified units, directions, temporal semantics and verified equations), which this workflow never touches -- it only audits completed histories, it never runs a solve. That backend-level forcing/coupling boundary is a separate, larger, not-yet-scoped task; merely appending a postprocessing stage here would not implement seismic effects. |
| User-facing request for seismic analysis | rejected clearly | Neither the HTTP API (`backend/server.py`) nor this workflow accepts a seismic-related request today; there is no route, flag, or config key that silently no-ops or simulates one -- an unrecognised `seismic_load`-style config key is explicitly rejected (`ValueError`), not ignored. |

No seismic equation, coefficient, time history, or performance claim is added by this workflow or
this document. Existing models remain explicitly rainfall/prescribed-pressure analyses.
