"""Local-only HTTP app with isolated job folders and a single simulation worker."""
import argparse
import copy
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit
import uuid

from backend import archived_catalog, calibration_trace_catalog
from backend.workflow import execute, validate_request
from hydrology.column import ready
from uncertainty.section_mcmc import mcmc_binary
from validation.a1_archived_workflow import build_and_save_report
from validation.calibration_trace import build_and_save_trace_report

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'frontend'
ID = re.compile(r'^[0-9a-f]{32}$')

# Fixed, curated artifact IDs for a completed archived_a1_audit job's exported
# files (per Codex's 328 review, item 2) -- never a client-supplied path. Each
# maps to one file build_and_save_report is already known to write under the
# job's own archive/ subfolder. Deliberately excludes effective_config.json
# (duplicates provenance.json's own archive_resolved_config) and every stage's
# raw report.json (already served whole via the existing /result route) --
# and, in particular, never any raw source-run file: nothing here resolves
# outside this job's own archive/ subfolder, by construction, not just by the
# containment check applied when serving one.
ARCHIVE_ARTIFACTS = {
    'summary': ('workflow_summary.md', 'text/markdown; charset=utf-8'),
    'report': ('workflow_report.json', 'application/json'),
    'pressure_plot': ('hydrology_protocol/pressure_period_view.png', 'image/png'),
    'fs_plot': ('fs_protocol/fs_period_view.png', 'image/png'),
    'pressure_csv': ('hydrology_protocol/sensor_period_statistics.csv', 'text/csv; charset=utf-8'),
    'fs_csv': ('fs_protocol/fs_period_statistics.csv', 'text/csv; charset=utf-8'),
    # Added per Codex's 372 review, same fixed-ID/no-client-path discipline as
    # the entries above. residual_normality_plot is the one entry that can be
    # legitimately absent on an otherwise-completed job (scipy unavailable on
    # this host) -- never a false 200/broken image, since the is_file() check
    # below already 404s a genuinely-missing artifact. See
    # _archive_artifact_availability for the per-job availability manifest the
    # frontend consults ahead of fetching, so it shows an explicit
    # "unavailable" message (with a reason, where one is cheaply known) rather
    # than a dead link.
    'residual_normality_plot': ('hydrology_protocol/residual_normality_view.png', 'image/png'),
    'sensor_residuals_plot': ('hydrology_protocol/sensor_residuals_view.png', 'image/png'),
    'metrics_plot': ('hydrology_protocol/metrics_view.png', 'image/png'),
    'parity_plot': ('hydrology_protocol/parity_view.png', 'image/png'),
    # The one nine-sheet source-comparison workbook (validation/a1_workbook.py,
    # Codex's 382 task), reproducing validate.py's own native-chart xlsx
    # output. Per Codex's 390 review: NOT unconditional -- execute() below
    # passes resolved_config through unchanged, so whether this is built is
    # the registered catalog entry's own workflow_config.xlsx (strict bool,
    # default False; see validate_config), never a client-supplied/per-
    # request choice. A job whose entry did not request it, or one from
    # before this feature existed, both simply have no validation_data.xlsx
    # on disk -- the same legacy-job case already handled for the four
    # entries above (available is_file()-false, with a generic-but-honest
    # reason, never a fabricated specific one).
    'workbook': ('validation_data.xlsx',
                 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    # The narrative Word report (validation/a1_report_writer.write_public_report, via
    # a1_archived_workflow.build_and_save_report's own docx opt-in). Same discipline as
    # 'workbook' exactly: resolved_config's own workflow_config.docx (strict bool, default
    # False) decides whether this exists, never a client-supplied/per-request choice; a job
    # that did not request it, or one predating this feature, simply has no docx_report.
    'docx_report': ('docx/a1_narrative_report.docx',
                     'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
}

# Fixed, curated artifact IDs for a completed archived_calibration_trace job's
# exported files -- same discipline as ARCHIVE_ARTIFACTS above (never a
# client-supplied path). The first seven are always-complete:
# build_and_save_trace_report always writes all seven together or raises
# before writing any job result at all. The last three are optional, same
# discipline as ARCHIVE_ARTIFACTS' own workbook/docx_report: whether they
# exist depends on this job's own resolved config's docx/include_reportfinal
# (strict bools, decided by the registered catalog entry, never a per-
# request client choice) -- see trace_artifact_availability below for the
# per-job availability manifest the frontend consults ahead of fetching.
TRACE_ARTIFACTS = {
    'report': ('trace_report.json', 'application/json'),
    'cal12_log': ('cal12_log.csv', 'text/csv; charset=utf-8'),
    'calfs_log': ('calfs_log.csv', 'text/csv; charset=utf-8'),
    'calfs2_log': ('calfs2_log.csv', 'text/csv; charset=utf-8'),
    'calfs3_log': ('calfs3_log.csv', 'text/csv; charset=utf-8'),
    'calfs4_log': ('calfs4_log.csv', 'text/csv; charset=utf-8'),
    'overview_plot': ('trace_overview.png', 'image/png'),
    # Written only when the resolved config's docx is true (validation.
    # calibration_trace.build_and_save_trace_report's own conditional).
    'trial_tables': ('trial_tables.docx',
                      'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
    'score_companion_json': ('score_companion.json', 'application/json'),
    'score_companion_csv': ('score_companion.csv', 'text/csv; charset=utf-8'),
}
# The three optional entries above did not exist until trace_artifact_
# availability already did -- a job whose result predates that field
# entirely (no trace_artifact_availability at all) necessarily predates
# these three files too, exactly like ARCHIVE_ARTIFACTS_NEEDING_AVAILABILITY_
# DATA's own four entries (Codex 378's reasoning, applied here).
TRACE_DOCX_ARTIFACTS = {'trial_tables', 'score_companion_json', 'score_companion_csv'}


def trace_artifact_availability(trace_dir, docx_requested):
    """Per-job artifact availability for TRACE_ARTIFACTS (Codex's 448/450/452
    reviews' own item 4): the three TRACE_DOCX_ARTIFACTS entries are written
    only when that job's resolved config requested docx -- a job that never
    requested it, or predates these three artifacts entirely, legitimately
    lacks them, the same way a legacy archived-audit job legitimately lacks
    workbook/docx_report (archive_artifact_availability above). Computed
    from the SAME no_symlink_path/is_file() pair do_GET's own trace-serving
    route already checks per request -- never a second, independently-
    maintained notion of "available"; this is what callers may show ahead of
    fetching, not what gates fetching itself.

    `docx_requested` is that job's own already-recorded provenance.json
    trace_resolved_config['docx'] (an execute()-time caller already has
    trace_config['docx'] directly, the identical value) -- Codex's 452
    review: a missing optional entry must read differently depending on
    whether it was ever asked for at all (the ordinary legacy/default case)
    versus requested but still absent (which build_and_save_trace_report's
    own all-or-nothing docx block makes unreachable today, but the
    distinction is kept honest rather than collapsed into one reason that
    would misreport a genuine anomaly as a normal legacy job)."""
    availability = {}
    for artifact_id, (relative, _mime) in TRACE_ARTIFACTS.items():
        parts = Path(relative).parts
        available = no_symlink_path(trace_dir, *parts) and (trace_dir / relative).is_file()
        if available:
            reason = None
        elif artifact_id not in TRACE_DOCX_ARTIFACTS:
            reason = 'Not present in this job\'s export.'
        elif docx_requested:
            reason = 'This job requested docx, but its export does not include this artifact.'
        else:
            reason = 'This job did not request docx (or predates this optional export).'
        availability[artifact_id] = dict(available=available, reason=reason)
    return availability


def archive_artifact_availability(archive_dir, report):
    """Per-job artifact availability (Codex's 372 review, item 2): not every
    completed archived_a1_audit job has every ARCHIVE_ARTIFACTS entry on
    disk -- a job whose hydrology_protocol (or fs_protocol) stage itself
    failed has none of that stage's figures at all (build_and_save_report
    never calls that stage's own exporter when its software_stage_status
    isn't 'ok' -- see a1_archived_workflow.build_and_save_report), and even
    a job whose stage succeeded can still legitimately lack
    residual_normality_plot specifically (scipy unavailable on this host --
    see a1_hydrology_protocol.SCIPY_UNAVAILABLE_REASON). Computed once, here,
    at export time from the SAME is_file() fact do_GET's own fixed-artifact
    route already checks per request -- never a second, independently-
    maintained source of truth, and never trusted FROM a client; this is
    what callers may show ahead of fetching, not what gates fetching itself.
    `report` is the top-level workflow report (run_workflow's own
    stage_reports, as built_and_save_report returns it) -- used only to
    recover a specific, already-computed reason for the one case where one
    is cheaply known; every other unavailable entry gets a generic-but-
    honest reason, never a fabricated specific one."""
    hydrology_report = (report.get('stage_reports') or {}).get('hydrology_protocol') or {}
    normality = (hydrology_report.get('protocol') or {}).get('pooled_fit_residual_normality') or {}
    scipy_reason = normality.get('reason') if normality.get('available') is False else None
    availability = {}
    for artifact_id, (relative, _mime) in ARCHIVE_ARTIFACTS.items():
        # Same no_symlink_path + is_file() pair do_GET's own serving route
        # checks (Codex's 376 review: "derive presence only from... existing
        # no_symlink_path/containment/is_file checks") -- not a looser,
        # independent notion of "available" that could claim true for an
        # entry the serving route would itself still refuse.
        parts = Path(relative).parts
        available = no_symlink_path(archive_dir, *parts) and (archive_dir / relative).is_file()
        if available:
            reason = None
        elif artifact_id == 'residual_normality_plot' and scipy_reason:
            reason = scipy_reason
        else:
            reason = 'Not present in this job\'s export.'
        availability[artifact_id] = dict(available=available, reason=reason)
    return availability


def no_symlink_path(root, *segments):
    """Walks from `root` through each of `segments` in turn, rejecting (False)
    if any intermediate or final component along the way is itself a symlink
    -- so a symlink anywhere in the chain (not just at the final component)
    can never be silently followed and trusted by a later os.path.resolve().
    Does not require the path to exist -- a missing component is simply not
    a symlink, and the caller's own existence check (is_file()) still
    applies afterward; this function only answers "was every step along
    this specific chain a real, non-symlinked entry", not "does it exist"."""
    current = Path(root)
    for segment in segments:
        current = current / segment
        if current.is_symlink():
            return False
    return True


def write_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    temp.replace(path)


class Jobs:
    def __init__(self, folder, catalog=None, trace_catalog=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.catalog = catalog
        self.trace_catalog = trace_catalog
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='slope')
        self.items = {}
        for path in self.folder.glob('*/status.json'):
            if not ID.fullmatch(path.parent.name):
                continue
            try:
                item = json.loads(path.read_text())
                if item.get('state') in ('queued', 'running'):
                    item.update(state='interrupted', message='Server stopped before completion; submit a new run.')
                    write_json(path, item)
                self.items[path.parent.name] = item
            except (ValueError, OSError):
                continue

    def update(self, job_id, **fields):
        with self.lock:
            self.items[job_id].update(fields)
            write_json(self.folder / job_id / 'status.json', self.items[job_id])

    def get(self, job_id):
        with self.lock:
            if job_id not in self.items:
                raise KeyError(job_id)
            return dict(self.items[job_id])

    def list(self):
        with self.lock:
            return [dict(x) for x in sorted(self.items.values(), key=lambda x: x['created_utc'], reverse=True)[:50]]

    def submit(self, request):
        request = validate_request(request)
        analysis = request.get('analysis')
        archived = analysis == 'archived_a1_audit'
        trace = analysis == 'archived_calibration_trace'
        if trace:
            # Fail fast, before allocating a job folder: an unknown trace_id or a
            # catalog entry whose files no longer check out is refused here, never
            # queued. Re-resolved again at execute() time, independently.
            if self.trace_catalog is None:
                raise ValueError('No calibration-trace catalog is configured on this server.')
            (trace_config, trace_label, _package, trace_script_sha256,
             trace_report_script_sha256, trace_report_reference_docx_sha256) = (
                calibration_trace_catalog.resolve_entry(self.trace_catalog, request['trace_id']))
            # Deep-copied for the same reason as archived's submitted_identity
            # below: trace_config's own expected_sha256 dict (and the source-
            # script/report-script/reference-report hashes) live on inside
            # self.trace_catalog for as long as the process does, so a shallow
            # snapshot could silently "follow" a later in-place catalog edit
            # between submit and execute. report_script_sha256/report_
            # reference_docx_sha256 are included here too (Codex's 442/446
            # review: "map report settings/pins into the SAME resolved
            # immutable submit-versus-execute identity") so a report-enabled
            # entry's pins are covered by the exact same drift check as the
            # five raw logs/five source scripts, not a second, separate one.
            submitted_trace_identity = copy.deepcopy({
                'config': trace_config, 'source_script_sha256': trace_script_sha256,
                'report_script_sha256': trace_report_script_sha256,
                'report_reference_docx_sha256': trace_report_reference_docx_sha256,
            })
        if archived:
            # Fail fast, before allocating a job folder: an unknown selector or a
            # catalog entry whose run/config no longer checks out is refused here,
            # never queued. Re-resolved again at execute() time, independently.
            if self.catalog is None:
                raise ValueError('No archived-case catalog is configured on this server.')
            resolved_config, label, manifest = archived_catalog.resolve_entry(self.catalog, request['case_id'],
                                                                                request['run_id'])
            # Deep-copied: entry['workflow_config'] (and so resolved_config, a shallow
            # dict(..., run=...) over it) lives on inside self.catalog for as long as the
            # process does, so its nested dicts/lists (e.g. calibration_stages[...].
            # candidate_u) are the SAME objects a later in-place catalog edit would
            # mutate -- a shallow/no-copy snapshot would silently "follow" such an edit
            # and defeat the submit-vs-execute comparison below. manifest, by contrast,
            # is freshly parsed from disk by resolve_entry every call and never shared,
            # but is included here (history_sha256/case_id/backend) so a run whose
            # *content* changed in place -- with the catalog's own expected_history_
            # sha256 updated to match, so resolve_entry's currency check does not by
            # itself object -- is still caught as drift against what submit() recorded.
            submitted_identity = copy.deepcopy({
                'resolved_config': resolved_config,
                'history_sha256': manifest['history_sha256'],
                'manifest_case_id': manifest['case_id'],
                'manifest_backend': manifest['backend'],
            })
        with self.lock:
            if sum(x['state'] in ('queued', 'running') for x in self.items.values()) >= 8:
                raise OverflowError('Eight jobs are already active; wait or cancel one.')
            job_id = uuid.uuid4().hex
            folder = self.folder / job_id
            folder.mkdir()
            write_json(folder / 'request.json', request)
            if archived:
                # A replayed archived audit never touches the live/native inputs below --
                # record the catalog's own identity instead of fabricating a pressure
                # history/source hash this request never supplied. Per Codex's 328
                # review: record the actual server-owned normalized workflow_config
                # (not just the selector), the exact catalog file this ran against,
                # and the source code identity of this workflow's own modules --
                # mirroring the live path's source_sha256 convention below, scoped to
                # the files this analysis type actually touches.
                write_json(folder / 'provenance.json', {
                    'engine': json.loads((ROOT / 'config/engine.json').read_text()),
                    'calculation': 'archived_a1_audit_v1',
                    'archive_selector': {'case_id': request['case_id'], 'run_id': request['run_id']},
                    'archive_label': label,
                    'archive_manifest_case_id': manifest['case_id'],
                    'archive_manifest_backend': manifest['backend'],
                    'archive_history_sha256': manifest['history_sha256'],
                    'archive_resolved_config': resolved_config,
                    'archive_catalog_source': self.catalog.get('source'),
                    'source_sha256': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                        for name in ('backend/server.py', 'backend/workflow.py', 'backend/archived_catalog.py',
                                     'validation/a1_archived_workflow.py', 'validation/a1_calibration_objective.py',
                                     'validation/a1_fs_protocol.py', 'validation/a1_hydrology_protocol.py',
                                     'validation/analytical_reference.py', 'validation/case_report.py',
                                     'validation/external_cases.py', 'validation/reference_history.py',
                                     'validation/a1_workbook.py', 'validation/a1_report_writer.py',
                                     'validation/a1_report_context.py', 'validation/a1_narrative_report.py',
                                     'validation/a1_report_lib.py', 'validation/a1_pressure_report_figure.py')},
                    'ohq_hydrology_requested': False,
                })
            elif trace:
                # Mirrors the archived branch above exactly, scoped to this
                # capability's own simpler identity (no manifest/backend/history
                # to record -- a calibration-trace package has none of those; its
                # own resolved config IS its complete identity).
                # Per Codex's 442/446 review: the implementation file hash list
                # must also cover calibration_trace_report.py/a1_report_lib.py
                # when this entry's docx is requested -- they are load-bearing
                # for the Word output but were not previously part of this
                # capability's own identity (they are read bytes-only here,
                # same as every other entry in this dict; never imported for
                # this purpose).
                trace_implementation_files = ('backend/server.py', 'backend/workflow.py',
                    'backend/calibration_trace_catalog.py', 'validation/calibration_trace.py',
                    'validation/external_cases.py', 'validation/reference_history.py')
                if trace_config.get('docx', False):
                    trace_implementation_files += ('validation/calibration_trace_report.py',
                                                    'validation/a1_report_lib.py')
                write_json(folder / 'provenance.json', {
                    'engine': json.loads((ROOT / 'config/engine.json').read_text()),
                    'calculation': 'archived_calibration_trace_v1',
                    'trace_selector': {'trace_id': request['trace_id']},
                    'trace_label': trace_label,
                    'trace_resolved_config': trace_config,
                    'trace_source_script_sha256': trace_script_sha256,
                    'trace_report_script_sha256': trace_report_script_sha256,
                    'trace_report_reference_docx_sha256': trace_report_reference_docx_sha256,
                    'trace_units': 'Parameter and metric units (THS/MW/KS/rmse/bias/maxabs/Jfs/etc.) are '
                        'recorded exactly as the source scripts stored them and are not independently '
                        'established or converted by this project; "cpu" is a source-recorded field, not a '
                        'benchmark performed here.',
                    'trace_catalog_source': self.trace_catalog.get('source'),
                    'source_sha256': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                        for name in trace_implementation_files},
                    'ohq_hydrology_requested': False,
                })
            else:
                section = analysis in ('seepage_2d','seepage_2d_uncertainty','seepage_2d_mcmc')
                # Snapshot the requested coupling and relevant source identities.
                write_json(folder / 'provenance.json', {
                    'engine': json.loads((ROOT / 'config/engine.json').read_text()),
                    'calculation': f'native_{analysis}_v1' if section else 'infinite_slope_reference_v1',
                    'source_sha256': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                        for name in ('stability/infinite_slope.py', 'stability/ohq_diagnostic.py', 'components/infinite_slope.json', 'uncertainty/ensemble.py', 'backend/server.py', 'backend/workflow.py', 'hydrology/column.py', 'hydrology/section.py', 'hydrology/native_grid.py', 'hydrology/rainfall.py', 'uncertainty/coupled.py', 'uncertainty/section.py', 'uncertainty/section_mcmc.py', 'components/column_boundaries.json', 'components/cell_centred_column.json', 'components/reviewed_surface.json', 'OpenHydroQual/resources/unsaturated_soil.json', 'OpenHydroQual/resources/main_components.json')},
                    'stability_engine': request.get('stability_engine'),
                    'pressure_source': request.get('pressure_source'),
                    'ohq_hydrology_requested': section or request.get('pressure_source') == 'ohq_column',
                })
            self.items[job_id] = {'id': job_id, 'state': 'queued', 'progress': 0,
                'mode': request.get('mode', analysis), 'samples': request.get('samples', 1),
                'created_utc': datetime.now(timezone.utc).isoformat(), 'message': 'Waiting for worker.'}
            self.update(job_id)
            self.pool.submit(self.execute, job_id, request, submitted_identity if archived else None,
                              submitted_trace_identity if trace else None)
            return self.get(job_id)

    def execute(self, job_id, request, submitted_identity=None, submitted_trace_identity=None):
        try:
            with self.lock:
                if self.items[job_id]['state'] in ('cancelled','interrupted'):
                    return
                self.update(job_id, state='running', message='Starting calculation.')
            def cancelled():
                return self.get(job_id)['state'] in ('cancelled','interrupted')
            if request.get('analysis') == 'archived_a1_audit':
                result = self._execute_archived(job_id, request, cancelled, submitted_identity)
            elif request.get('analysis') == 'archived_calibration_trace':
                result = self._execute_calibration_trace(job_id, request, cancelled, submitted_trace_identity)
            else:
                result = execute(request, self.folder / job_id,
                                 lambda value: self.update(job_id, progress=value),
                                 lambda text: self.update(job_id, message=text), cancelled)
            with self.lock:
                if cancelled():
                    return
                write_json(self.folder / job_id / 'result.json', result)
                self.update(job_id, state='completed', progress=1, message='Results ready.')
        except InterruptedError:
            pass
        except Exception as error:
            with self.lock:
                if self.items[job_id]['state'] not in ('cancelled','interrupted'):
                    self.update(job_id, state='failed', message=str(error))

    def _execute_archived(self, job_id, request, cancelled, submitted_identity):
        """Dispatches directly to the accepted archived workflow -- never
        backend.workflow's own execute(), even though that module exists and
        even if native OHQ is available on this host (hydrology.column.ready()
        is never consulted here). Re-resolves the catalog entry independently
        of submit()'s own preflight, per the same currency check load_run
        always performs -- this still catches a run that was moved, deleted,
        or edited on disk since submit. Per Codex's 332 review (a controlled
        probe showed a job completing successfully using a DIFFERENT
        workflow_config than the one recorded in its own provenance.json,
        after the SAME (case_id, run_id) selector was re-registered to a
        different run/config between submit and execute) and Codex's 334
        follow-up (two gaps in that first fix: (1) the submitted snapshot
        was a shallow dict(workflow_config, run=...) sharing nested dicts/
        lists with the live, long-lived catalog object -- an in-place
        mutation of e.g. calibration_stages[...].candidate_u between submit
        and execute was invisible to the comparison, since both sides were
        really looking at the same mutated objects; (2) comparing only
        workflow_config/run never catches a run whose *content* changed in
        place with the catalog's own expected_history_sha256 updated to
        match, since resolve_entry's currency check then has nothing to
        object to and resolved_config's own text is unchanged) -- the
        freshly re-resolved config AND the freshly re-loaded manifest's own
        history_sha256/case_id/backend must *all* still match the deep-
        copied identity submit() already captured and recorded, or this
        job's provenance would describe an identity it never actually ran
        against -- refusing to silently execute against a selector or a run
        whose content now means something else is not a currency check
        (the entry may still be perfectly valid on its own), it is a
        provenance-integrity check. Per Codex's 328 review item 2, also
        exports the accepted report/plot/CSV artifact set -- via the same
        accepted build_and_save_report this workflow already has, never a
        new exporter or a second scoring pass -- into this job's own
        archive/ subfolder, so the job's `completed` state means both the
        computation AND its export succeeded; an export-only failure (the
        subfolder already exists, a disk error, build_and_save_report's
        own internal consistency check) fails the job exactly like any
        other exception here, distinct from a genuine stage/software
        failure (a software_stage_status entry that is not 'ok'), which
        also fails the job but after build_and_save_report has already
        written whatever partial/degraded export it could -- this job
        ending up anything other than 'completed' is what keeps the
        archive/ artifact routes from ever serving it (see do_GET), not a
        separate gate here. A finished audit reporting all_known_source_
        criteria_pass=False is not a failure of either kind -- it is the
        completed scientific diagnostic this audit exists to produce, and
        is returned (and exported) normally."""
        if cancelled():
            raise InterruptedError('Run cancelled.')
        self.update(job_id, message='Resolving the registered archived case.', progress=.1)
        resolved_config, _, manifest = archived_catalog.resolve_entry(self.catalog, request['case_id'],
                                                                        request['run_id'])
        current_identity = {
            'resolved_config': resolved_config,
            'history_sha256': manifest['history_sha256'],
            'manifest_case_id': manifest['case_id'],
            'manifest_backend': manifest['backend'],
        }
        if current_identity != submitted_identity:
            raise RuntimeError(
                f"The registered catalog entry for {request['case_id']!r}/{request['run_id']!r} changed "
                "between submit and execute: the configuration and/or the run's own content/identity "
                "resolved now no longer matches what was already recorded in this job's own "
                "provenance.json at submit time. Refusing to execute against a selector or a run whose "
                "content no longer means what was queued; re-submit if this change is expected.")
        if cancelled():
            raise InterruptedError('Run cancelled.')
        self.update(job_id, message='Running the archived-audit workflow and exporting its artifacts.',
                    progress=.3)
        # Per Codex's 390 review: resolved_config is passed through exactly as
        # resolve_entry returned it and current_identity above already checked
        # it -- never a patched copy. xlsx (the one nine-sheet source-
        # comparison workbook) and docx (the narrative Word report) are
        # therefore the registered catalog entry's own workflow_config.xlsx/
        # workflow_config.docx, each a strict bool default False (validate_
        # config already enforced this during resolve_entry's own preflight
        # above), never a value this dispatch method invents. An operator who
        # wants either built by default for a given portal entry registers
        # workflow_config.xlsx=true/workflow_config.docx=true on that catalog
        # entry explicitly; the browser itself still only ever sends case_id/
        # run_id. A job whose
        # entry did not request either, or one predating these features
        # entirely, simply has no workbook/docx_report, exactly like a job
        # predating any other one of these fixed artifacts (see archive_
        # artifact_availability's existing legacy-job handling).
        report, archive_dir = build_and_save_report(resolved_config, self.folder / job_id / 'archive')
        failed = {name: status for name, status in report['software_stage_status'].items()
                  if status['status'] != 'ok'}
        if failed:
            raise RuntimeError(f'Archived-audit stage(s) failed: {failed}')
        # Computed only on this, the genuine completed path -- a job that ends
        # up anything other than 'completed' never has its archive/ routes
        # served at all (do_GET's own state check), so there is no reachable
        # "whole stage failed" case here to additionally account for: every
        # unavailable entry below is the narrower, already-documented kind
        # (e.g. scipy missing for residual_normality_plot, or a legacy job
        # from before a given figure existed).
        return dict(report, archive_artifact_availability=archive_artifact_availability(archive_dir, report))

    def _execute_calibration_trace(self, job_id, request, cancelled, submitted_trace_identity):
        """Mirrors `_execute_archived` exactly, scoped to this capability's own
        simpler shape: re-resolves the registered trace_id independently of
        submit()'s own preflight (load_calibration_trace_package's own hash
        check is the currency check here), and refuses to proceed if the
        config now resolved differs from what submit() already recorded --
        same provenance-integrity reasoning as the archived path, not a
        second, different check."""
        if cancelled():
            raise InterruptedError('Run cancelled.')
        self.update(job_id, message='Resolving the registered calibration-trace package.', progress=.1)
        (trace_config, _label, _package, trace_script_sha256,
         trace_report_script_sha256, trace_report_reference_docx_sha256) = (
            calibration_trace_catalog.resolve_entry(self.trace_catalog, request['trace_id']))
        resolved_identity = {
            'config': trace_config, 'source_script_sha256': trace_script_sha256,
            'report_script_sha256': trace_report_script_sha256,
            'report_reference_docx_sha256': trace_report_reference_docx_sha256,
        }
        if resolved_identity != submitted_trace_identity:
            raise RuntimeError(
                f"The registered calibration-trace catalog entry for {request['trace_id']!r} changed "
                "between submit and execute: the configuration or source-script hashes resolved now no "
                "longer match what was already recorded in this job's own provenance.json at submit time. "
                "Refusing to execute against a selector whose content no longer means what was queued; "
                "re-submit if this change is expected.")
        if cancelled():
            raise InterruptedError('Run cancelled.')
        self.update(job_id, message='Loading the archived calibration trials and exporting the trace report.',
                    progress=.3)
        trace_dir = self.folder / job_id / 'trace'
        package, _output = build_and_save_trace_report(trace_config, trace_dir)
        return dict(package, trace_artifact_availability=
                    trace_artifact_availability(trace_dir, trace_config.get('docx', False)))

    def cancel(self, job_id):
        with self.lock:
            item = self.get(job_id)
            if item['state'] not in ('queued', 'running'):
                raise ValueError('Only queued or running jobs can be cancelled.')
            self.update(job_id, state='cancelled', message='Cancelled by user.')
            return self.get(job_id)

    def close(self):
        with self.lock:
            for job_id,item in self.items.items():
                if item['state'] in ('queued','running'):
                    self.update(job_id,state='interrupted',message='Server stopped; submit a new run to restart.')
        self.pool.shutdown(wait=True,cancel_futures=True)


def handler_for(jobs):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # Request paths only, never input payloads.
            super().log_message(format, *args)

        def send(self, code, data, mime='application/json'):
            body = json.dumps(data, allow_nan=False).encode() if mime == 'application/json' else data
            self.send_response(code)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            port = self.server.server_port
            hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
            host = self.headers.get('Host', '')
            origin = self.headers.get('Origin')
            if host not in hosts or (origin and origin != f'http://{host}'):
                self.send(403, {'error': 'This local app accepts same-origin localhost requests only.'})
                return False
            return True

        def do_GET(self):
            if not self.allowed():
                return
            path = urlsplit(self.path).path
            assets = {'/': ('index.html', 'text/html; charset=utf-8'),
                      '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                      '/style.css': ('style.css', 'text/css; charset=utf-8')}
            if path in assets:
                name, mime = assets[path]
                return self.send(200, (FRONTEND / name).read_bytes(), mime)
            if path == '/examples/seepage-2d.json':
                return self.send(200, json.loads((ROOT/'models/seepage_2d_example.json').read_text()))
            if path == '/api/health':
                return self.send(200, {'status': 'ok', 'pressure_modes': ['prescribed_history', 'ohq_column'],
                    'ohq_hydrology_available': ready(), 'ohq_mcmc_available': mcmc_binary() is not None,
                    'archive_catalog_configured': jobs.catalog is not None,
                    'calibration_trace_catalog_configured': jobs.trace_catalog is not None,
                    'engine': json.loads((ROOT / 'config/engine.json').read_text())})
            if path == '/api/archived-cases':
                if jobs.catalog is None:
                    return self.send(200, {'configured': False, 'cases': []})
                return self.send(200, {'configured': True, 'cases': archived_catalog.list_entries(jobs.catalog)})
            if path == '/api/calibration-traces':
                if jobs.trace_catalog is None:
                    return self.send(200, {'configured': False, 'traces': []})
                return self.send(200, {'configured': True,
                                        'traces': calibration_trace_catalog.list_entries(jobs.trace_catalog)})
            if path == '/api/jobs':
                return self.send(200, {'jobs': jobs.list()})
            parts = path.strip('/').split('/')
            if len(parts) in (3, 4, 5) and parts[:2] == ['api', 'jobs'] and ID.fullmatch(parts[2]):
                try:
                    item = jobs.get(parts[2])
                    if len(parts) == 3:
                        return self.send(200, item)
                    if len(parts) == 4 and parts[3] in ('request', 'result', 'provenance'):
                        if parts[3] == 'result' and item['state'] != 'completed':
                            return self.send(409, {'error': 'Results are not available.'})
                        data = json.loads((jobs.folder / parts[2] / f'{parts[3]}.json').read_text())
                        if parts[3] == 'result' and (set(ARCHIVE_ARTIFACTS) -
                                                      set(data.get('archive_artifact_availability', {}))):
                            # A completed archived job whose saved result.json either predates
                            # this field entirely (Codex's 378 review), or has it but predates
                            # a since-added ARCHIVE_ARTIFACTS entry (the field exists but is
                            # missing that entry's own key -- e.g. docx_report, added after
                            # this job ran): hydrate/refresh it here, at serve time, from that
                            # job's own current archive files -- never inventing availability
                            # for a file its export never wrote, and never rewriting the job's
                            # own stored result.json (the file on disk stays exactly what that
                            # job actually produced). Recomputing wholesale rather than only
                            # merging in the missing keys is safe: every already-present key's
                            # own is_file() fact is unchanged, so it recomputes identically. A
                            # non-archived job never has an archive/ subfolder, so this is a
                            # no-op for it.
                            archive_dir = jobs.folder / parts[2] / 'archive'
                            if archive_dir.is_dir():
                                data = dict(data, archive_artifact_availability=
                                            archive_artifact_availability(archive_dir, data))
                        if parts[3] == 'result' and (set(TRACE_ARTIFACTS) -
                                                      set(data.get('trace_artifact_availability', {}))):
                            # Same reasoning as the ARCHIVE_ARTIFACTS backfill immediately
                            # above, for this capability's own three optional entries
                            # (TRACE_DOCX_ARTIFACTS) added this tick -- a completed trace
                            # job's saved result.json necessarily predates trace_artifact_
                            # availability entirely, since this field did not exist before
                            # now. A non-trace job never has a trace/ subfolder, so this is
                            # a no-op for it. docx_requested comes from this job's own
                            # already-written provenance.json (recorded at submit time,
                            # before execute ever runs) -- never re-resolved from the live
                            # catalog, which could have changed since this job ran.
                            trace_dir = jobs.folder / parts[2] / 'trace'
                            if trace_dir.is_dir():
                                provenance = json.loads((jobs.folder / parts[2] / 'provenance.json').read_text())
                                docx_requested = provenance.get('trace_resolved_config', {}).get('docx', False)
                                data = dict(data, trace_artifact_availability=
                                            trace_artifact_availability(trace_dir, docx_requested))
                        return self.send(200, data)
                    if len(parts) == 5 and parts[3] == 'archive':
                        # Fixed, curated artifact IDs only (ARCHIVE_ARTIFACTS) -- never a
                        # client-supplied path -- and only once the job itself has
                        # completed (a failed/cancelled/still-running job never has a
                        # trustworthy, fully-exported archive/ to serve from, even if
                        # some files happen to exist on disk).
                        if item['state'] != 'completed':
                            return self.send(409, {'error': 'Archived-audit artifacts are not available '
                                                             'until the job completes.'})
                        if parts[4] not in ARCHIVE_ARTIFACTS:
                            return self.send(404, {'error': 'Not found.'})
                        relative, mime = ARCHIVE_ARTIFACTS[parts[4]]
                        if not no_symlink_path(jobs.folder, parts[2], 'archive', *Path(relative).parts):
                            # Resolving archive_dir (or the final artifact path) before
                            # comparing -- the naive version of this check -- follows a
                            # symlink at ANY component along the way (the job's own
                            # directory, its archive/ subfolder, or a stage subfolder) and
                            # silently shifts the containment baseline to wherever it
                            # points, so an artifact_path built from that same shifted
                            # base then trivially satisfies "is inside archive_dir", even
                            # though the job's own archive/ was never really there at all.
                            # Caught by Codex's 336/A25 review (a synthetic job folder, own
                            # marker file, first with just archive/ itself a symlink, then
                            # -- A25's fuller "jobs root -> job root -> archive ->
                            # artifact" guidance -- with the JOB directory itself a
                            # symlink, which a check only at the archive/ level still
                            # missed): both served 200 with the marker's content before
                            # this walk existed, now 404. Neither is reachable through
                            # this server's own normal job lifecycle (job directories are
                            # created once by a plain folder.mkdir() in submit(), and
                            # build_and_save_report's own new_output always does
                            # mkdir(parents=True, exist_ok=False), which can never produce
                            # nor tolerate a pre-existing symlink at either level) -- this
                            # still never trusts that invariant from the serving side.
                            return self.send(404, {'error': 'Not found.'})
                        archive_dir = (jobs.folder / parts[2] / 'archive').resolve()
                        artifact_path = (archive_dir / relative).resolve()
                        if archive_dir not in artifact_path.parents or not artifact_path.is_file():
                            return self.send(404, {'error': 'Not found.'})
                        if mime == 'application/json':
                            # send()'s own JSON branch re-encodes its `data` argument via
                            # json.dumps -- it must be given the parsed object, like every
                            # other JSON route here, never raw already-encoded bytes.
                            return self.send(200, json.loads(artifact_path.read_text()))
                        return self.send(200, artifact_path.read_bytes(), mime)
                    if len(parts) == 5 and parts[3] == 'trace':
                        # Mirrors the 'archive' artifact route immediately above exactly
                        # (fixed IDs only, same no_symlink_path + containment + is_file
                        # discipline) -- this capability's own job-folder subfolder name
                        # ('trace') is deliberately distinct from A1's ('archive') so the
                        # two never share a code path or an on-disk namespace.
                        if item['state'] != 'completed':
                            return self.send(409, {'error': 'Calibration-trace artifacts are not available '
                                                             'until the job completes.'})
                        if parts[4] not in TRACE_ARTIFACTS:
                            return self.send(404, {'error': 'Not found.'})
                        relative, mime = TRACE_ARTIFACTS[parts[4]]
                        if not no_symlink_path(jobs.folder, parts[2], 'trace', *Path(relative).parts):
                            return self.send(404, {'error': 'Not found.'})
                        trace_dir = (jobs.folder / parts[2] / 'trace').resolve()
                        artifact_path = (trace_dir / relative).resolve()
                        if trace_dir not in artifact_path.parents or not artifact_path.is_file():
                            return self.send(404, {'error': 'Not found.'})
                        if mime == 'application/json':
                            return self.send(200, json.loads(artifact_path.read_text()))
                        return self.send(200, artifact_path.read_bytes(), mime)
                except KeyError:
                    pass
            self.send(404, {'error': 'Not found.'})

        def do_POST(self):
            if not self.allowed():
                return
            if self.path != '/api/jobs':
                return self.send(404, {'error': 'Not found.'})
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                return self.send(415, {'error': 'Use application/json.'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 262144:
                    return self.send(413, {'error': 'Request must be between 1 and 262144 bytes.'})
                request = json.loads(self.rfile.read(length))
                self.send(202, jobs.submit(request))
            except (ValueError, TypeError) as error:
                self.send(400, {'error': str(error)})
            except OverflowError as error:
                self.send(429, {'error': str(error)})

        def do_DELETE(self):
            if not self.allowed():
                return
            parts = self.path.strip('/').split('/')
            if len(parts) != 3 or parts[:2] != ['api', 'jobs'] or not ID.fullmatch(parts[2]):
                return self.send(404, {'error': 'Not found.'})
            try:
                self.send(200, jobs.cancel(parts[2]))
            except KeyError:
                self.send(404, {'error': 'Not found.'})
            except ValueError as error:
                self.send(409, {'error': str(error)})
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--jobs-dir', type=Path, default=ROOT / 'results/jobs')
    parser.add_argument('--archive-catalog', type=Path, default=None,
        help='Optional operator-maintained archived-case catalog (see config/archive_catalog.example.json). '
             'Omit to run with no archived-case feature, exactly as before this option existed.')
    parser.add_argument('--calibration-trace-catalog', type=Path, default=None,
        help='Optional operator-maintained calibration-trace catalog (see '
             'config/calibration_trace_catalog.example.json). Omit to run with no calibration-trace feature.')
    args = parser.parse_args()
    # A configured but malformed/unreadable catalog fails startup rather than silently
    # running with the feature disabled -- an operator should see their own mistake.
    catalog = archived_catalog.load_catalog(args.archive_catalog) if args.archive_catalog else None
    trace_catalog = (calibration_trace_catalog.load_catalog(args.calibration_trace_catalog)
                      if args.calibration_trace_catalog else None)
    jobs = Jobs(args.jobs_dir, catalog=catalog, trace_catalog=trace_catalog)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(jobs))
    print(f'OHQ-Slope running at http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        jobs.close()

if __name__ == '__main__':
    main()
