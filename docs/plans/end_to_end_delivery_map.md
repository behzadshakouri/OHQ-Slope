# End-to-end delivery map

Tracks the completion contract in `Project/End_to_End_Workflow_and_Future_Seismic_Requirements.md`
(Dropbox) against what is actually runnable today. Status is `ready` (built, tested, usable now),
`partial` (built but narrower than the final contract), `blocked` (a real dependency is missing,
named explicitly), or `planned` (not started; not a missing-input excuse).

## Existing live portal/API (`backend/`, `frontend/`, `docs/api.md`)

| Capability | Status | Notes |
|---|---|---|
| OHQ rainfall-column / 2D seepage / ensemble / MCMC jobs over HTTP | ready | `backend/server.py` + `backend/workflow.py`; job folders, case/run identifiers only, no arbitrary paths. |
| Mechanical stability (`python_reference` / `ohq_json` engines) | ready | Same job API; `stability_diagnostic` cross-check included. |
| Hydraulic/mechanical uncertainty ensembles | ready | Bounded sample/evaluation caps enforced server-side. |

This service executes **new** forward runs. It has no notion of an already-completed archived
A1 reference history, and this task does not add one to it.

## New shared archived-analysis workflow (this task, `validation/a1_archived_workflow.py`)

| Capability | Status | Notes |
|---|---|---|
| Compose calibration-objective (full 26h / split 20h), hydrology-protocol and FS-protocol audits over one trusted completed run | ready (CLI/library v1) | `run_workflow` / `build_and_save_report` / CLI. Audits ONLY an already-completed history; never calls `backend.workflow.execute`, never starts a solver. |
| One consolidated workflow manifest (per-stage software status, provenance, scientific criteria, output locations) | ready | `workflow_report.json` / `workflow_summary.md`; reuses each stage's own writer for its own artifacts, no duplicated metrics. |
| Known source-criterion failures stay visible at the workflow level | ready | `scientific_summary.known_failing_source_criteria` / `undefined_source_criteria`; a stage's software success never flips a retained failure to a pass. |
| HTTP exposure of this workflow through the existing portal | planned | Deliberately **not** built in this task, per its own scope: "do NOT expose arbitrary paths through HTTP or change server security/current production routing." Future binding should add a `POST /api/archived-workflows` (or similar) that takes a **registered case/run id** -- resolved server-side to one of the already-known completed run folders, the same pattern `backend/server.py` already uses for jobs -- never a client-supplied filesystem path. |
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
| Clean loading/coupling boundary for a future seismic stage | planned | The archived workflow's per-stage composition (independent stage configs sharing one case/run identity, one provenance check, one manifest) is the intended seam: a future loading stage would be ADDED as a new stage dict in the same `software_stage_status`/`scientific_summary` shape, not by rewriting case/history/calibration/FS/UQ/reporting interfaces. No such stage exists yet. |
| User-facing request for seismic analysis | rejected clearly | Neither the HTTP API (`backend/server.py`) nor this workflow accepts a seismic-related request today; there is no route, flag, or config key that silently no-ops or simulates one. |

No seismic equation, coefficient, time history, or performance claim is added by this workflow or
this document. Existing models remain explicitly rainfall/prescribed-pressure analyses.
