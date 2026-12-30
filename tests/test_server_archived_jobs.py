"""Component 2 of task 323 (Codex A18/322, practical guidance in A20/326):
wiring the hardened operator archived-case catalog into the existing job
queue/HTTP API, as a new analysis='archived_a1_audit' type -- dispatched
directly to the already-accepted `a1_archived_workflow.build_and_save_
report` (which itself calls `run_workflow` once, then exports; per Codex's
328 review item 2), never through backend.workflow's own live/native
execute(), even though native OHQ is available on this host (hydrology.
column.ready() is True here; see tests/test_archived_catalog.py and
validation/a1_archived_workflow.py's own suite for the catalog and
workflow layers this builds on -- not repeated here).

Deliberately does NOT import or exercise anything from tests/test_server.py
directly (that module's HTTPTests class holds several
@unittest.skipUnless(ready(), ...) cases that would trigger a real native
solve on this host) -- this file is entirely free of native OHQ, and can
always be run as a whole without that risk.
"""
from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from backend import archived_catalog
from backend.server import ARCHIVE_ARTIFACTS, Jobs, archive_artifact_availability, handler_for
from validation.a1_calibration_objective import decode_parameters
from validation.external_cases import A1_CASE
from validation.reference_history import SCHEMA, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
REAL_CATALOG = DROPBOX_ROOT / 'Progress/323_Worker_Archived_Catalog_Portal_2026-12-30/archive_catalog.json'
_real_archive_available = REAL_CATALOG.is_file() and REAL_RUN.is_dir()


def _workflow_config(case_id=A1_CASE):
    return dict(case_id=case_id,
                calibration_stages=dict(full_26h=dict(model_variant='full_raw', through_h_inclusive=26,
                                                        candidate_u=[0.5] * 8),
                                         split_20h=dict(model_variant='split_raw', through_h_inclusive=20,
                                                         candidate_u=[0.5] * 8)))


def _minimal_run(folder):
    """A run with only P4 present -- deliberately too sparse for any stage to
    complete (every stage reports status='stage_failed'; verified directly
    against validation.a1_archived_workflow.run_workflow before writing this
    helper). Used ONLY to exercise the genuine stage-failure path below --
    never to claim a scientific result. The real registered archive (below)
    is used for every happy-path assertion. Carries a source_snapshot bound
    to _workflow_config()'s own default candidate_u=[0.5]*8 (both stages),
    required since Codex's 330 review made candidate-binding an always-on
    preflight check: without a genuinely bound snapshot the submit() calls
    below would fail at that preflight, never reaching the genuine sparse-
    data stage failure this fixture exists to exercise."""
    folder = Path(folder)
    folder.mkdir(parents=True)
    rows = [row(0, 'pore_pressure', 'P4', 'observations', 1.0), row(1, 'pore_pressure', 'P4', 'observations', 1.0)]
    write_history(folder / 'history.csv', rows)
    snapshot_dir = folder / 'source_snapshot'
    snapshot_dir.mkdir()
    snapshot_path = snapshot_dir / 'params_A1.json'
    bound_params = decode_parameters([0.5] * 8)
    write_json(snapshot_path, dict(full=bound_params, split=bound_params))
    write_json(folder / 'manifest.json', dict(schema=SCHEMA, case_id=A1_CASE, backend='test', state='completed',
                                               history_sha256=sha256(folder / 'history.csv'),
                                               source_sha256={'params_A1.json': sha256(snapshot_path)}))
    return folder


def _catalog_with_minimal_run(path, run_dir):
    entry = dict(case_id='case_a', run_id='run_a', label='minimal fixture', run=str(run_dir),
                 expected_history_sha256=sha256(run_dir / 'history.csv'), workflow_config=_workflow_config())
    write_json(path, dict(schema=archived_catalog.CATALOG_SCHEMA, cases=[entry]))
    return archived_catalog.load_catalog(path)


class SubmitDispatchTests(unittest.TestCase):
    """Direct Jobs calls, no HTTP -- submit()'s own preflight/provenance
    branching and execute()'s own dispatch branching."""

    def test_submit_without_catalog_configured_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            jobs = Jobs(temp)  # catalog=None, exactly as every caller before this tick did
            try:
                with self.assertRaisesRegex(ValueError, 'No archived-case catalog'):
                    jobs.submit(dict(analysis='archived_a1_audit', case_id='x', run_id='y'))
                self.assertEqual(jobs.list(), [])  # rejected before a job folder was ever created
            finally:
                jobs.close()

    def test_submit_unknown_selector_is_rejected_before_queueing(self):
        with tempfile.TemporaryDirectory() as temp:
            run_dir = _minimal_run(Path(temp) / 'run')
            catalog = _catalog_with_minimal_run(Path(temp) / 'catalog.json', run_dir)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            try:
                with self.assertRaises(archived_catalog.CatalogError):
                    jobs.submit(dict(analysis='archived_a1_audit', case_id='nope', run_id='nope'))
                self.assertEqual(jobs.list(), [])
            finally:
                jobs.close()

    def test_submit_rejects_extra_or_reserved_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            run_dir = _minimal_run(Path(temp) / 'run')
            catalog = _catalog_with_minimal_run(Path(temp) / 'catalog.json', run_dir)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            try:
                with self.assertRaises(ValueError):
                    jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a',
                                      seismic_load=dict(kh=.1)))
                with self.assertRaises(ValueError):
                    jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a',
                                      candidate_u=[0.9] * 8))
            finally:
                jobs.close()

    def test_genuine_stage_failure_marks_job_failed_not_completed(self):
        """The minimal fixture's every stage reports stage_failed (verified
        above, and independently by validation's own suite) -- a real
        software/data failure, never all_known_source_criteria_pass=False
        alone, must make the job 'failed'."""
        with tempfile.TemporaryDirectory() as temp:
            run_dir = _minimal_run(Path(temp) / 'run')
            catalog = _catalog_with_minimal_run(Path(temp) / 'catalog.json', run_dir)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            try:
                job = jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a'))
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                    time.sleep(.01)
                item = jobs.get(job['id'])
                self.assertEqual(item['state'], 'failed')
                self.assertIn('stage_failed', item['message'])
            finally:
                jobs.close()

    @unittest.skipUnless(_real_archive_available, 'Real registered archive not present on this host.')
    def test_archived_job_never_falls_through_to_live_execute(self):
        """backend.server.execute (the live/native dispatch function) is
        patched to raise a distinctive error if called at all. The real
        catalog entry completes successfully regardless -- proving the
        archived path never reaches it, not merely that it wasn't observed
        to."""
        with tempfile.TemporaryDirectory() as temp:
            catalog = archived_catalog.load_catalog(REAL_CATALOG)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            try:
                with mock.patch('backend.server.execute',
                                 side_effect=AssertionError('LIVE EXECUTE CALLED for an archived-audit request')):
                    job = jobs.submit(dict(analysis='archived_a1_audit', case_id='a1_reference', run_id='seed7'))
                    deadline = time.monotonic() + 60
                    while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                        time.sleep(.01)
                    item = jobs.get(job['id'])
                self.assertEqual(item['state'], 'completed', item.get('message'))
            finally:
                jobs.close()

    def test_failed_export_marks_job_failed_not_completed(self):
        """Codex A21/328 item 2's own required test category: an export-
        step failure (build_and_save_report itself raising) must fail the
        job, distinctly from a genuine stage/software failure -- here every
        calibration/protocol stage succeeds (unlike the sparse-fixture test
        above), so this isolates the export step itself as the failure."""
        with tempfile.TemporaryDirectory() as temp:
            run_dir = _minimal_run(Path(temp) / 'run')
            catalog = _catalog_with_minimal_run(Path(temp) / 'catalog.json', run_dir)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            try:
                with mock.patch('backend.server.build_and_save_report',
                                 side_effect=OSError('simulated export-step disk failure')):
                    job = jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a'))
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                        time.sleep(.01)
                item = jobs.get(job['id'])
                self.assertEqual(item['state'], 'failed')
                self.assertIn('simulated export-step disk failure', item['message'])
                self.assertFalse((jobs.folder / job['id'] / 'archive').exists())
            finally:
                jobs.close()

    def test_resolved_config_passed_to_export_unchanged_no_xlsx_forced(self):
        """Codex's 390 review, item 1: _execute_archived must pass
        resolve_entry's own resolved_config into build_and_save_report
        unchanged -- never a patched dict(resolved_config, xlsx=True) copy.
        Captures the exact dict build_and_save_report is called with (via a
        side_effect that records then raises, the same cheap sparse-fixture
        pattern as test_failed_export_marks_job_failed_not_completed above,
        so this needs no real archive) and checks it is identical to, and
        not merely equal in content to coincidentally, what the registered
        entry actually declares: no 'xlsx' key at all, since _workflow_config
        never registers one."""
        with tempfile.TemporaryDirectory() as temp:
            run_dir = _minimal_run(Path(temp) / 'run')
            catalog = _catalog_with_minimal_run(Path(temp) / 'catalog.json', run_dir)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            captured = []

            def capture_and_raise(config, _output):
                captured.append(config)
                raise OSError('simulated export-step disk failure')

            try:
                with mock.patch('backend.server.build_and_save_report', side_effect=capture_and_raise):
                    job = jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a'))
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                        time.sleep(.01)
                self.assertEqual(len(captured), 1)
                self.assertNotIn('xlsx', captured[0])
                self.assertEqual(captured[0], dict(_workflow_config(), run=str(run_dir)))
            finally:
                jobs.close()

    def test_catalog_mutation_between_submit_and_execute_fails_the_job(self):
        """Codex's 332 review: a controlled probe (in-memory catalog
        mutation between submit's preflight and execute's independent
        re-resolve, a run_workflow test double only -- no native/source
        solve) showed a job completing successfully using a DIFFERENT
        workflow_config than the one already recorded in its own
        provenance.json. Reproduced here the same way: resolve_entry is
        spied so that, on its SECOND call (execute's own re-resolve), the
        SAME (case_id, run_id) selector is re-registered to a config
        carrying a different marker (bootstrap_seed) before the real
        resolve runs. Confirms this now fails the job instead of silently
        completing with drifted provenance."""
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            run_dir = _minimal_run(temp_path / 'run')

            def config(marker):
                cfg = _workflow_config()
                cfg['bootstrap_seed'] = marker
                return cfg

            entry = dict(case_id='case_a', run_id='run_a', label='v7', run=str(run_dir),
                         expected_history_sha256=sha256(run_dir / 'history.csv'), workflow_config=config(7))
            catalog_path = temp_path / 'catalog.json'
            write_json(catalog_path, dict(schema=archived_catalog.CATALOG_SCHEMA, cases=[entry]))
            catalog = archived_catalog.load_catalog(catalog_path)
            jobs = Jobs(temp_path / 'jobs', catalog=catalog)
            real_resolve = archived_catalog.resolve_entry
            calls = []

            def spy_resolve(cat, case_id, run_id):
                calls.append(1)
                if len(calls) == 2:
                    cat['entries'][(case_id, run_id)] = dict(
                        case_id=case_id, run_id=run_id, label='v19', run=str(run_dir),
                        expected_history_sha256=sha256(run_dir / 'history.csv'), workflow_config=config(19))
                return real_resolve(cat, case_id, run_id)
            try:
                with mock.patch.object(archived_catalog, 'resolve_entry', side_effect=spy_resolve):
                    job = jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a'))
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                        time.sleep(.01)
                item = jobs.get(job['id'])
                self.assertEqual(len(calls), 2)
                self.assertEqual(item['state'], 'failed')
                self.assertIn('changed between submit and execute', item['message'])
                provenance = json.loads((jobs.folder / job['id'] / 'provenance.json').read_text())
                self.assertEqual(provenance['archive_resolved_config']['bootstrap_seed'], 7)
            finally:
                jobs.close()

    def test_submitted_identity_is_independent_of_later_nested_catalog_mutation(self):
        """Codex's 334 follow-up, gap (1): the first drift guard captured
        `dict(entry['workflow_config'], run=...)` -- a SHALLOW copy. Its
        nested values (e.g. calibration_stages) were the SAME objects the
        live, long-lived catalog holds, so an in-place mutation of a
        nested dict/list -- never reassigning calibration_stages or
        workflow_config themselves, which is the only case a shallow
        top-level dict() call could have isolated -- was invisible to the
        submit-vs-execute comparison: both sides were really looking at
        the same, already-mutated object. Isolated here from resolve_
        entry's own unrelated validation (candidate-binding, shape
        checks) by mocking resolve_entry directly to return a shared,
        mutable nested dict and mutating it in place on the second call --
        this tests only the identity-capture mechanism itself."""
        with tempfile.TemporaryDirectory() as temp:
            run_dir = _minimal_run(Path(temp) / 'run')
            catalog = _catalog_with_minimal_run(Path(temp) / 'catalog.json', run_dir)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            shared_stages = {'full_26h': {'model_variant': 'full_raw', 'through_h_inclusive': 26,
                                           'candidate_u': [0.5] * 8}}
            base_config = dict(case_id=A1_CASE, run=str(run_dir), calibration_stages=shared_stages)
            manifest = dict(case_id=A1_CASE, backend='test', history_sha256='h0')
            calls = []

            def fake_resolve(cat, case_id, run_id):
                calls.append(1)
                if len(calls) == 2:
                    # In-place mutation of the SHARED nested list -- base_config and
                    # calibration_stages themselves are never reassigned/replaced.
                    shared_stages['full_26h']['candidate_u'][0] = 99.0
                return base_config, 'label', manifest

            def fake_build_and_save_report(config, output):
                return dict(schema='test', case_id=config['case_id'], run=config['run'], run_backend='test',
                            history_sha256='h', stage_configs={}, software_stage_status={}, stage_reports={},
                            scientific_summary={'candidate_u0_used':
                                config['calibration_stages']['full_26h']['candidate_u'][0]}), output
            try:
                with mock.patch.object(archived_catalog, 'resolve_entry', side_effect=fake_resolve), \
                     mock.patch('backend.server.build_and_save_report', side_effect=fake_build_and_save_report):
                    job = jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a'))
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                        time.sleep(.01)
                item = jobs.get(job['id'])
                self.assertEqual(len(calls), 2)
                self.assertEqual(item['state'], 'failed', item.get('message'))
                self.assertIn('changed between submit and execute', item['message'])
            finally:
                jobs.close()

    def test_submitted_identity_is_independent_of_later_history_content_change(self):
        """Codex's 334 follow-up, gap (2): comparing only workflow_config/run
        never catches a run whose *content* changed in place with the
        catalog's own expected_history_sha256 updated to match -- since
        resolve_entry's own currency check (manifest.history_sha256 ==
        catalog.expected_history_sha256) then has nothing to object to,
        and workflow_config/run's own text is unchanged throughout.
        Reproduced by rewriting history.csv + manifest.json with new,
        mutually-consistent content on resolve_entry's second call, and
        updating the catalog's expected_history_sha256 to match -- a
        fully 'legitimate-looking' re-registration, done between submit
        and execute."""
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            run_dir = _minimal_run(temp_path / 'run')
            catalog = _catalog_with_minimal_run(temp_path / 'catalog.json', run_dir)
            jobs = Jobs(temp_path / 'jobs', catalog=catalog)
            real_resolve = archived_catalog.resolve_entry
            calls = []

            def rewrite_history_and_manifest_in_place():
                new_rows = [row(0, 'pore_pressure', 'P4', 'observations', 1.0),
                            row(1, 'pore_pressure', 'P4', 'observations', 2.0),
                            row(2, 'pore_pressure', 'P4', 'observations', 3.0)]
                write_history(run_dir / 'history.csv', new_rows)
                new_hash = sha256(run_dir / 'history.csv')
                manifest = json.loads((run_dir / 'manifest.json').read_text())
                manifest['history_sha256'] = new_hash
                write_json(run_dir / 'manifest.json', manifest)
                # The catalog's own expected hash is updated to match, exactly as an
                # operator legitimately re-registering a changed run would -- so
                # resolve_entry's own currency check has nothing to object to.
                catalog['entries'][('case_a', 'run_a')]['expected_history_sha256'] = new_hash

            def spy_resolve(cat, case_id, run_id):
                calls.append(1)
                if len(calls) == 2:
                    rewrite_history_and_manifest_in_place()
                return real_resolve(cat, case_id, run_id)
            try:
                with mock.patch.object(archived_catalog, 'resolve_entry', side_effect=spy_resolve):
                    job = jobs.submit(dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a'))
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                        time.sleep(.01)
                item = jobs.get(job['id'])
                self.assertEqual(len(calls), 2)
                self.assertEqual(item['state'], 'failed', item.get('message'))
                self.assertIn('changed between submit and execute', item['message'])
            finally:
                jobs.close()

    @unittest.skipUnless(_real_archive_available, 'Real registered archive not present on this host.')
    def test_real_archived_job_completes_with_expected_summary_and_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            catalog = archived_catalog.load_catalog(REAL_CATALOG)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            try:
                job = jobs.submit(dict(analysis='archived_a1_audit', case_id='a1_reference', run_id='seed7'))
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                    time.sleep(.01)
                item = jobs.get(job['id'])
                self.assertEqual(item['state'], 'completed', item.get('message'))
                result = json.loads((jobs.folder / job['id'] / 'result.json').read_text())
                self.assertEqual(result['scientific_summary']['criteria_evaluated_count'], 12)
                self.assertEqual(result['scientific_summary']['coverage_gaps'], [])
                self.assertFalse(result['scientific_summary']['all_known_source_criteria_pass'])
                provenance = json.loads((jobs.folder / job['id'] / 'provenance.json').read_text())
                self.assertEqual(provenance['calculation'], 'archived_a1_audit_v1')
                self.assertEqual(provenance['archive_selector'], dict(case_id='a1_reference', run_id='seed7'))
                self.assertEqual(provenance['archive_manifest_case_id'], A1_CASE)
                self.assertFalse(provenance['ohq_hydrology_requested'])
                # Codex 328's richer-provenance ask: the actual normalized config used,
                # which exact catalog file/version, and this workflow's own source identity.
                self.assertEqual(provenance['archive_resolved_config']['case_id'], A1_CASE)
                self.assertEqual(provenance['archive_resolved_config']['run'], str(REAL_RUN.resolve()))
                self.assertEqual(provenance['archive_catalog_source']['path'], str(REAL_CATALOG.resolve()))
                self.assertEqual(provenance['archive_catalog_source']['sha256'], catalog['source']['sha256'])
                self.assertIn('validation/a1_archived_workflow.py', provenance['source_sha256'])
                self.assertIn('backend/archived_catalog.py', provenance['source_sha256'])
                # Codex 372: a1_fs_protocol.py parses and hash-verifies curves through
                # validation/analytical_reference.py's load_reference, so that module's
                # own identity belongs in the declared code-source hashes too.
                self.assertIn('validation/analytical_reference.py', provenance['source_sha256'])
                # Codex's 390 review, item 1: the workbook writer's own source identity
                # is now part of the declared code-source hashes too, now that it can
                # actually participate in a (per-entry opt-in) archived job's export.
                self.assertIn('validation/a1_workbook.py', provenance['source_sha256'])
                # Same treatment for the narrative-report writer's own module chain, now
                # that it too can participate in a (per-entry opt-in) archived job's export.
                for name in ('validation/a1_report_writer.py', 'validation/a1_report_context.py',
                             'validation/a1_narrative_report.py', 'validation/a1_report_lib.py',
                             'validation/a1_pressure_report_figure.py'):
                    self.assertIn(name, provenance['source_sha256'])
                # Codex 328 item 2: the accepted export writers actually ran, into this
                # job's own contained archive/ subfolder -- every fixed artifact ID maps
                # to a real file, not merely a key build_and_save_report happened to name.
                # 'workbook'/'docx_report' are excluded: per Codex's 390 review (and the
                # same opt-in discipline for docx), REAL_CATALOG's own entry registers
                # neither workflow_config.xlsx nor workflow_config.docx, so this job never
                # builds either -- see test_post_archived_job_with_xlsx_true_opt_in_
                # includes_workbook/test_post_archived_job_with_docx_true_opt_in_includes_
                # docx_report in tests/test_server_archived_jobs.py for the explicit
                # opt-in, positive cases.
                archive_dir = jobs.folder / job['id'] / 'archive'
                for artifact_id, (relative, _mime) in ARCHIVE_ARTIFACTS.items():
                    if artifact_id in ('workbook', 'docx_report'):
                        self.assertFalse((archive_dir / relative).is_file(), f'{artifact_id} ({relative})')
                        continue
                    self.assertTrue((archive_dir / relative).is_file(), f'{artifact_id} ({relative}) missing')
                self.assertEqual(result['artifact_locations']['hydrology_protocol'], 'hydrology_protocol/')
                self.assertEqual(result['export_status']['fs_protocol'], 'exported')
                # Codex 372 item 2: every artifact is genuinely present for a real,
                # fully-completed job on a host where scipy is installed -- no
                # entry reports available=False with no file missing. 'workbook'/
                # 'docx_report' are again excluded for the same not-requested-by-this-
                # entry reason above.
                for artifact_id, entry in result['archive_artifact_availability'].items():
                    if artifact_id in ('workbook', 'docx_report'):
                        self.assertFalse(entry['available'], artifact_id)
                        continue
                    self.assertTrue(entry['available'], artifact_id)
                    self.assertIsNone(entry['reason'], artifact_id)
            finally:
                jobs.close()


class ArchiveArtifactAvailabilityTests(unittest.TestCase):
    """archive_artifact_availability (Codex 372 item 2): unit-level cases the
    full real-job test above cannot cheaply exercise (a missing file, and the
    specific scipy-unavailable reason)."""

    def test_a_present_file_is_available_with_no_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive_dir = Path(tmp)
            (archive_dir / 'workflow_summary.md').write_text('x')
            availability = archive_artifact_availability(archive_dir, {})
            self.assertEqual(availability['summary'], dict(available=True, reason=None))

    def test_a_missing_file_is_unavailable_with_a_generic_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            availability = archive_artifact_availability(Path(tmp), {})
            self.assertFalse(availability['summary']['available'])
            self.assertEqual(availability['summary']['reason'], "Not present in this job's export.")

    def test_a_symlinked_artifact_is_unavailable_not_falsely_available(self):
        # Codex 376: must derive presence using the SAME no_symlink_path +
        # is_file() pair do_GET's own serving route checks, never a looser
        # bare is_file() that could claim available for an entry the
        # serving route would itself still refuse (a real file existing at
        # the final path is not enough if a symlink sits earlier in the
        # chain, e.g. the stage subfolder itself).
        with tempfile.TemporaryDirectory() as tmp:
            real_target = Path(tmp) / 'elsewhere'
            real_target.mkdir()
            (real_target / 'pressure_period_view.png').write_bytes(b'\x89PNG\r\n\x1a\n')
            archive_dir = Path(tmp) / 'archive'
            archive_dir.mkdir()
            (archive_dir / 'hydrology_protocol').symlink_to(real_target)
            availability = archive_artifact_availability(archive_dir, {})
            self.assertFalse(availability['pressure_plot']['available'])
            self.assertEqual(availability['pressure_plot']['reason'], "Not present in this job's export.")

    def test_missing_residual_normality_plot_reports_the_specific_scipy_reason_when_known(self):
        report = dict(stage_reports=dict(hydrology_protocol=dict(
            protocol=dict(pooled_fit_residual_normality=dict(available=False, reason='scipy is not installed')))))
        with tempfile.TemporaryDirectory() as tmp:
            availability = archive_artifact_availability(Path(tmp), report)
            self.assertEqual(availability['residual_normality_plot'],
                              dict(available=False, reason='scipy is not installed'))
            # Every other missing entry still gets the generic reason -- the
            # specific one is never applied beyond the one field it came from.
            self.assertEqual(availability['metrics_plot']['reason'], "Not present in this job's export.")

    def test_missing_residual_normality_plot_falls_back_to_the_generic_reason_when_no_stage_report(self):
        # A hydrology_protocol stage_reports entry that is None (the stage
        # itself failed) or simply absent must not crash this function --
        # though per _execute_archived, a job in that state is never actually
        # 'completed', so this specific combination is not reachable over
        # HTTP; still guarded here since this function takes `report` as
        # plain data, not a value whose shape it may assume.
        for report in ({}, dict(stage_reports={}), dict(stage_reports=dict(hydrology_protocol=None))):
            with tempfile.TemporaryDirectory() as tmp:
                availability = archive_artifact_availability(Path(tmp), report)
                self.assertEqual(availability['residual_normality_plot']['reason'], "Not present in this job's export.")

    def test_real_job_with_scipy_blocked_reports_the_specific_reason_over_http(self):
        # Rather than only unit-testing the helper, confirms the specific
        # reason actually reaches a real completed job's own result.json --
        # scipy blocked for this one submit+execute, using last tick's own
        # verified sys.modules-based blocking technique (robust even with
        # scipy already cached from an earlier test in this same process).
        with tempfile.TemporaryDirectory() as temp:
            catalog = archived_catalog.load_catalog(REAL_CATALOG)
            jobs = Jobs(Path(temp) / 'jobs', catalog=catalog)
            try:
                with mock.patch.dict('sys.modules', {'scipy': None, 'scipy.stats': None}):
                    job = jobs.submit(dict(analysis='archived_a1_audit', case_id='a1_reference', run_id='seed7'))
                    deadline = time.monotonic() + 60
                    while time.monotonic() < deadline and jobs.get(job['id'])['state'] in ('queued', 'running'):
                        time.sleep(.01)
                item = jobs.get(job['id'])
                self.assertEqual(item['state'], 'completed', item.get('message'))
                result = json.loads((jobs.folder / job['id'] / 'result.json').read_text())
                availability = result['archive_artifact_availability']
                self.assertFalse(availability['residual_normality_plot']['available'])
                self.assertIn('scipy', availability['residual_normality_plot']['reason'])
                # Every other figure (no scipy dependency) is unaffected.
                for artifact_id in ('sensor_residuals_plot', 'metrics_plot', 'parity_plot', 'pressure_plot'):
                    self.assertTrue(availability[artifact_id]['available'], artifact_id)
            finally:
                jobs.close()


class ArchivedCasesHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.catalog = None

    def tearDown(self):
        self.temp.cleanup()

    def _start(self, catalog=None, folder=None):
        self.jobs = Jobs(folder or Path(self.temp.name) / 'jobs', catalog=catalog)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(self.jobs))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.jobs.close()

    def request(self, method, path, data=None):
        client = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        body = json.dumps(data) if data is not None else None
        client.request(method, path, body, {'Content-Type': 'application/json'})
        response = client.getresponse()
        raw = response.read()
        status = response.status
        mime = response.getheader('Content-Type')
        client.close()
        return status, json.loads(raw) if mime == 'application/json' else raw

    def test_archived_cases_route_without_catalog_configured(self):
        self._start(catalog=None)
        code, health = self.request('GET', '/api/health')
        self.assertEqual(code, 200)
        self.assertFalse(health['archive_catalog_configured'])
        code, body = self.request('GET', '/api/archived-cases')
        self.assertEqual(code, 200)
        self.assertEqual(body, {'configured': False, 'cases': []})

    def test_archived_cases_route_lists_fixture_entry(self):
        run_dir = _minimal_run(Path(self.temp.name) / 'run')
        catalog = _catalog_with_minimal_run(Path(self.temp.name) / 'catalog.json', run_dir)
        self._start(catalog=catalog)
        code, health = self.request('GET', '/api/health')
        self.assertTrue(health['archive_catalog_configured'])
        code, body = self.request('GET', '/api/archived-cases')
        self.assertEqual(code, 200)
        self.assertTrue(body['configured'])
        self.assertEqual(len(body['cases']), 1)
        case = body['cases'][0]
        self.assertEqual((case['case_id'], case['run_id']), ('case_a', 'run_a'))
        self.assertTrue(case['available'])
        self.assertNotIn('run', case)
        self.assertNotIn('workflow_config', case)

    @unittest.skipUnless(_real_archive_available, 'Real registered archive not present on this host.')
    def test_post_archived_job_end_to_end_over_http(self):
        self._start(catalog=archived_catalog.load_catalog(REAL_CATALOG))
        code, job = self.request('POST', '/api/jobs',
                                  dict(analysis='archived_a1_audit', case_id='a1_reference', run_id='seed7'))
        self.assertEqual(code, 202)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            item = self.jobs.get(job['id'])
            if item['state'] not in ('queued', 'running'):
                break
            time.sleep(.01)
        else:
            self.fail('Job did not terminate')
        self.assertEqual(item['state'], 'completed', item.get('message'))
        code, result = self.request('GET', f"/api/jobs/{job['id']}/result")
        self.assertEqual(code, 200)
        self.assertEqual(result['scientific_summary']['criteria_evaluated_count'], 12)
        code, provenance = self.request('GET', f"/api/jobs/{job['id']}/provenance")
        self.assertEqual(provenance['calculation'], 'archived_a1_audit_v1')
        # Codex 328 item 2: fixed-ID artifact routes, now that the job has completed.
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/fs_plot")
        self.assertEqual(code, 200)
        self.assertEqual(body[:8], b'\x89PNG\r\n\x1a\n')  # PNG magic bytes -- a real image, not a stub.
        # Codex 372: the four hydrology-protocol figures newly added to
        # ARCHIVE_ARTIFACTS are served over HTTP exactly like the original two.
        for artifact_id in ('residual_normality_plot', 'sensor_residuals_plot', 'metrics_plot', 'parity_plot'):
            code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/{artifact_id}")
            self.assertEqual(code, 200, artifact_id)
            self.assertEqual(body[:8], b'\x89PNG\r\n\x1a\n', artifact_id)
        # The one nine-sheet source-comparison workbook (validation/a1_workbook.py,
        # Codex's 382 task, correction per Codex's 390 review): REAL_CATALOG's
        # own entry does not register workflow_config.xlsx, so this completed
        # job has no workbook -- the strict per-entry opt-in default, not the
        # unconditional treatment this test originally assumed. See
        # test_post_archived_job_with_xlsx_true_opt_in_includes_workbook below
        # for the explicit opt-in case.
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/workbook")
        self.assertEqual(code, 404)
        # Same strict per-entry opt-in default for the narrative Word report
        # (docx_report): REAL_CATALOG's entry does not register workflow_
        # config.docx either, so this completed job has no docx_report. See
        # test_post_archived_job_with_docx_true_opt_in_includes_docx_report below.
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/docx_report")
        self.assertEqual(code, 404)
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/pressure_csv")
        self.assertEqual(code, 200)
        self.assertIn(b',', body)
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/report")
        self.assertEqual(code, 200)
        self.assertEqual(body['case_id'], A1_CASE)
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/no_such_artifact")
        self.assertEqual(code, 404)
        # Containment: a path-shaped artifact id must never escape archive/, and must
        # never be interpreted as a real filesystem path even if it happened to exist.
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/../../../etc/passwd")
        self.assertEqual(code, 404)

        # Codex 372 item 4: simulate a "legacy" job that completed before this
        # tick's four new figures existed, by removing them from this already-
        # completed job's own archive/ folder after the fact. The new artifact
        # IDs must 404 cleanly (never a crash, never stale/wrong content), and
        # an untouched existing artifact from the SAME job must still serve
        # fine -- confirming do_GET's own is_file() gate (never a client-
        # supplied availability flag) is what actually protects a real legacy
        # job, not merely something this test fabricates in isolation.
        # 'workbook'/'docx_report' are deliberately not unlinked here -- this job's
        # entry never requested xlsx or docx (see the 404 assertions above), so
        # neither was ever written in the first place; both are still exercised
        # below as a "not present" case, just never-built rather than
        # removed-after-the-fact.
        new_artifact_ids = ('residual_normality_plot', 'sensor_residuals_plot', 'metrics_plot', 'parity_plot',
                            'workbook', 'docx_report')
        for artifact_id in new_artifact_ids:
            if artifact_id in ('workbook', 'docx_report'):
                continue
            relative, _mime = ARCHIVE_ARTIFACTS[artifact_id]
            (self.jobs.folder / job['id'] / 'archive' / relative).unlink()
        for artifact_id in new_artifact_ids:
            code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/{artifact_id}")
            self.assertEqual(code, 404, artifact_id)
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/pressure_plot")
        self.assertEqual(code, 200)
        self.assertEqual(body[:8], b'\x89PNG\r\n\x1a\n')

        # Codex's 378 review: a job whose saved result.json predates
        # archive_artifact_availability entirely (not just missing the four
        # new files, but never having computed the field at all -- the
        # genuine shape of a job that ran before this tick's code existed)
        # must still get an accurate, hydrated manifest when /result is
        # served, so the frontend never assumes a file this job's export
        # never wrote is available. Simulate that exact shape by stripping
        # the field from the already-written result.json on disk (the four
        # files themselves are already gone, from the simulation above).
        result_path = self.jobs.folder / job['id'] / 'result.json'
        stored = json.loads(result_path.read_text())
        self.assertIn('archive_artifact_availability', stored)
        del stored['archive_artifact_availability']
        result_path.write_text(json.dumps(stored))
        code, hydrated = self.request('GET', f"/api/jobs/{job['id']}/result")
        self.assertEqual(code, 200)
        availability = hydrated['archive_artifact_availability']
        for artifact_id in new_artifact_ids:
            self.assertFalse(availability[artifact_id]['available'], artifact_id)
            self.assertEqual(availability[artifact_id]['reason'], "Not present in this job's export.")
        for artifact_id in ('summary', 'report', 'pressure_plot', 'fs_plot', 'pressure_csv', 'fs_csv'):
            self.assertTrue(availability[artifact_id]['available'], artifact_id)
        # The hydration must never rewrite the job's own stored result.json --
        # only what is SERVED is backfilled, the file on disk stays exactly
        # what that job actually produced (still missing the field).
        self.assertNotIn('archive_artifact_availability', json.loads(result_path.read_text()))

    @unittest.skipUnless(_real_archive_available, 'Real registered archive not present on this host.')
    def test_default_archived_job_completes_without_openpyxl(self):
        """Codex's 390 review, item 1's "false/default with openpyxl
        unavailable" regression category, and item 3's "core imports/default
        archive runs must work when [python-docx/openpyxl] is unavailable":
        REAL_CATALOG's entry does not request xlsx, so _load_openpyxl must
        never even be called for this job -- made unavailable here to prove
        that, not merely to assume it from the absent-workbook assertion in
        test_post_archived_job_end_to_end_over_http above. Per Codex's own
        test-quality correction (supervisor log, 30 December): the actual
        readiness-probe call site inside a1_archived_workflow.build_and_
        save_report resolves `_load_openpyxl` from THAT module's own
        namespace (`from validation.case_report import _load_openpyxl`,
        a separate name binding -- patching validation.a1_workbook's own
        same-named import, a different call site used only by
        write_validation_workbook, would not have intercepted it)."""
        self._start(catalog=archived_catalog.load_catalog(REAL_CATALOG))
        with mock.patch('validation.a1_archived_workflow._load_openpyxl',
                         side_effect=ValueError('openpyxl must not be probed for a job that never requested xlsx')):
            code, job = self.request('POST', '/api/jobs',
                                      dict(analysis='archived_a1_audit', case_id='a1_reference', run_id='seed7'))
            self.assertEqual(code, 202)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                item = self.jobs.get(job['id'])
                if item['state'] not in ('queued', 'running'):
                    break
                time.sleep(.01)
            else:
                self.fail('Job did not terminate')
        self.assertEqual(item['state'], 'completed', item.get('message'))
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/workbook")
        self.assertEqual(code, 404)

    @unittest.skipUnless(_real_archive_available, 'Real registered archive not present on this host.')
    def test_post_archived_job_with_xlsx_true_opt_in_includes_workbook(self):
        """Codex's 390 review, item 1's "true requested (workbook present)"
        regression category: a catalog entry that explicitly registers
        workflow_config.xlsx=true (the operator-side opt-in the fix
        description itself names -- "explicitly register workflow_config.
        xlsx=true in that entry") gets the workbook built, over the SAME
        real, read-only reference run REAL_CATALOG itself points at, under a
        new run_id this test registers in its own temp catalog -- the
        production Dropbox catalog file is never written to."""
        real_catalog = archived_catalog.load_catalog(REAL_CATALOG)
        real_entry = real_catalog['entries'][('a1_reference', 'seed7')]
        opt_in_entry = dict(real_entry, run_id='seed7_xlsx_opt_in',
                             workflow_config=dict(real_entry['workflow_config'], xlsx=True))
        catalog_path = Path(self.temp.name) / 'opt_in_catalog.json'
        write_json(catalog_path, dict(schema=archived_catalog.CATALOG_SCHEMA, cases=[opt_in_entry]))
        self._start(catalog=archived_catalog.load_catalog(catalog_path))
        code, job = self.request('POST', '/api/jobs',
                                  dict(analysis='archived_a1_audit', case_id='a1_reference',
                                       run_id='seed7_xlsx_opt_in'))
        self.assertEqual(code, 202)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            item = self.jobs.get(job['id'])
            if item['state'] not in ('queued', 'running'):
                break
            time.sleep(.01)
        else:
            self.fail('Job did not terminate')
        self.assertEqual(item['state'], 'completed', item.get('message'))
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/workbook")
        self.assertEqual(code, 200)
        self.assertEqual(body[:4], b'PK\x03\x04')  # zip/xlsx magic, not a stub.
        code, result = self.request('GET', f"/api/jobs/{job['id']}/result")
        self.assertTrue(result['archive_artifact_availability']['workbook']['available'])

    def test_post_archived_job_with_docx_true_opt_in_includes_docx_report(self):
        """Same opt-in regression category as the xlsx test above, for the
        narrative Word report: a catalog entry that explicitly registers
        workflow_config.docx=true gets the docx_report artifact built, over
        the same real, read-only reference run REAL_CATALOG itself points
        at, under a new run_id this test registers in its own temp catalog
        -- the production Dropbox catalog file is never written to."""
        real_catalog = archived_catalog.load_catalog(REAL_CATALOG)
        real_entry = real_catalog['entries'][('a1_reference', 'seed7')]
        opt_in_entry = dict(real_entry, run_id='seed7_docx_opt_in',
                             workflow_config=dict(real_entry['workflow_config'], docx=True))
        catalog_path = Path(self.temp.name) / 'docx_opt_in_catalog.json'
        write_json(catalog_path, dict(schema=archived_catalog.CATALOG_SCHEMA, cases=[opt_in_entry]))
        self._start(catalog=archived_catalog.load_catalog(catalog_path))
        code, job = self.request('POST', '/api/jobs',
                                  dict(analysis='archived_a1_audit', case_id='a1_reference',
                                       run_id='seed7_docx_opt_in'))
        self.assertEqual(code, 202)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            item = self.jobs.get(job['id'])
            if item['state'] not in ('queued', 'running'):
                break
            time.sleep(.01)
        else:
            self.fail('Job did not terminate')
        self.assertEqual(item['state'], 'completed', item.get('message'))
        code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/docx_report")
        self.assertEqual(code, 200)
        self.assertEqual(body[:4], b'PK\x03\x04')  # zip/docx magic (docx is a zip container too), not a stub.
        code, result = self.request('GET', f"/api/jobs/{job['id']}/result")
        self.assertTrue(result['archive_artifact_availability']['docx_report']['available'])
        provenance_code, provenance = self.request('GET', f"/api/jobs/{job['id']}/provenance")
        for name in ('validation/a1_report_writer.py', 'validation/a1_report_context.py',
                     'validation/a1_narrative_report.py', 'validation/a1_report_lib.py',
                     'validation/a1_pressure_report_figure.py'):
            self.assertIn(name, provenance['source_sha256'])

    def test_stale_archive_artifact_availability_missing_a_newer_key_is_refreshed(self):
        """A job executed after the 378 hydration fix existed, but before
        docx_report was added to ARCHIVE_ARTIFACTS, has a result.json whose
        archive_artifact_availability field is fully PRESENT -- just missing
        the docx_report key specifically, never having computed it. The
        narrower 'field not in data' hydration check this guards against
        would treat that as already up to date and never refresh it, so the
        frontend would see no entry for docx_report at all (not even an
        explicit unavailable) rather than the dead-link/default-unavailable
        case ARCHIVE_ARTIFACTS_NEEDING_AVAILABILITY_DATA exists to prevent."""
        self._start(catalog=archived_catalog.load_catalog(REAL_CATALOG))
        code, job = self.request('POST', '/api/jobs',
                                  dict(analysis='archived_a1_audit', case_id='a1_reference', run_id='seed7'))
        self.assertEqual(code, 202)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            item = self.jobs.get(job['id'])
            if item['state'] not in ('queued', 'running'):
                break
            time.sleep(.01)
        else:
            self.fail('Job did not terminate')
        self.assertEqual(item['state'], 'completed', item.get('message'))
        result_path = self.jobs.folder / job['id'] / 'result.json'
        stored = json.loads(result_path.read_text())
        self.assertIn('docx_report', stored['archive_artifact_availability'])  # genuinely present before the edit
        del stored['archive_artifact_availability']['docx_report']
        self.assertNotIn('docx_report', stored['archive_artifact_availability'])
        result_path.write_text(json.dumps(stored))
        code, hydrated = self.request('GET', f"/api/jobs/{job['id']}/result")
        self.assertEqual(code, 200)
        self.assertIn('docx_report', hydrated['archive_artifact_availability'])
        self.assertFalse(hydrated['archive_artifact_availability']['docx_report']['available'])
        # Every already-present key must still read exactly as it did before the refresh.
        for artifact_id, info in stored['archive_artifact_availability'].items():
            self.assertEqual(hydrated['archive_artifact_availability'][artifact_id], info, artifact_id)
        # The hydration must never rewrite the job's own stored result.json.
        self.assertNotIn('docx_report', json.loads(result_path.read_text())['archive_artifact_availability'])

    def test_archive_artifact_unavailable_before_completion_and_after_cancel(self):
        """Required test category from A21/328 item 2: cancel/not-completed
        artifact behavior. Uses test_server.py's own established pattern
        (occupy the single worker with a blocking gate) so the submitted
        job provably never starts executing, rather than racing a sleep
        against the real worker thread."""
        run_dir = _minimal_run(Path(self.temp.name) / 'run')
        catalog = _catalog_with_minimal_run(Path(self.temp.name) / 'catalog.json', run_dir)
        self._start(catalog=catalog)
        gate = threading.Event()
        self.jobs.pool.submit(gate.wait)
        try:
            code, job = self.request('POST', '/api/jobs',
                                      dict(analysis='archived_a1_audit', case_id='case_a', run_id='run_a'))
            self.assertEqual(code, 202)
            self.assertEqual(self.jobs.get(job['id'])['state'], 'queued')
            code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/summary")
            self.assertEqual(code, 409)
            code, cancelled = self.request('DELETE', f"/api/jobs/{job['id']}")
            self.assertEqual(code, 200)
            self.assertEqual(cancelled['state'], 'cancelled')
            code, body = self.request('GET', f"/api/jobs/{job['id']}/archive/summary")
            self.assertEqual(code, 409)
            self.assertFalse((self.jobs.folder / job['id'] / 'archive').exists())
        finally:
            gate.set()

    def test_archive_route_rejects_a_symlink_at_any_level_of_the_chain(self):
        """Codex's 336 review, then A25's fuller guidance: a synthetic
        completed-job folder with its `archive` entry a symlink pointing
        outside the jobs folder (its own marker file at the target) was
        served 200 with the marker's content -- resolving archive_dir
        before comparing it to the resolved artifact_path follows the
        symlink AT THAT COMPONENT, silently moving the containment
        baseline to wherever it points. A25 pointed out the first fix
        (checking only archive_dir.is_symlink()) still missed the SAME
        flaw one level up: the JOB directory itself being a symlink
        ("guard jobs root -> job root -> archive -> artifact... test
        root/stage/leaf escapes"). Each of the three positions below is
        reproduced and confirmed independently: before the walking fix,
        the job-dir and stage-dir cases also returned 200 with their own
        marker (archive-dir alone had already been fixed); a genuine,
        no-symlink job is confirmed unaffected by a separate existing
        test (test_post_archived_job_end_to_end_over_http). Not reachable
        by a normal client at any of these three levels (job directories
        are created once by a plain folder.mkdir() in submit(), and
        build_and_save_report's own new_output always does
        mkdir(parents=True, exist_ok=False), which can never produce nor
        tolerate a pre-existing symlink) -- this is a defense-in-depth
        regression test against the serving code trusting either
        invariant, built the same way Codex's probe did: a synthetic job
        entry, entirely outside the real submit/execute pipeline."""
        def build_job_level_symlink(jobs_folder, job_id, outside):
            (outside / 'archive' / 'fs_protocol').mkdir(parents=True)
            (outside / 'archive' / 'fs_protocol' / 'fs_period_view.png').write_bytes(b'JOB-LEVEL-ESCAPE')
            (jobs_folder / job_id).symlink_to(outside, target_is_directory=True)

        def build_archive_level_symlink(jobs_folder, job_id, outside):
            (jobs_folder / job_id).mkdir(parents=True)
            (outside / 'fs_protocol').mkdir(parents=True)
            (outside / 'fs_protocol' / 'fs_period_view.png').write_bytes(b'ARCHIVE-LEVEL-ESCAPE')
            (jobs_folder / job_id / 'archive').symlink_to(outside, target_is_directory=True)

        def build_stage_level_symlink(jobs_folder, job_id, outside):
            (jobs_folder / job_id / 'archive').mkdir(parents=True)
            outside.mkdir(parents=True, exist_ok=True)
            (outside / 'fs_period_view.png').write_bytes(b'STAGE-LEVEL-ESCAPE')
            (jobs_folder / job_id / 'archive' / 'fs_protocol').symlink_to(outside, target_is_directory=True)

        for label, build in [('job', build_job_level_symlink), ('archive', build_archive_level_symlink),
                              ('stage', build_stage_level_symlink)]:
            with self.subTest(level=label):
                # A fresh jobs folder per level, so one level's leftover directories
                # never confuse the next; each server is independent and addCleanup
                # stops all of them (one per _start() call) at teardown.
                self._start(catalog=None, folder=Path(self.temp.name) / f'jobs_{label}')
                # Must be valid hex (ID = r'^[0-9a-f]{32}$') or the route never matches
                # at all and any 404 would be vacuous -- not a label-derived letter.
                job_id = {'job': 'a', 'archive': 'b', 'stage': 'c'}[label] * 32
                outside = Path(self.temp.name) / f'outside_{label}'
                build(self.jobs.folder, job_id, outside)
                with self.jobs.lock:
                    self.jobs.items[job_id] = {'id': job_id, 'state': 'completed', 'progress': 1,
                        'mode': 'archived_a1_audit', 'samples': 1,
                        'created_utc': datetime.now(timezone.utc).isoformat(), 'message': 'Results ready.'}
                code, body = self.request('GET', f'/api/jobs/{job_id}/archive/fs_plot')
                self.assertEqual(code, 404, f'{label}-level symlink escape was not rejected: {body}')
                self.assertEqual(body, {'error': 'Not found.'})

    def test_post_unknown_selector_returns_400(self):
        run_dir = _minimal_run(Path(self.temp.name) / 'run')
        catalog = _catalog_with_minimal_run(Path(self.temp.name) / 'catalog.json', run_dir)
        self._start(catalog=catalog)
        code, body = self.request('POST', '/api/jobs',
                                   dict(analysis='archived_a1_audit', case_id='nope', run_id='nope'))
        self.assertEqual(code, 400)


if __name__ == '__main__':
    unittest.main()
