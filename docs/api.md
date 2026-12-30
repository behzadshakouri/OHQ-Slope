# Local API

Start with `python3 -m backend.server`. The API and front end share the same loopback origin. No CORS access is provided. Responses use JSON except the three static front-end assets. This initial service is not configured for public deployment.

| Endpoint | Behavior |
|---|---|
| `GET /api/health` | Supported pressure modes, pinned engine metadata, local OHQ console availability, and whether an archived-case catalog is configured |
| `GET /api/archived-cases` | Operator-registered archived cases available for audit replay (see below); `{"configured": false, "cases": []}` if none is configured |
| `GET /api/calibration-traces` | Operator-registered calibration-trace packages available for read-only trial replay (see below); `{"configured": false, "traces": []}` if none is configured |
| `POST /api/jobs` | Validate and queue a JSON scenario; return 202 and job status |
| `GET /api/jobs` | Latest 50 job statuses |
| `GET /api/jobs/<id>` | State, progress, and message |
| `GET /api/jobs/<id>/request` | Stored normalized scenario |
| `GET /api/jobs/<id>/provenance` | Engine pin, calculation mode, and source SHA-256 hashes |
| `GET /api/jobs/<id>/result` | Completed result; 409 until available |
| `GET /api/jobs/<id>/archive/<artifact_id>` | One of six fixed archived-audit export artifacts (see below); 404 for an unknown `artifact_id`, 409 until the job is `completed` |
| `GET /api/jobs/<id>/trace/<artifact_id>` | One of ten fixed calibration-trace export artifacts, three optional (see below); 404 for an unknown `artifact_id`, 409 until the job is `completed` |
| `DELETE /api/jobs/<id>` | Cancel queued or running work; terminal jobs return 409 |

Requests must use `Content-Type: application/json` and be at most 256 KiB. See `models/prescribed_pressure_example.json` for a complete request. Modes are `deterministic` and `ensemble`. Each mechanical parameter provides `value`, `min`, and `max`; deterministic mode uses `value`. The history contains strictly increasing nonnegative `time_h` and finite `head_m` values. All mechanical ranges must contain their nominal value.

`stability_engine` is `python_reference` (default) or `ohq_json`. JSON mode requires the OHQ console and is limited to 100 realizations and 10,000 sample-time evaluations, including prescribed-pressure runs. The orchestrator runs the custom JSON component for every realization and rejects domain or Python-parity failures. Results include `stability_engine` and, for JSON mode, `stability_diagnostic` with template/binary hashes, checked realization count, and maximum absolute FS difference. See [component conventions](json_stability.md).

States are `queued`, `running`, `completed`, `failed`, `cancelled`, and `interrupted`. Invalid requests return 400 before creating a job. Domain failures during execution produce a failed job with a message, not a partial result. Queue saturation returns 429. Cancellation is cooperative between realizations. Restarting the server preserves terminal jobs and marks unfinished work interrupted.

Each job directory contains `request.json`, `status.json`, `provenance.json`, and, if successful, `result.json`. No endpoint accepts uploaded executable commands, model paths, or arbitrary filesystem paths. Persistence is local JSON files; there is no database or multi-user permission model.

## Rainfall column requests

Set `pressure_source` to `ohq_column` and provide `column` as in `models/rainfall_column_example.json`. No pressure-history field is required. The adapter generates that history from OHQ, checks mass conservation, then calculates FS. Set `pressure_source` to `prescribed_history` (the default for older requests) to use a supplied history. Column mode requires fixed failure depth, including equal min/value/max in ensemble mode; other mechanical inputs can vary. Hydraulic parameters remain fixed unless per-realization hydraulic sampling is enabled as described below.

Completed single-column results (deterministic or mechanical-only ensembles) include `hydrology`: the specification, cell-reference depths, pressure/moisture profiles, surface and drainage storage, water-balance residual, binary checksum, build provenance, and initial-state convention. Submitted provenance records the requested coupling; the result's `ohq_hydrology_used` records the completed calculation mode. Raw OHQ outputs and logs remain in the local job's `hydrology/` folder and are not exposed as arbitrary downloadable paths.

`column.formulation` is optional: `legacy_top` (default for existing requests) or
`cell_centred`. Cell counts are 2–32 for legacy and 2–64 for cell-centred;
finer grids can take longer and remain subject to the native run timeout.
The latter uses project JSON connectors, arithmetic interior
conductivity, centre-based heads, and an unsmoothed surface boundary constrained
by OHQ's water-availability limiter. Failure depth must lie between the first and
last selected representative depths; no extrapolation is allowed. Results record
`hydrology.formulation`, `component_sha256` for the new formulation, and native
`minimum_surface_storage_m3`. See [formulation details](cell_centred_column.md).

## Per-realization hydraulic sampling

For an ensemble in column mode, add a nonempty `hydraulic_uncertainty` object. Each key is one of `ksat_m_day`, `alpha_per_m`, `n`, or `initial_theta` and contains `min`, `max`, and `distribution` (`uniform` or `log_uniform`). Example:

```json
{"hydraulic_uncertainty":{"ksat_m_day":{"min":0.35,"max":0.65,"distribution":"log_uniform"}}}
```

Hydraulic jobs are limited to 100 realizations. Ranges must contain nominal values and remain physically admissible. A distinct OHQ solve is performed for each sample. Results set `hydraulic_uncertainty_sampled=true`, include a `realizations` ledger, and add `pressure_p05_m` and `pressure_p95_m` to each series row; `pressure_head_m` is then the pointwise median. No single realization's profile is labelled as the ensemble profile. A failed trial fails the job without an estimated probability.

## Archived-case audit replay

Set `analysis` to `archived_a1_audit` and provide exactly `case_id` and `run_id`
(no other key, including `seismic_load`, `candidate_u`, or any path): the
operator-chosen selector naming a registered entry in the server's archived-case
catalog, started with `--archive-catalog config/archive_catalog.example.json`
(see that file's schema; no catalog means `archived_a1_audit` requests are
rejected with 400). `GET /api/archived-cases` lists every registered
`(case_id, run_id)` with its label and `available` flag (and, if unavailable, a
short `detail`) -- never the underlying run path or `workflow_config`.

This replays one already-completed, already-accepted archived run through
`validation.a1_archived_workflow.build_and_save_report` (which itself calls
`run_workflow` once, then exports -- never a second scoring pass) -- it starts
no native solve, no calibration search, and no live simulation, regardless of
`ohq_hydrology_available`. The result is the workflow's own report: `scientific_summary` (criteria
evaluated/passing, coverage gaps, per-stage diagnostics) and `software_stage_status`
per stage. A genuine stage/software failure (`software_stage_status[stage].status
!= 'ok'`) fails the job; `all_known_source_criteria_pass: false` alone is a
completed, successful audit reporting a known scientific limitation, not a
software failure. `provenance.json` records the selector, the registered label,
the run's own manifest `case_id`/`backend`/`history_sha256`, the actual
normalized `workflow_config` used (`archive_resolved_config`), exactly which
catalog file/version was in effect (`archive_catalog_source`: path and
sha256), and a `source_sha256` block of this analysis type's own modules
(`backend/archived_catalog.py`, `validation/a1_archived_workflow.py`, and the
other files that workflow composes) -- a separate list from, and not to be
confused with, the live path's own `source_sha256` block below, which does
not apply here. The catalog entry is re-resolved independently at execute
time (never reusing the resolution submit-time already recorded) and must
resolve to the IDENTICAL configuration AND the identical run content/
identity (history_sha256, manifest case_id, manifest backend -- a deep-
copied snapshot, independent of any later in-place edit to the live
catalog's own nested objects) recorded in this job's own provenance; if the
registered entry was changed (re-pointed at a different run or config) or
the run's own content was changed in place (even with the catalog's
expected hash updated to match, so the ordinary currency check alone would
not object) after submit but before execute, the job fails rather than
silently completing against an identity its own provenance does not
describe.

A completed job also exports the accepted report/plot/table artifact set into
its own `archive/` subfolder (one export per job, written by the same accepted
writers `build_and_save_report` already composes -- no duplicate scoring, no
new exporter). `GET /api/jobs/<id>/archive/<artifact_id>` serves one of six
FIXED artifact IDs -- `summary` (markdown), `report` (the full `workflow_
report.json`, as JSON), `pressure_plot`/`fs_plot` (PNG), `pressure_csv`/
`fs_csv` (CSV) -- never an arbitrary path: an unknown `artifact_id` is 404, and
the resolved file is independently checked to stay inside that job's own
`archive/` directory before being served -- including rejecting outright, as
its own first check, a symlink at ANY level of the chain (the job's own
directory, its `archive/` subfolder, or a stage subfolder within it), never
reachable through this server's own normal job lifecycle (job directories
are created once with a plain `mkdir` in `submit()`, and `build_and_save_
report`'s own exporter can never produce nor tolerate a pre-existing symlink
at any of those levels), but not assumed safe to resolve and trust on the
serving side either. Returns 409 until the job's own
state is `completed` (a failed, cancelled, or still-running job never serves
an artifact, even if some partial export happens to exist on disk) -- a
genuine export-step failure (as opposed to a stage/software failure, which the
export still records before the job fails) also fails the job rather than
leaving a job marked `completed` with no `archive/` to serve from. No raw
source-run file (the original run's own `history.csv`/`manifest.json`/
`params_A1.json`) is ever reachable through this route. See
[the catalog module](../backend/archived_catalog.py) and
[the workflow module](../validation/a1_archived_workflow.py) for the full
validation chain.

## Archived calibration-trial trace

Set `analysis` to `archived_calibration_trace` and provide exactly `trace_id`
(a string; no other key): the operator-chosen selector naming a registered
entry in the server's calibration-trace catalog, started with
`--calibration-trace-catalog config/calibration_trace_catalog.example.json`
(see that file's schema; no catalog means `archived_calibration_trace`
requests are rejected with 400). `GET /api/calibration-traces` lists every
registered `trace_id` with its label and `available` flag (and, if
unavailable, a short `detail`) -- never the underlying directory path.
`/api/health`'s `calibration_trace_catalog_configured` field reports
whether a catalog is configured at all.

This exposes 43 already-recorded GeoStudio calibration-trial evaluations
across five archived log files (`cal12_log.json`/`calfs_log.json`/
`calfs2_log.json`/`calfs3_log.json`/`calfs4_log.json`, part of the original
supplied package's own output) read-only, strictly source-hash bound: it
starts no new calibration run, no optimizer, and no native OHQ solve --
only `validation.calibration_trace.build_and_save_trace_report`, which
loads and normalizes the five files and writes a report. The catalog entry
is re-resolved independently at execute time (never reusing submit's own
resolution) and must match the configuration AND source-script hashes
(`cal12.py`/`calfs.py`/`calfs2.py`/`calfs3.py`/`calfs4.py`) already recorded
in this job's own `provenance.json`; a changed entry or changed source
script fails the job rather than silently completing against a different
identity than the one queued. `provenance.json` also records
`trace_catalog_source` (path) and a `source_sha256` block of this
capability's own six modules -- a separate list from the live and
`archived_a1_audit` paths' own blocks above, not to be confused with
either.

A completed job exports `trace_report.json` (all 43 trials' own recorded
metrics, `case_id`, `total_trials`, and `max_J_formula_difference` across
the family's shared `J` formula), one CSV per source file, and one overview
PNG into its own `trace/` subfolder (deliberately distinct from
`archived_a1_audit`'s `archive/`, so the two never share a code path or
on-disk namespace). `GET /api/jobs/<id>/trace/<artifact_id>` serves one of
ten FIXED artifact IDs -- `report` (JSON), `cal12_log`/`calfs_log`/
`calfs2_log`/`calfs3_log`/`calfs4_log` (CSV), `overview_plot` (PNG),
`trial_tables` (DOCX), `score_companion_json`/`score_companion_csv` (the
last three described below) -- with the same never-a-client-path,
symlink-rejecting containment discipline as `archived_a1_audit`'s
`archive` route, and the same 409-until-`completed`/404-for-unknown-
`artifact_id` behavior. The first seven are unconditional, exactly like
before: `build_and_save_trace_report` always writes them together, or
raises before writing any. The last three are optional, same discipline as
`archived_a1_audit`'s own `workbook`/`docx_report` entries: present only
when the resolved config's `docx` is true. `GET /api/jobs/<id>/result`
carries a `trace_artifact_availability` manifest (same shape and the same
serve-time backfill-for-a-legacy-result discipline as `archived_a1_audit`'s
own `archive_artifact_availability`) so a caller knows ahead of fetching
which of the three optional entries this specific job actually has, rather
than discovering it only via a 404.

The original package's own four report scripts' per-trial recorded tables
(`report12.py`/`reportfs.py`/`reportfs2.py`/`reportfinal.py`, each verified
cell-by-cell against the originally delivered `.docx` reports) are built by
the same `docx`/`include_reportfinal` opt-in `build_and_save_trace_report`
has always taken as a library/CLI call, now also reachable through this
API: a catalog entry sets its own `docx`/`include_reportfinal` (strict
bools, default false) plus the matching `report_script_sha256`/
`report_reference_docx_sha256` pin maps (see
`backend/calibration_trace_catalog.py`'s own schema), and `resolve_entry`
carries both settings straight into the resolved config `build_and_save_
trace_report` executes -- never a per-request client choice, exactly like
`archived_a1_audit`'s own `workflow_config.xlsx`/`workflow_config.docx`. A
`docx`-enabled entry's build additionally writes `score_companion.json`/
`.csv` -- one row per trial, keyed by (view, source_file, trial_index), with
that view's own score/formula/selected-row flag/normalization denominators
-- built from the exact same scoring code the `trial_tables.docx` tables
themselves call, so the table cells and this export can never drift apart
(`validation/calibration_trace_report.py`'s `build_score_companion_rows`).

## Repeated rainfall

OHQ column requests accept an optional `column.rainfall_schedule` list of `{start_h, end_h, intensity_mm_h}` objects. Omit or zero both single-pulse fields when using it. Normalized requests preserve the schedule; overlap and ambiguous combined forcing are rejected. See [semantics and limits](rainfall_schedules.md).
