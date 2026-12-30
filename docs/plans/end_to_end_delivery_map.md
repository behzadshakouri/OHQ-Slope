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
| One consolidated workflow manifest (per-stage software status, export status, artifact location, provenance, scientific criteria) | ready | `workflow_report.json` is written strictly LAST -- after every per-stage subfolder export AND the root `workflow_summary.md` have actually succeeded (per 313; previously the manifest could be written before the markdown exporter ran, per Codex's 312 review). Reuses each stage's own writer for its own artifacts, no duplicated metrics. Each stage's own exported subfolder is verified identical to the consolidated report for the same resolved config, including the default `bootstrap_seed` now always recorded explicitly rather than left implicit (per 311/313). |
| Execution completeness tracked separately from scientific pass/fail | ready | `scientific_summary.all_stages_completed` / `criteria_evaluated_count` / `expected_criteria_count` / `coverage_gaps`. `all_known_source_criteria_pass` is `True` only when every stage completed AND every expected sensor/period slot (`EXPECTED_CRITERIA_COUNT`, read from the composed modules' own sensor/period lists) was actually evaluated -- per 313, a nonzero count alone is no longer sufficient (Codex's 312 review found a sparse 1-of-12 case reading as a pass). A known failure always reads `False` regardless of a coverage gap elsewhere; otherwise incomplete coverage reads `None`, never a fabricated pass. A stage that returns normally but reports its own internal backend failure (calibration's `status!='ok'`) is now also recorded as `stage_failed`, not `ok` (per 313). CLI exits nonzero only on an execution failure, not on a genuine evaluated scientific failure. |
| Known source-criterion failures stay visible at the workflow level | ready | `scientific_summary.known_failing_source_criteria` / `undefined_source_criteria`; a stage's software success never flips a retained failure to a pass. |
| Operator-configured archived-case catalog (registry) | ready, now wired to HTTP (see the row below) | Worker323 (30 Dec 2026), per Codex A18/322 -- `backend/archived_catalog.py`: `load_catalog`/`resolve_entry`/`list_entries`. Structural validation at load (schema, required keys, duplicate/malformed (case_id, run_id) rejection) is separate from per-resolution currency checks (independent re-hash of the registered run via the already-accepted `validation.case_report.load_run`, refusing a run that changed since registration, and a manifest/declared case_id mismatch check) -- never a client-supplied path; the catalog file is the only source of one. Repo gets `config/archive_catalog.example.json` (placeholders only); the real one-entry catalog registering the actual `a1_wrapped` archive lives under Dropbox `Progress/323_Worker_Archived_Catalog_Portal_2026-12-30/archive_catalog.json`, kept out of Git. 27 new tests (`tests/test_archived_catalog.py`), including two that resolve the REAL registered entry and feed it to `run_workflow`, reproducing the same 12/12-criteria/no-gaps/five-known-failures result Codex A18/322 and Progress/313 already established -- no new finding, confirms the catalog is genuinely usable, not just structurally valid. Worker325 (30 Dec 2026) hardened it per Codex A19/324's review: selector `case_id`/`run_id` now enforce a documented grammar (rejects slash/control/traversal-shaped strings previously accepted as plain dict keys), `expected_history_sha256` must be a real hex digest, and `resolve_entry`/`list_entries` now run `a1_archived_workflow`'s own config-shape preflight (made public for this reuse) so a structurally-broken `workflow_config` is never reported available -- 36/36 tests pass, including both of Codex's exact probe inputs as permanent regressions. |
| HTTP exposure of this workflow through the existing portal | API/job wiring done (no frontend panel yet) | Worker326 (30 Dec 2026), task 323 component 2, per Codex A19/324+A20/326 confirming no further per-tick permission is needed: `POST /api/jobs` with `analysis=archived_a1_audit`, `case_id`/`run_id` now dispatches through `backend/server.py`'s existing job queue to `a1_archived_workflow.run_workflow`, never into `backend.workflow.execute`'s live/native paths (proven by a test that patches that function to raise and confirms the real archive still completes). New `GET /api/archived-cases` lists the catalog's own browser-safe entries; `/api/health` reports `archive_catalog_configured`; new `--archive-catalog` CLI flag, default-off and byte-for-byte unchanged behavior when omitted. A genuine stage/software failure fails the job; `all_known_source_criteria_pass=False` alone is a completed audit, not a failure. 10 new tests (`tests/test_server_archived_jobs.py`), all free of native OHQ; 97/97 across every file touched since 325. Documented in `docs/api.md`. Still deferred: fixed-ID artifact/plot/table download routes (component 2's remainder) and the frontend/portal panel (component 3). |
| Front-end page for the workflow | planned | Follows the HTTP route above; not a second stack. |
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
| User-facing request for seismic analysis | rejected clearly (narrow, tested) | This archived workflow rejects any unrecognised config key, seismic included (`ValueError`, before any stage runs). `backend.workflow.validate_request` -- the live request validator `backend/server.py`'s HTTP routes call before any job executes -- now explicitly rejects a `seismic_load` request key too (Codex's 312 review found it previously silently accepted and ignored this exact key on the shipped prescribed-pressure example, with no calculation using it). This is a narrow, tested guard on that one reserved key -- it does NOT mean the legacy request validator rejects every unrecognised key in general, and no route, schema, security check, or server behaviour was otherwise added or changed. |

No seismic equation, coefficient, time history, or performance claim is added by this workflow or
this document. Existing models remain explicitly rainfall/prescribed-pressure analyses.
