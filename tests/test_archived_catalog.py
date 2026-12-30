import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.archived_catalog import (CATALOG_SCHEMA, SUPPLEMENTAL_REFERENCE_SCHEMA, CatalogError,
    list_entries, load_catalog, resolve_entry)
from validation.a1_archived_workflow import run_workflow
from validation.a1_calibration_objective import decode_parameters
from validation.external_cases import A1_CASE
from validation.reference_history import SCHEMA, row, sha256, write_history, write_json

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
REAL_CATALOG = DROPBOX_ROOT / 'Progress/323_Worker_Archived_Catalog_Portal_2026-12-30/archive_catalog.json'


def _make_run(folder, case_id=A1_CASE, rows=(), backend='test', bound_u=(0.5,) * 8):
    """Always writes a source_snapshot/params_A1.json bound to decode_
    parameters(bound_u) for both the full and split variants, and the
    manifest's own source_sha256 for it -- required since Codex's 330
    review: every resolve_entry call now ALWAYS constructs an
    ArchivedHistoryBackend and checks the registered candidate_u against
    it, not only when an entry additionally declares an optional
    parameter_provenance/candidate_parameters. The default bound_u matches
    _workflow_config()'s own default candidate_u=[0.5]*8 for both stages,
    so every test using the defaults together resolves cleanly; a test
    that needs a genuine mismatch passes a different bound_u or candidate_u."""
    folder = Path(folder)
    folder.mkdir(parents=True)
    write_history(folder / 'history.csv', list(rows))
    snapshot_dir = folder / 'source_snapshot'
    snapshot_dir.mkdir()
    snapshot_path = snapshot_dir / 'params_A1.json'
    bound_params = decode_parameters(list(bound_u))
    write_json(snapshot_path, dict(full=bound_params, split=bound_params))
    write_json(folder / 'manifest.json', dict(schema=SCHEMA, case_id=case_id, backend=backend,
               state='completed', history_sha256=sha256(folder / 'history.csv'),
               source_sha256={'params_A1.json': sha256(snapshot_path)}))
    return folder


_FIXTURE_ROWS = [row(0, 'pore_pressure', 'P4', 'observations', 1.0), row(1, 'pore_pressure', 'P4', 'observations', 1.0)]


def _workflow_config(case_id=A1_CASE):
    return dict(case_id=case_id,
                calibration_stages=dict(full_26h=dict(model_variant='full_raw', through_h_inclusive=26,
                                                        candidate_u=[0.5] * 8),
                                         split_20h=dict(model_variant='split_raw', through_h_inclusive=20,
                                                         candidate_u=[0.5] * 8)))


def _entry(case_id, run_id, run_dir, expected_history_sha256=None, workflow_config=None, **overrides):
    entry = dict(case_id=case_id, run_id=run_id, label=f'{case_id}/{run_id} test entry', run=str(run_dir),
                 expected_history_sha256=expected_history_sha256 or sha256(Path(run_dir) / 'history.csv'),
                 workflow_config=workflow_config or _workflow_config())
    entry.update(overrides)
    return entry


def _catalog_file(path, *entries):
    write_json(path, dict(schema=CATALOG_SCHEMA, cases=list(entries)))
    return path


class LoadCatalogTests(unittest.TestCase):
    def test_well_formed_single_entry_loads(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            self.assertEqual(catalog['schema'], CATALOG_SCHEMA)
            self.assertEqual(list(catalog['entries']), [('case_a', 'run_a')])

    def test_source_records_catalog_file_path_and_hash(self):
        """Lets a provenance-recording caller (backend.server.Jobs) name
        exactly which catalog version was in effect, without re-reading the
        file."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            self.assertEqual(catalog['source']['path'], str(path.resolve()))
            self.assertEqual(catalog['source']['sha256'], sha256(path))

    def test_missing_file_raises_catalog_error(self):
        with TemporaryDirectory() as temp:
            with self.assertRaises(CatalogError):
                load_catalog(Path(temp) / 'does_not_exist.json')

    def test_invalid_json_raises_catalog_error(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'catalog.json'
            path.write_text('{not valid json')
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_wrong_schema_rejected(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'catalog.json'
            write_json(path, dict(schema='some.other.schema', cases=[]))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_unsupported_top_level_key_rejected(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'catalog.json'
            write_json(path, dict(schema=CATALOG_SCHEMA, cases=[], extra_key='nope'))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_cases_not_a_list_rejected(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'catalog.json'
            write_json(path, dict(schema=CATALOG_SCHEMA, cases={'case_a': 'run_a'}))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_entry_missing_required_key_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            entry = _entry('case_a', 'run_a', run_dir)
            del entry['label']
            path = _catalog_file(Path(temp) / 'catalog.json', entry)
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_entry_unexpected_key_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            entry = _entry('case_a', 'run_a', run_dir, solver_command='rm -rf /')
            path = _catalog_file(Path(temp) / 'catalog.json', entry)
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_empty_case_id_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('', 'run_a', run_dir))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_duplicate_case_run_id_pair_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir), _entry('case_a', 'run_a', run_dir))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_two_distinct_entries_both_load(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir), _entry('case_a', 'run_b', run_dir))
            catalog = load_catalog(path)
            self.assertEqual(sorted(catalog['entries']), [('case_a', 'run_a'), ('case_a', 'run_b')])

    def test_workflow_config_must_not_declare_its_own_run(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            bad_config = dict(_workflow_config(), run=str(run_dir))
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=bad_config))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_workflow_config_must_declare_explicit_case_id(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            bad_config = _workflow_config()
            del bad_config['case_id']
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=bad_config))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_malformed_entry_not_an_object_rejected(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'catalog.json'
            write_json(path, dict(schema=CATALOG_SCHEMA, cases=['not an object']))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_codex_324_probe_slash_and_control_character_selector_rejected(self):
        """Exact Codex 324 probe: case_id='../bad/control\\n', run_id='../../run'
        loaded and listed as available=True before this fix -- these were dict
        keys, never a filesystem path, so nothing was actually traversed, but
        322 requires malformed identifiers rejected before any future route/UI
        binding relies on them being safe."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('../bad/control\n', '../../run', run_dir))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_codex_a20_probe_trailing_newline_on_otherwise_valid_selector_rejected(self):
        """Exact Codex A20 probe: Python's `$` anchor matches just before a
        trailing newline even without re.MULTILINE, so `_ID_PATTERN.match`
        (fixed here to `.fullmatch`) previously accepted 'case1\\n' as if it
        were the clean id 'case1'."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case1\n', 'run_a', run_dir))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_codex_a20_probe_trailing_newline_on_otherwise_valid_hash_rejected(self):
        """Same `.match` vs `.fullmatch` gap, for expected_history_sha256:
        64 valid hex characters plus a trailing newline previously passed."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            bad_hash = sha256(run_dir / 'history.csv') + '\n'
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, expected_history_sha256=bad_hash))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_selector_with_internal_whitespace_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case a', 'run_a', run_dir))
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_selector_with_leading_dot_or_dash_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('.hidden', 'run_a', run_dir))
            with self.assertRaises(CatalogError):
                load_catalog(path)
            path2 = _catalog_file(Path(temp) / 'catalog2.json', _entry('-case', 'run_a', run_dir))
            with self.assertRaises(CatalogError):
                load_catalog(path2)

    def test_selector_grammar_accepts_realistic_ids(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('a1_reference', 'seed-7', run_dir),
                                  _entry('case.v2', 'run_42', run_dir))
            catalog = load_catalog(path)
            self.assertEqual(sorted(catalog['entries']), [('a1_reference', 'seed-7'), ('case.v2', 'run_42')])

    def test_expected_history_sha256_must_be_a_real_hex_digest(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            for bad_hash in ('not-a-hash', 'deadbeef', sha256(run_dir / 'history.csv').upper()):
                path = _catalog_file(Path(temp) / 'catalog.json',
                                      _entry('case_a', 'run_a', run_dir, expected_history_sha256=bad_hash))
                with self.assertRaises(CatalogError):
                    load_catalog(path)


def _write_analytical_csv(path, rows=((1.0, 1.0), (24.0, 1.3))):
    import csv
    with open(path, 'w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_h', 'FS'])
        writer.writerows(rows)
    return path


def _supplemental_reference(path, case_id=A1_CASE, **overrides):
    ref = dict(schema=SUPPLEMENTAL_REFERENCE_SCHEMA, purpose='paper_analytical_0_26', case_id=case_id,
               source_path=str(path), expected_sha256=sha256(path),
               units={'time': 'hours', 'value': 'dimensionless_fs'}, label='Xu et al. analytical FS curve')
    ref.update(overrides)
    return ref


class SupplementalReferenceTests(unittest.TestCase):
    """Codex 342/346: a versioned, hash-pinned supplemental reference is
    the ONLY optional catalog entry key; structural shape is checked at
    load_catalog time, and the pinned bytes are re-verified at every
    resolve_entry call, mirroring expected_history_sha256 exactly."""

    def test_well_formed_supplemental_reference_loads_and_resolves(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(csv_path))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            resolved_config, label, manifest = resolve_entry(catalog, 'case_a', 'run_a')
            self.assertEqual(resolved_config['analytical_csv'], str(csv_path))

    def test_entry_without_supplemental_reference_is_unaffected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp)/'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            resolved_config, _, _ = resolve_entry(catalog, 'case_a', 'run_a')
            self.assertNotIn('analytical_csv', resolved_config)

    def test_rejects_missing_or_extra_supplemental_reference_key(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            bad = _supplemental_reference(csv_path)
            del bad['units']
            bad['extra_key'] = 'nope'
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=bad)
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, "missing \\['units'\\].*unexpected \\['extra_key'\\]"):
                load_catalog(path)

    def test_rejects_wrong_schema(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir,
                            supplemental_reference=_supplemental_reference(csv_path, schema='wrong.v0'))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, 'requires schema'):
                load_catalog(path)

    def test_rejects_unsupported_purpose(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir,
                            supplemental_reference=_supplemental_reference(csv_path, purpose='seismic_load'))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, 'requires schema'):
                load_catalog(path)

    def test_rejects_case_id_mismatch_with_the_scientific_case_identity(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir,
                            supplemental_reference=_supplemental_reference(csv_path, case_id='some_other_case'))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, 'scientific case identity'):
                load_catalog(path)

    def test_supplement_case_id_binds_to_workflow_config_not_the_entrys_own_selector(self):
        """Codex 350 finding 3: an entry's top-level case_id is only an
        operator-chosen selector; a selector that differs from the
        scientific identity (workflow_config['case_id']) must not by
        itself reject an otherwise-correct supplement."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('a1_reference', 'run_a', run_dir,
                            supplemental_reference=_supplemental_reference(csv_path, case_id=A1_CASE))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            resolved_config, _, _ = resolve_entry(catalog, 'a1_reference', 'run_a')  # must not raise
            self.assertEqual(resolved_config['analytical_csv'], str(csv_path))

    def test_rejects_malformed_expected_sha256(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir,
                            supplemental_reference=_supplemental_reference(csv_path, expected_sha256='not-a-hash'))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, 'expected_sha256'):
                load_catalog(path)

    def test_rejects_wrong_units(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir,
                            supplemental_reference=_supplemental_reference(
                                csv_path, units={'time': 'seconds', 'value': 'dimensionless_fs'}))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, 'units must be exactly'):
                load_catalog(path)

    def test_workflow_config_cannot_declare_its_own_analytical_csv(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            cfg = dict(_workflow_config(), analytical_csv='/sneaky/path.csv')
            entry = _entry('case_a', 'run_a', run_dir, workflow_config=cfg)
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, "own 'analytical_csv'"):
                load_catalog(path)

    def test_workflow_config_cannot_declare_its_own_analytical_csv_expected_sha256(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            cfg = dict(_workflow_config(), analytical_csv_expected_sha256='a'*64)
            entry = _entry('case_a', 'run_a', run_dir, workflow_config=cfg)
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            with self.assertRaisesRegex(CatalogError, "own 'analytical_csv'"):
                load_catalog(path)

    def test_resolved_config_carries_expected_sha256_so_a_registered_hash_pin_change_is_detectable(self):
        """Codex 350 finding 2: rewriting the file AND consistently updating
        the catalog's own pinned expected_sha256 must not leave resolved_
        config identical before/after -- a caller's submit-vs-execute
        identity snapshot (backend.server's own deep-copied dict compare)
        must see this as a different configuration."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(csv_path))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            before, _, _ = resolve_entry(catalog, 'case_a', 'run_a')
            _write_analytical_csv(csv_path, rows=((1.0, 2.0), (24.0, 2.3)))
            catalog['entries'][('case_a', 'run_a')]['supplemental_reference']['expected_sha256'] = sha256(csv_path)
            after, _, _ = resolve_entry(catalog, 'case_a', 'run_a')
            self.assertEqual(before['analytical_csv'], after['analytical_csv'])  # same path string
            self.assertNotEqual(before['analytical_csv_expected_sha256'], after['analytical_csv_expected_sha256'])
            self.assertNotEqual(before, after)  # the whole resolved_config now differs

    def test_resolve_rejects_a_pinned_but_nan_poisoned_supplemental_file(self):
        """Codex 350 finding 3: a file that hash-matches its pin but does
        not actually parse as a valid curve must not be listed available --
        a bare hash comparison alone cannot catch this."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            nan_csv = Path(temp)/'nan_fig15.csv'
            nan_csv.write_text('time_h,FS\n1.0,nan\n24.0,1.3\n')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(nan_csv))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            with self.assertRaisesRegex(CatalogError, 'finite'):
                resolve_entry(catalog, 'case_a', 'run_a')
            self.assertFalse(list_entries(catalog)[0]['available'])

    def test_resolve_rejects_a_supplemental_file_whose_bytes_changed_since_registration(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(csv_path))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            _write_analytical_csv(csv_path, rows=((1.0, 1.0), (24.0, 9.9)))  # bytes changed post-registration
            with self.assertRaisesRegex(CatalogError, 'failed independent verification'):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_resolve_rejects_a_missing_supplemental_file(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(csv_path))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            csv_path.unlink()
            with self.assertRaisesRegex(CatalogError, 'failed independent verification'):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_list_entries_flags_has_supplemental_reference_without_leaking_its_path(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(csv_path))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            [listed] = list_entries(catalog)
            self.assertTrue(listed['has_supplemental_reference'])
            self.assertNotIn(str(csv_path), json.dumps(listed))

    def test_list_entries_reports_unavailable_for_a_stale_supplemental_file(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(csv_path))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            _write_analytical_csv(csv_path, rows=((1.0, 1.0), (24.0, 9.9)))
            results = list_entries(catalog)
            self.assertEqual(len(results), 1)
            self.assertFalse(results[0]['available'])
            self.assertIn('hash mismatch', results[0]['detail'])

    def test_resolved_config_with_supplement_still_passes_validate_config(self):
        # End-to-end confidence: the resolved config (now carrying
        # analytical_csv) must be exactly what a1_archived_workflow's own
        # validate_config accepts -- not just structurally plausible here.
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp)/'run', rows=_FIXTURE_ROWS)
            csv_path = _write_analytical_csv(Path(temp)/'fig15.csv')
            entry = _entry('case_a', 'run_a', run_dir, supplemental_reference=_supplemental_reference(csv_path))
            path = _catalog_file(Path(temp)/'catalog.json', entry)
            catalog = load_catalog(path)
            resolved_config, _, _ = resolve_entry(catalog, 'case_a', 'run_a')  # already calls validate_config
            self.assertEqual(resolved_config['analytical_csv'], str(csv_path))


class ResolveEntryTests(unittest.TestCase):
    def test_resolves_a_valid_registered_entry(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            config, label, manifest = resolve_entry(catalog, 'case_a', 'run_a')
            self.assertEqual(config['run'], str(run_dir))
            self.assertEqual(config['case_id'], A1_CASE)
            self.assertEqual(label, 'case_a/run_a test entry')
            self.assertEqual(manifest['case_id'], A1_CASE)

    def test_unknown_case_id_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            with self.assertRaises(CatalogError):
                resolve_entry(catalog, 'unregistered_case', 'run_a')

    def test_unknown_run_id_for_a_known_case_id_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            with self.assertRaises(CatalogError):
                resolve_entry(catalog, 'case_a', 'unregistered_run')

    def test_deleted_run_directory_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            import shutil
            shutil.rmtree(run_dir)
            with self.assertRaises(CatalogError):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_changed_history_since_registration_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            # Mutate the run's history + manifest AFTER the catalog recorded its hash --
            # simulates a run directory silently replaced since registration.
            new_rows = _FIXTURE_ROWS + [row(2, 'pore_pressure', 'P4', 'observations', 2.0)]
            write_history(run_dir / 'history.csv', new_rows)
            write_json(run_dir / 'manifest.json', dict(schema=SCHEMA, case_id=A1_CASE, backend='test',
                       state='completed', history_sha256=sha256(run_dir / 'history.csv')))
            with self.assertRaises(CatalogError):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_manifest_case_id_mismatch_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', case_id='some_other_case', rows=_FIXTURE_ROWS)
            # workflow_config declares A1_CASE (the default _workflow_config()), but the
            # run's own manifest says 'some_other_case' -- must be refused, not silently used.
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            with self.assertRaises(CatalogError):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_incomplete_run_state_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = Path(temp) / 'run'
            run_dir.mkdir()
            write_history(run_dir / 'history.csv', _FIXTURE_ROWS)
            write_json(run_dir / 'manifest.json', dict(schema=SCHEMA, case_id=A1_CASE, backend='test',
                       state='running', history_sha256=sha256(run_dir / 'history.csv')))
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            with self.assertRaises(CatalogError):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_codex_324_probe_missing_calibration_stages_and_seismic_load_rejected(self):
        """Exact Codex 324 probe: workflow_config.calibration_stages={} plus an
        injected seismic_load key was reported available=True before this fix,
        because resolve_entry never ran any preflight on the embedded config --
        it would only have failed later, inside run_workflow, after a job was
        already queued."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            broken_config = dict(case_id=A1_CASE, calibration_stages={}, seismic_load=dict(kh=.1))
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=broken_config))
            catalog = load_catalog(path)
            with self.assertRaisesRegex(CatalogError, 'seismic_load'):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_workflow_config_missing_one_calibration_stage_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            config = _workflow_config()
            del config['calibration_stages']['split_20h']
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=config))
            catalog = load_catalog(path)
            with self.assertRaisesRegex(CatalogError, 'calibration_stages'):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_workflow_config_wrong_stage_binding_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            config = _workflow_config()
            # full_26h's own fixed binding is (full_raw, 26) -- hand it split_20h's instead.
            config['calibration_stages']['full_26h']['model_variant'] = 'split_raw'
            config['calibration_stages']['full_26h']['through_h_inclusive'] = 20
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=config))
            catalog = load_catalog(path)
            with self.assertRaises(CatalogError):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_codex_326_wrong_length_candidate_u_rejected_before_queueing(self):
        """Per Codex's 326 review: a config with a wrong candidate vector
        must not be advertised as usable merely because its keys are shaped
        correctly -- decode_parameters's own pure length/finiteness check now
        runs at resolve_entry, before any job could be queued."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            config = _workflow_config()
            config['calibration_stages']['full_26h']['candidate_u'] = [0.5] * 6  # wrong length
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=config))
            catalog = load_catalog(path)
            with self.assertRaisesRegex(CatalogError, 'candidate_u'):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_codex_326_non_finite_candidate_u_rejected_before_queueing(self):
        # JSON itself cannot carry NaN/Infinity (write_json uses allow_nan=False,
        # same as production), so this constructs the already-loaded catalog
        # structure directly rather than round-tripping through a file --
        # resolve_entry's own check does not care how the dict was built.
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            config = _workflow_config()
            config['calibration_stages']['split_20h']['candidate_u'] = [0.5] * 7 + [float('nan')]
            entry = _entry('case_a', 'run_a', run_dir, workflow_config=config)
            catalog = {'schema': CATALOG_SCHEMA, 'entries': {('case_a', 'run_a'): entry}}
            with self.assertRaisesRegex(CatalogError, 'candidate_u'):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_declared_provenance_fields_are_optional_but_binding_is_always_checked(self):
        """The common case (no parameter_provenance/candidate_parameters
        declared, true of every entry registered so far) resolves cleanly
        when candidate_u genuinely matches the bound snapshot -- declaring
        neither optional field does not exempt an entry from the always-on
        candidate-binding check (see the next test for the mismatch case)."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            resolve_entry(catalog, 'case_a', 'run_a')  # must not raise

    def test_codex_330_probe_wrong_candidate_without_any_declaration_rejected(self):
        """Exact Codex 330 probe (Progress/330's
        wrong_candidate_without_declarations.json): against the REAL
        archive, full_26h.candidate_u swapped to [.5]*8 with NEITHER
        optional field declared was listed available=True -- the prior
        preflight only constructed ArchivedHistoryBackend when a
        declaration was present, so an undeclared wrong candidate went
        unchecked. Reproduced here with the local fixture: bound_u=1.0 (so
        the snapshot's bound parameters differ from the default
        candidate_u=0.5 the unchanged split_20h stage still uses)."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS, bound_u=(1.0,) * 8)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            with self.assertRaisesRegex(CatalogError, 'candidate_u'):
                resolve_entry(catalog, 'case_a', 'run_a')
            listed = list_entries(catalog)[0]
            self.assertFalse(listed['available'])
            self.assertIn('candidate_u', listed['detail'])

    def test_codex_328_probe_wrong_declared_provenance_rejected_before_queueing(self):
        """Exact Codex 328 probe (see Progress/328's
        wrong_bound_candidate_catalog.json/binding_preflight_probe.json): a
        declared parameter_provenance with an all-zero hash and a wrong
        variant was listed available=True -- actually running it correctly
        fails the stage (calib.run_task's own check_declared_provenance
        catches it), but only once a job was already queued. Now caught at
        resolve_entry/list_entries, before that."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            config = _workflow_config()
            config['calibration_stages']['full_26h']['parameter_provenance'] = dict(
                sha256='0' * 64, variant='WRONG')
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=config))
            catalog = load_catalog(path)
            with self.assertRaisesRegex(CatalogError, 'declared provenance'):
                resolve_entry(catalog, 'case_a', 'run_a')
            listed = list_entries(catalog)[0]
            self.assertFalse(listed['available'])
            self.assertIn('declared provenance', listed['detail'])

    def test_codex_328_probe_wrong_declared_candidate_parameters_rejected(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            config = _workflow_config()
            config['calibration_stages']['split_20h']['candidate_parameters'] = dict(
                decode_parameters([0.5] * 8), Ks=99.0)
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=config))
            catalog = load_catalog(path)
            with self.assertRaisesRegex(CatalogError, 'declared provenance'):
                resolve_entry(catalog, 'case_a', 'run_a')

    def test_correctly_declared_provenance_still_resolves(self):
        """A declaration that is actually correct must not be rejected --
        this preflight verifies a declaration against reality, it does not
        simply forbid declaring one."""
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            actual_hash = sha256(run_dir / 'source_snapshot' / 'params_A1.json')
            config = _workflow_config()
            config['calibration_stages']['full_26h']['parameter_provenance'] = dict(
                sha256=actual_hash, variant='full')
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=config))
            catalog = load_catalog(path)
            resolve_entry(catalog, 'case_a', 'run_a')  # must not raise

    def test_resolved_config_is_directly_usable_by_run_workflow(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            config, _, _ = resolve_entry(catalog, 'case_a', 'run_a')
            report = run_workflow(config)
            self.assertEqual(report['case_id'], A1_CASE)
            self.assertEqual(report['run'], str(run_dir.resolve()))


class ListEntriesTests(unittest.TestCase):
    def test_lists_available_entry_without_raw_path_or_config(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            listing = list_entries(catalog)
            self.assertEqual(listing, [dict(case_id='case_a', run_id='run_a',
                                             label='case_a/run_a test entry', available=True, detail=None,
                                             has_supplemental_reference=False)])
            dumped = json.dumps(listing)
            self.assertNotIn(str(run_dir), dumped)

    def test_lists_unavailable_entry_with_a_concise_detail_not_a_crash(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json', _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            import shutil
            shutil.rmtree(run_dir)
            [listed] = list_entries(catalog)
            self.assertFalse(listed['available'])
            self.assertIsInstance(listed['detail'], str)
            self.assertTrue(listed['detail'])

    def test_codex_324_probe_broken_workflow_config_lists_unavailable_with_reason(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            broken_config = dict(case_id=A1_CASE, calibration_stages={}, seismic_load=dict(kh=.1))
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_a', 'run_a', run_dir, workflow_config=broken_config))
            catalog = load_catalog(path)
            [listed] = list_entries(catalog)
            self.assertFalse(listed['available'])
            self.assertIn('seismic_load', listed['detail'])

    def test_sorted_by_case_then_run_id(self):
        with TemporaryDirectory() as temp:
            run_dir = _make_run(Path(temp) / 'run', rows=_FIXTURE_ROWS)
            path = _catalog_file(Path(temp) / 'catalog.json',
                                  _entry('case_b', 'run_a', run_dir), _entry('case_a', 'run_b', run_dir),
                                  _entry('case_a', 'run_a', run_dir))
            catalog = load_catalog(path)
            ordering = [(e['case_id'], e['run_id']) for e in list_entries(catalog)]
            self.assertEqual(ordering, [('case_a', 'run_a'), ('case_a', 'run_b'), ('case_b', 'run_a')])


@unittest.skipUnless(REAL_CATALOG.is_file() and REAL_RUN.is_dir(), 'Real archived catalog/run not present on this host.')
class RealCatalogReproductionTests(unittest.TestCase):
    """Exercises the ACTUAL operator catalog (Dropbox Progress/323) against the ACTUAL
    completed a1_wrapped archive -- not a synthetic fixture -- proving the real registered
    entry resolves and that its resolved config reproduces the same 12/12-criteria, five-
    known-failures result Codex A18/322 and Progress/313/314/315 already established."""

    def test_real_entry_resolves_and_matches_the_registered_archive(self):
        catalog = load_catalog(REAL_CATALOG)
        config, label, manifest = resolve_entry(catalog, 'a1_reference', 'seed7')
        self.assertEqual(Path(config['run']), REAL_RUN.resolve())
        self.assertEqual(manifest['case_id'], A1_CASE)
        self.assertTrue(label)

    def test_real_entry_reproduces_the_known_312_313_criteria_count(self):
        catalog = load_catalog(REAL_CATALOG)
        config, _, _ = resolve_entry(catalog, 'a1_reference', 'seed7')
        report = run_workflow(config)
        summary = report['scientific_summary']
        self.assertEqual(summary['criteria_evaluated_count'], 12)
        self.assertEqual(summary['coverage_gaps'], [])
        self.assertFalse(summary['all_known_source_criteria_pass'])
        self.assertEqual({s['status'] for s in report['software_stage_status'].values()}, {'ok'})


if __name__ == '__main__':
    unittest.main()
