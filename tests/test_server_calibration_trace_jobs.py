"""Wiring the operator calibration-trace catalog into the existing job
queue/HTTP API, as a new analysis='archived_calibration_trace' type --
dispatched directly to `validation.calibration_trace.build_and_save_trace_
report`, never through backend.workflow's own live/native execute(). Mirrors
tests/test_server_archived_jobs.py's own structure and the same class of
regression it guards against (provenance-integrity drift between submit and
execute, symlink-escape at any level of the artifact path), scoped down to
this capability's simpler shape (no calibration stages, no candidate
vectors, no manifest/backend/history identity -- a resolved config IS its
complete identity here).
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

from backend import calibration_trace_catalog
from backend.calibration_trace_catalog import (REPORT_REFERENCE_DOCX_FILES, REPORT_SCRIPT_FILES,
    SOURCE_SCRIPT_FILES)
from backend.server import Jobs, TRACE_ARTIFACTS, TRACE_DOCX_ARTIFACTS, handler_for, trace_artifact_availability
from validation.calibration_trace import REQUIRED_FILES
from validation.reference_history import sha256, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
PACKAGE_DIR = DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/Calibration_package_final'
REAL_CATALOG = DROPBOX_ROOT / 'Progress/430_Worker_Calibration_Trace_CLI_2026-12-30/calibration_trace_catalog.json'
_real_available = REAL_CATALOG.is_file() and PACKAGE_DIR.is_dir()

# Codex's 454 review: an independent, hand-written expected set, never derived
# from TRACE_ARTIFACTS itself -- a test that only loops over that same dict
# cannot catch one of its own legacy entries being accidentally deleted (it
# silently "blessed" exactly that regression once, in commit c79ca31: the
# dict-driven loop below used to read `TRACE_ARTIFACTS.items()` and never
# noticed overview_plot was missing, because the loop's own expected set WAS
# the already-broken dict).
LEGACY_TRACE_ARTIFACT_IDS = frozenset({
    'report', 'cal12_log', 'calfs_log', 'calfs2_log', 'calfs3_log', 'calfs4_log', 'overview_plot',
})


def _write_fixture_package(directory, marker=1.0):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    base = dict(THS=.5, MW=1e-3, KS=1., cpu=1., steps=10,
                **{'rmse_0-48': marker, 'rmse_48-216': marker, 'J': marker})
    for name in REQUIRED_FILES:
        from validation.calibration_trace import REQUIRED_METRICS_BY_FILE
        row = dict(base)
        for field in REQUIRED_METRICS_BY_FILE[name]:
            # marker, not 0.0: a single-row package makes min() over any
            # required-but-otherwise-unused field (e.g. calfs2's own
            # fs_rmse_0-216) that row's own value, and reportfs2.py's score
            # formula uses several such fields as normalization denominators
            # -- an exact 0.0 default would make this fixture spuriously
            # hit _check_denominators' zero-denominator refusal once a
            # caller requests docx (Codex's 448 review; see score_fn in
            # validation/calibration_trace_report.py), for a reason that
            # has nothing to do with whatever that test itself is checking.
            row.setdefault(field, marker)
        row['rmse_pt'] = [marker] * 12
        if name in ('calfs_log.json', 'calfs2_log.json'):
            row['Jfs'] = .5
        (directory / name).write_text(json.dumps([row]))
    return {name: sha256(directory / name) for name in REQUIRED_FILES}


def _write_fixture_scripts(directory, marker='fixture'):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name in SOURCE_SCRIPT_FILES:
        (directory / name).write_text(f'# {marker} stand-in for {name}, never imported.\n')
    return {name: sha256(directory / name) for name in SOURCE_SCRIPT_FILES}


def _write_fixture_report_files(directory, marker='fixture'):
    """Synthetic stand-ins for the report scripts/reference reports a
    docx-requesting entry pins (mirrors tests/test_calibration_trace_
    catalog.py's own helper of the same name) -- never parsed/imported/
    opened, only hashed as bytes. include_reportfinal is never requested by
    this file's own docx fixtures (see _catalog_with_fixture below), so this
    helper is scoped to the non-reportfinal pin set only."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name in REPORT_SCRIPT_FILES:
        (directory / name).write_text(f'# {marker} stand-in for {name}, never imported.\n')
    for name in REPORT_REFERENCE_DOCX_FILES:
        (directory / name).write_bytes(f'{marker} stand-in bytes for {name}, never opened.'.encode())
    return ({name: sha256(directory / name) for name in REPORT_SCRIPT_FILES},
            {name: sha256(directory / name) for name in REPORT_REFERENCE_DOCX_FILES})


def _catalog_with_fixture(path, directory, trace_id='fixture', label='Fixture package', docx=False):
    hashes = _write_fixture_package(directory)
    scripts = _write_fixture_scripts(directory)
    entry = dict(trace_id=trace_id, label=label, directory=str(directory),
                 expected_sha256=hashes, source_script_sha256=scripts)
    if docx:
        report_scripts, report_docx_refs = _write_fixture_report_files(directory)
        entry.update(docx=True, report_script_sha256=report_scripts,
                     report_reference_docx_sha256=report_docx_refs)
    write_json(path, dict(schema=calibration_trace_catalog.CATALOG_SCHEMA, traces=[entry]))
    return calibration_trace_catalog.load_catalog(path)


def _wait(jobs, job_id, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and jobs.get(job_id)['state'] in ('queued', 'running'):
        time.sleep(.01)
    return jobs.get(job_id)


class TraceArtifactAvailabilityTests(unittest.TestCase):
    """Direct tests of trace_artifact_availability's own docx_requested-
    aware reason text (Codex's 452 review): the 'requested docx but still
    missing' branch is unreachable through a real build_and_save_trace_
    report call (that function's own all-or-nothing docx block means a job
    either has all three optional artifacts or none), so it is exercised
    here directly, against a synthetic trace_dir, rather than left untested
    because the ordinary end-to-end path can never hit it."""

    def test_never_requested_and_requested_but_missing_report_differently(self):
        with tempfile.TemporaryDirectory() as temp:
            trace_dir = Path(temp)
            for artifact_id, (relative, _mime) in TRACE_ARTIFACTS.items():
                if artifact_id not in TRACE_DOCX_ARTIFACTS:
                    (trace_dir / relative).write_text('x')
            never_requested = trace_artifact_availability(trace_dir, False)
            requested_but_missing = trace_artifact_availability(trace_dir, True)
            for artifact_id in TRACE_DOCX_ARTIFACTS:
                self.assertFalse(never_requested[artifact_id]['available'])
                self.assertFalse(requested_but_missing[artifact_id]['available'])
                self.assertIn('did not request docx', never_requested[artifact_id]['reason'])
                self.assertIn('requested docx', requested_but_missing[artifact_id]['reason'])
                self.assertNotEqual(never_requested[artifact_id]['reason'],
                                     requested_but_missing[artifact_id]['reason'])
            for artifact_id in set(TRACE_ARTIFACTS) - TRACE_DOCX_ARTIFACTS:
                self.assertTrue(never_requested[artifact_id]['available'])
                self.assertTrue(requested_but_missing[artifact_id]['available'])

    def test_available_entries_read_the_same_regardless_of_docx_requested(self):
        with tempfile.TemporaryDirectory() as temp:
            trace_dir = Path(temp)
            for artifact_id, (relative, _mime) in TRACE_ARTIFACTS.items():
                (trace_dir / relative).write_text('x')
            self.assertEqual(trace_artifact_availability(trace_dir, False),
                              trace_artifact_availability(trace_dir, True))


class SubmitDispatchTests(unittest.TestCase):
    """Direct Jobs calls, no HTTP."""

    def test_submit_without_catalog_configured_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            jobs = Jobs(temp)  # trace_catalog=None, exactly as every caller before this tick did
            try:
                with self.assertRaisesRegex(ValueError, 'No calibration-trace catalog'):
                    jobs.submit(dict(analysis='archived_calibration_trace', trace_id='x'))
                self.assertEqual(jobs.list(), [])
            finally:
                jobs.close()

    def test_submit_unknown_trace_id_is_rejected_before_queueing(self):
        with tempfile.TemporaryDirectory() as temp:
            catalog = _catalog_with_fixture(Path(temp) / 'cat.json', Path(temp) / 'pkg')
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                with self.assertRaises(calibration_trace_catalog.CalibrationTraceCatalogError):
                    jobs.submit(dict(analysis='archived_calibration_trace', trace_id='nope'))
                self.assertEqual(jobs.list(), [])
            finally:
                jobs.close()

    def test_submit_rejects_extra_or_missing_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            catalog = _catalog_with_fixture(Path(temp) / 'cat.json', Path(temp) / 'pkg')
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                with self.assertRaises(ValueError):
                    jobs.submit(dict(analysis='archived_calibration_trace', trace_id='fixture', extra=1))
                with self.assertRaises(ValueError):
                    jobs.submit(dict(analysis='archived_calibration_trace'))
            finally:
                jobs.close()

    def test_job_never_falls_through_to_live_execute(self):
        """backend.server.execute (the live/native dispatch function) is
        patched to raise if called at all. A genuine fixture completes
        regardless, proving the trace path never reaches it."""
        with tempfile.TemporaryDirectory() as temp:
            catalog = _catalog_with_fixture(Path(temp) / 'cat.json', Path(temp) / 'pkg')
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                with mock.patch('backend.server.execute',
                                 side_effect=AssertionError('LIVE EXECUTE CALLED for a calibration-trace request')):
                    job = jobs.submit(dict(analysis='archived_calibration_trace', trace_id='fixture'))
                    item = _wait(jobs, job['id'])
                self.assertEqual(item['state'], 'completed', item.get('message'))
            finally:
                jobs.close()

    def test_completed_non_docx_job_writes_the_seven_legacy_artifacts_only(self):
        """A job whose registered entry never requested docx (the default,
        and every job before this tick's item 4) legitimately lacks the
        three TRACE_DOCX_ARTIFACTS entries -- trace_artifact_availability
        must say so truthfully, never claim them available. Checked against
        LEGACY_TRACE_ARTIFACT_IDS, an independent literal set, and also
        cross-checked that it equals exactly TRACE_ARTIFACTS minus
        TRACE_DOCX_ARTIFACTS, so the two can never silently drift apart."""
        self.assertEqual(set(TRACE_ARTIFACTS) - TRACE_DOCX_ARTIFACTS, LEGACY_TRACE_ARTIFACT_IDS)
        with tempfile.TemporaryDirectory() as temp:
            catalog = _catalog_with_fixture(Path(temp) / 'cat.json', Path(temp) / 'pkg')
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                job = jobs.submit(dict(analysis='archived_calibration_trace', trace_id='fixture'))
                item = _wait(jobs, job['id'])
                self.assertEqual(item['state'], 'completed', item.get('message'))
                trace_dir = jobs.folder / job['id'] / 'trace'
                result = json.loads((jobs.folder / job['id'] / 'result.json').read_text())
                self.assertEqual(result['total_trials'], 5)
                availability = result['trace_artifact_availability']
                self.assertEqual(set(availability), LEGACY_TRACE_ARTIFACT_IDS | TRACE_DOCX_ARTIFACTS)
                for artifact_id in LEGACY_TRACE_ARTIFACT_IDS:
                    relative, _mime = TRACE_ARTIFACTS[artifact_id]
                    self.assertTrue((trace_dir / relative).is_file(), f'{artifact_id} -> {relative}')
                    self.assertTrue(availability[artifact_id]['available'], artifact_id)
                for artifact_id in TRACE_DOCX_ARTIFACTS:
                    relative, _mime = TRACE_ARTIFACTS[artifact_id]
                    self.assertFalse((trace_dir / relative).is_file(), f'{artifact_id} -> {relative}')
                    self.assertFalse(availability[artifact_id]['available'], artifact_id)
                    self.assertIsNotNone(availability[artifact_id]['reason'])
            finally:
                jobs.close()

    def test_completed_docx_job_also_writes_the_three_optional_artifacts(self):
        with tempfile.TemporaryDirectory() as temp:
            catalog = _catalog_with_fixture(Path(temp) / 'cat.json', Path(temp) / 'pkg', docx=True)
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                job = jobs.submit(dict(analysis='archived_calibration_trace', trace_id='fixture'))
                item = _wait(jobs, job['id'])
                self.assertEqual(item['state'], 'completed', item.get('message'))
                trace_dir = jobs.folder / job['id'] / 'trace'
                result = json.loads((jobs.folder / job['id'] / 'result.json').read_text())
                availability = result['trace_artifact_availability']
                for artifact_id, (relative, _mime) in TRACE_ARTIFACTS.items():
                    self.assertTrue((trace_dir / relative).is_file(), f'{artifact_id} -> {relative}')
                    self.assertTrue(availability[artifact_id]['available'], artifact_id)
                    self.assertIsNone(availability[artifact_id]['reason'])
                companion = json.loads((trace_dir / 'score_companion.json').read_text())
                self.assertTrue(companion)
                self.assertEqual({row['view'] for row in companion},
                                  {'cal12_log.json', 'calfs_log.json', 'calfs2_log.json'})
            finally:
                jobs.close()

    def test_trace_artifact_availability_is_strictly_additive_metadata(self):
        """Codex's 452 review: trace_artifact_availability must be shown to be
        pure ADDED metadata, not merely asserted so by the shape of
        dict(package, trace_artifact_availability=...) -- every scientific
        key build_and_save_trace_report's own `package` already carried
        (total_trials, max_J_formula_difference, files, lowest_recorded_*,
        etc.) must appear in the job's stored result.json completely
        unchanged, with trace_artifact_availability the only key added."""
        with tempfile.TemporaryDirectory() as temp:
            catalog = _catalog_with_fixture(Path(temp) / 'cat.json', Path(temp) / 'pkg', docx=True)
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                job = jobs.submit(dict(analysis='archived_calibration_trace', trace_id='fixture'))
                item = _wait(jobs, job['id'])
                self.assertEqual(item['state'], 'completed', item.get('message'))
                stored = json.loads((jobs.folder / job['id'] / 'result.json').read_text())
                from backend.calibration_trace_catalog import resolve_entry
                from validation.calibration_trace import build_and_save_trace_report
                trace_config, _label, _pkg, *_ = resolve_entry(catalog, 'fixture')
                independent_package, _output = build_and_save_trace_report(
                    trace_config, Path(temp) / 'independent_trace')
                self.assertEqual(set(stored) - set(independent_package), {'trace_artifact_availability'})
                for key in independent_package:
                    self.assertEqual(stored[key], independent_package[key], key)
            finally:
                jobs.close()

    def test_provenance_records_selector_label_and_source_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            catalog = _catalog_with_fixture(Path(temp) / 'cat.json', Path(temp) / 'pkg', label='My Fixture')
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                job = jobs.submit(dict(analysis='archived_calibration_trace', trace_id='fixture'))
                _wait(jobs, job['id'])
                provenance = json.loads((jobs.folder / job['id'] / 'provenance.json').read_text())
                self.assertEqual(provenance['calculation'], 'archived_calibration_trace_v1')
                self.assertEqual(provenance['trace_selector'], {'trace_id': 'fixture'})
                self.assertEqual(provenance['trace_label'], 'My Fixture')
                self.assertIn('validation/calibration_trace.py', provenance['source_sha256'])
                self.assertEqual(set(provenance['trace_source_script_sha256']), set(SOURCE_SCRIPT_FILES))
                for name, digest in provenance['trace_source_script_sha256'].items():
                    self.assertEqual(digest, sha256(Path(temp) / 'pkg' / name))
                self.assertIn('not independently established', provenance['trace_units'])
            finally:
                jobs.close()

    def test_catalog_mutation_between_submit_and_execute_fails_the_job(self):
        """Mirrors test_server_archived_jobs.py's own Codex-332-derived
        regression test: resolve_entry is spied so that, on its SECOND
        call (execute's own re-resolve), the SAME trace_id is re-registered
        to a different directory before the real resolve runs. Confirms
        this fails the job instead of silently completing with drifted
        provenance."""
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            hashes_a = _write_fixture_package(temp_path / 'pkg_a', marker=1.0)
            scripts_a = _write_fixture_scripts(temp_path / 'pkg_a', marker='a')
            hashes_b = _write_fixture_package(temp_path / 'pkg_b', marker=2.0)
            scripts_b = _write_fixture_scripts(temp_path / 'pkg_b', marker='b')
            catalog_path = temp_path / 'cat.json'
            write_json(catalog_path, dict(schema=calibration_trace_catalog.CATALOG_SCHEMA, traces=[
                dict(trace_id='t', label='v_a', directory=str(temp_path / 'pkg_a'), expected_sha256=hashes_a,
                     source_script_sha256=scripts_a)]))
            catalog = calibration_trace_catalog.load_catalog(catalog_path)
            jobs = Jobs(temp_path / 'jobs', trace_catalog=catalog)
            real_resolve = calibration_trace_catalog.resolve_entry
            calls = []

            def spy_resolve(cat, trace_id):
                calls.append(1)
                if len(calls) == 2:
                    cat['entries'][trace_id] = dict(trace_id=trace_id, label='v_b',
                                                      directory=str(temp_path / 'pkg_b'), expected_sha256=hashes_b,
                                                      source_script_sha256=scripts_b)
                return real_resolve(cat, trace_id)
            try:
                with mock.patch.object(calibration_trace_catalog, 'resolve_entry', side_effect=spy_resolve):
                    job = jobs.submit(dict(analysis='archived_calibration_trace', trace_id='t'))
                    item = _wait(jobs, job['id'])
                self.assertEqual(len(calls), 2)
                self.assertEqual(item['state'], 'failed')
                self.assertIn('changed between submit and execute', item['message'])
                provenance = json.loads((jobs.folder / job['id'] / 'provenance.json').read_text())
                self.assertEqual(provenance['trace_label'], 'v_a')
            finally:
                jobs.close()

    @unittest.skipUnless(_real_available, 'Real registered calibration-trace catalog not present on this host.')
    def test_real_catalog_job_completes_with_43_trials(self):
        catalog = calibration_trace_catalog.load_catalog(REAL_CATALOG)
        with tempfile.TemporaryDirectory() as temp:
            jobs = Jobs(Path(temp) / 'jobs', trace_catalog=catalog)
            try:
                job = jobs.submit(dict(analysis='archived_calibration_trace',
                                        trace_id='geostudio_12pt_calibration_package'))
                item = _wait(jobs, job['id'], timeout=60)
                self.assertEqual(item['state'], 'completed', item.get('message'))
                result = json.loads((jobs.folder / job['id'] / 'result.json').read_text())
                self.assertEqual(result['total_trials'], 43)
                self.assertEqual(result['max_J_formula_difference'], 0.0)
            finally:
                jobs.close()


class CalibrationTraceHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.temp.cleanup()

    def _start(self, trace_catalog=None, folder=None):
        self.jobs = Jobs(folder or Path(self.temp.name) / 'jobs', trace_catalog=trace_catalog)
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
        return status, (json.loads(raw) if mime == 'application/json' else raw)

    def test_calibration_traces_route_without_catalog_configured(self):
        self._start(trace_catalog=None)
        code, health = self.request('GET', '/api/health')
        self.assertEqual(code, 200)
        self.assertFalse(health['calibration_trace_catalog_configured'])
        code, body = self.request('GET', '/api/calibration-traces')
        self.assertEqual(code, 200)
        self.assertEqual(body, {'configured': False, 'traces': []})

    def test_calibration_traces_route_lists_fixture_entry(self):
        catalog = _catalog_with_fixture(Path(self.temp.name) / 'cat.json', Path(self.temp.name) / 'pkg')
        self._start(trace_catalog=catalog)
        code, health = self.request('GET', '/api/health')
        self.assertTrue(health['calibration_trace_catalog_configured'])
        code, body = self.request('GET', '/api/calibration-traces')
        self.assertEqual(code, 200)
        self.assertTrue(body['configured'])
        self.assertEqual(len(body['traces']), 1)
        entry = body['traces'][0]
        self.assertEqual(entry['trace_id'], 'fixture')
        self.assertTrue(entry['available'])
        self.assertNotIn('directory', entry)
        self.assertNotIn('expected_sha256', entry)

    def _run_to_completion(self, trace_id='fixture'):
        code, job = self.request('POST', '/api/jobs',
                                  dict(analysis='archived_calibration_trace', trace_id=trace_id))
        self.assertEqual(code, 202)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            item = self.jobs.get(job['id'])
            if item['state'] not in ('queued', 'running'):
                break
            time.sleep(.01)
        else:
            self.fail('Job did not terminate')
        self.assertEqual(item['state'], 'completed', item.get('message'))
        return job['id']

    def test_post_job_end_to_end_over_http_and_fetch_the_six_always_artifacts(self):
        # Codex's 454 review: check against LEGACY_TRACE_ARTIFACT_IDS, an
        # independent literal set, not merely TRACE_ARTIFACTS.items() -- a
        # dict-driven loop cannot notice one of the dict's own entries
        # (overview_plot) was silently deleted, which is exactly how that
        # regression slipped past this same test once already.
        self.assertEqual(set(TRACE_ARTIFACTS) - TRACE_DOCX_ARTIFACTS, LEGACY_TRACE_ARTIFACT_IDS)
        catalog = _catalog_with_fixture(Path(self.temp.name) / 'cat.json', Path(self.temp.name) / 'pkg')
        self._start(trace_catalog=catalog)
        job_id = self._run_to_completion()
        code, result = self.request('GET', f'/api/jobs/{job_id}/result')
        self.assertEqual(code, 200)
        self.assertEqual(result['total_trials'], 5)
        for artifact_id in LEGACY_TRACE_ARTIFACT_IDS:
            code, body = self.request('GET', f'/api/jobs/{job_id}/trace/{artifact_id}')
            self.assertEqual(code, 200, f'{artifact_id}: {body}')
            self.assertTrue(result['trace_artifact_availability'][artifact_id]['available'])
            if artifact_id == 'report':
                self.assertEqual(body['total_trials'], 5)
            elif artifact_id == 'overview_plot':
                self.assertEqual(body[:8], b'\x89PNG\r\n\x1a\n')
        for artifact_id in TRACE_DOCX_ARTIFACTS:
            code, body = self.request('GET', f'/api/jobs/{job_id}/trace/{artifact_id}')
            # This fixture's registered entry never requested docx --
            # truthfully 404, same as a client-supplied path this job's
            # export never wrote, never a false 200.
            self.assertEqual(code, 404, f'{artifact_id}: {body}')
            self.assertFalse(result['trace_artifact_availability'][artifact_id]['available'])
        code, body = self.request('GET', f'/api/jobs/{job_id}/trace/not_a_real_artifact')
        self.assertEqual(code, 404)

    def test_post_docx_job_end_to_end_over_http_and_fetch_all_ten_artifacts(self):
        self.assertEqual(set(TRACE_ARTIFACTS), LEGACY_TRACE_ARTIFACT_IDS | TRACE_DOCX_ARTIFACTS)
        catalog = _catalog_with_fixture(Path(self.temp.name) / 'cat.json', Path(self.temp.name) / 'pkg', docx=True)
        self._start(trace_catalog=catalog)
        job_id = self._run_to_completion()
        code, result = self.request('GET', f'/api/jobs/{job_id}/result')
        self.assertEqual(code, 200)
        for artifact_id, (_relative, mime) in TRACE_ARTIFACTS.items():
            code, body = self.request('GET', f'/api/jobs/{job_id}/trace/{artifact_id}')
            self.assertEqual(code, 200, f'{artifact_id}: {body}')
            self.assertTrue(result['trace_artifact_availability'][artifact_id]['available'], artifact_id)
            if artifact_id == 'overview_plot':
                self.assertEqual(mime, 'image/png')
                self.assertEqual(body[:8], b'\x89PNG\r\n\x1a\n')
            elif artifact_id == 'report':
                self.assertEqual(body['total_trials'], 5)
            elif artifact_id == 'score_companion_json':
                self.assertTrue(body)
                self.assertEqual({row['view'] for row in body},
                                  {'cal12_log.json', 'calfs_log.json', 'calfs2_log.json'})
            elif artifact_id == 'score_companion_csv':
                self.assertIn(b'view,source_file,trial_index,score,score_formula,selected', body.splitlines()[0])

    def test_stale_trace_artifact_availability_missing_entirely_is_hydrated_honestly(self):
        """Mirrors test_server_archived_jobs.py's own 378-hydration regression
        test exactly, for this capability's three new entries (Codex's 452
        review): a job's saved result.json is missing trace_artifact_
        availability entirely (every completed trace job predates this field,
        since it did not exist before this tick) -- GET .../result must
        hydrate it at serve time from that job's own actual trace/ files and
        its own recorded provenance.json docx setting, never claim a docx-
        requesting job's optional artifacts are available when its export
        does not have them, and never rewrite the job's own stored
        result.json on disk."""
        catalog = _catalog_with_fixture(Path(self.temp.name) / 'cat.json', Path(self.temp.name) / 'pkg', docx=True)
        self._start(trace_catalog=catalog)
        job_id = self._run_to_completion()
        result_path = self.jobs.folder / job_id / 'result.json'
        stored = json.loads(result_path.read_text())
        self.assertIn('trace_artifact_availability', stored)  # genuinely present before the edit
        del stored['trace_artifact_availability']
        result_path.write_text(json.dumps(stored))
        code, hydrated = self.request('GET', f'/api/jobs/{job_id}/result')
        self.assertEqual(code, 200)
        availability = hydrated['trace_artifact_availability']
        for artifact_id in TRACE_ARTIFACTS:
            self.assertTrue(availability[artifact_id]['available'], artifact_id)
        # The hydration must never rewrite the job's own stored result.json.
        self.assertNotIn('trace_artifact_availability', json.loads(result_path.read_text()))

    def test_stale_trace_artifact_availability_for_a_non_docx_job_is_hydrated_as_unavailable(self):
        """Same hydration path, for a job whose registered entry never
        requested docx -- the hydrated manifest must say the three optional
        entries are unavailable (reading provenance.json's own recorded
        docx=False), never silently claim them available just because the
        manifest itself needed rebuilding."""
        catalog = _catalog_with_fixture(Path(self.temp.name) / 'cat.json', Path(self.temp.name) / 'pkg')
        self._start(trace_catalog=catalog)
        job_id = self._run_to_completion()
        result_path = self.jobs.folder / job_id / 'result.json'
        stored = json.loads(result_path.read_text())
        del stored['trace_artifact_availability']
        result_path.write_text(json.dumps(stored))
        code, hydrated = self.request('GET', f'/api/jobs/{job_id}/result')
        self.assertEqual(code, 200)
        availability = hydrated['trace_artifact_availability']
        for artifact_id in TRACE_DOCX_ARTIFACTS:
            self.assertFalse(availability[artifact_id]['available'], artifact_id)
            self.assertIn('did not request docx', availability[artifact_id]['reason'])

    def test_trace_artifact_unavailable_before_completion_and_after_cancel(self):
        """Occupies the single worker with a blocking gate (test_server.py's
        own established pattern) so the submitted job provably never starts
        executing, rather than racing a sleep against the real worker
        thread."""
        catalog = _catalog_with_fixture(Path(self.temp.name) / 'cat.json', Path(self.temp.name) / 'pkg')
        self._start(trace_catalog=catalog)
        gate = threading.Event()
        self.jobs.pool.submit(gate.wait)
        try:
            code, job = self.request('POST', '/api/jobs',
                                      dict(analysis='archived_calibration_trace', trace_id='fixture'))
            self.assertEqual(code, 202)
            self.assertEqual(self.jobs.get(job['id'])['state'], 'queued')
            code, body = self.request('GET', f"/api/jobs/{job['id']}/trace/report")
            self.assertEqual(code, 409)
            code, cancelled = self.request('DELETE', f"/api/jobs/{job['id']}")
            self.assertEqual(code, 200)
            self.assertEqual(cancelled['state'], 'cancelled')
            code, body = self.request('GET', f"/api/jobs/{job['id']}/trace/report")
            self.assertEqual(code, 409)
            self.assertFalse((self.jobs.folder / job['id'] / 'trace').exists())
        finally:
            gate.set()

    def test_post_unknown_trace_id_returns_400(self):
        catalog = _catalog_with_fixture(Path(self.temp.name) / 'cat.json', Path(self.temp.name) / 'pkg')
        self._start(trace_catalog=catalog)
        code, body = self.request('POST', '/api/jobs',
                                   dict(analysis='archived_calibration_trace', trace_id='does-not-exist'))
        self.assertEqual(code, 400)

    def test_trace_route_rejects_a_symlink_at_any_level_of_the_chain(self):
        """Mirrors test_server_archived_jobs.py's own symlink-escape
        regression test exactly, for this capability's own 'trace'
        artifact route and subfolder name."""
        def build_job_level_symlink(jobs_folder, job_id, outside):
            outside.mkdir(parents=True)
            (outside / 'trace_report.json').write_text('{"ESCAPE": true}')
            (jobs_folder / job_id).symlink_to(outside, target_is_directory=True)

        def build_trace_level_symlink(jobs_folder, job_id, outside):
            (jobs_folder / job_id).mkdir(parents=True)
            outside.mkdir(parents=True)
            (outside / 'trace_report.json').write_text('{"ESCAPE": true}')
            (jobs_folder / job_id / 'trace').symlink_to(outside, target_is_directory=True)

        for label, build in [('job', build_job_level_symlink), ('trace', build_trace_level_symlink)]:
            with self.subTest(level=label):
                self._start(trace_catalog=None, folder=Path(self.temp.name) / f'jobs_{label}')
                job_id = {'job': 'd', 'trace': 'e'}[label] * 32
                outside = Path(self.temp.name) / f'outside_{label}'
                build(self.jobs.folder, job_id, outside)
                with self.jobs.lock:
                    self.jobs.items[job_id] = {'id': job_id, 'state': 'completed', 'progress': 1,
                        'mode': 'archived_calibration_trace', 'samples': 1,
                        'created_utc': datetime.now(timezone.utc).isoformat(), 'message': 'Results ready.'}
                code, body = self.request('GET', f'/api/jobs/{job_id}/trace/report')
                self.assertEqual(code, 404, f'{label}-level symlink escape was not rejected: {body}')
                self.assertEqual(body, {'error': 'Not found.'})


if __name__ == '__main__':
    unittest.main()
