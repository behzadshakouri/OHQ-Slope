import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.calibration_trace_catalog import (CalibrationTraceCatalogError, CATALOG_SCHEMA,
    SOURCE_SCRIPT_FILES, list_entries, load_catalog, resolve_entry)
from validation.calibration_trace import CASE_ID, REQUIRED_FILES
from validation.reference_history import sha256

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
PACKAGE_DIR = DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/Calibration_package_final'
REAL_CATALOG = DROPBOX_ROOT / 'Progress/430_Worker_Calibration_Trace_CLI_2026-12-30/calibration_trace_catalog.json'
_real_available = REAL_CATALOG.is_file() and PACKAGE_DIR.is_dir()


def _write_fixture_package(directory):
    """A small, self-contained synthetic package -- never the real files --
    used for the structural/malformed-catalog and changed-file tests below."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rows_by_file = {
        'cal12_log.json': [dict(THS=.5, MW=1e-3, KS=1., cpu=1., steps=10,
                                 **{'rmse_0-48': 1., 'rmse_48-216': 1., 'J': 1.})],
        'calfs_log.json': [dict(THS=.5, MW=1e-3, KS=1., cpu=1., steps=10,
                                 **{'rmse_0-48': 1., 'rmse_48-216': 1., 'J': 1., 'Jfs': .5})],
        'calfs2_log.json': [dict(THS=.5, MW=1e-3, KS=1., cpu=1., steps=10,
                                  **{'rmse_0-48': 1., 'rmse_48-216': 1., 'J': 1., 'Jfs': .5})],
        'calfs3_log.json': [dict(THS=.5, MW=1e-3, KS=1., cpu=1., steps=10,
                                  **{'rmse_0-48': 1., 'rmse_48-216': 1., 'J': 1.})],
        'calfs4_log.json': [dict(THS=.5, MW=1e-3, KS=1., cpu=1., steps=10,
                                  **{'rmse_0-48': 1., 'rmse_48-216': 1., 'J': 1.})],
    }
    from validation.calibration_trace import REQUIRED_METRICS_BY_FILE
    for name, rows in rows_by_file.items():
        for row in rows:
            for field in REQUIRED_METRICS_BY_FILE[name]:
                row.setdefault(field, 0.0)
            row['rmse_pt'] = [1.0] * 12
        (directory / name).write_text(json.dumps(rows))
    return {name: sha256(directory / name) for name in REQUIRED_FILES}


def _write_fixture_scripts(directory, marker='fixture'):
    """Synthetic stand-ins for the five real GeoStudio source scripts --
    never parsed/imported, only hashed as bytes, so arbitrary distinct
    content is enough to exercise the binding/mismatch logic."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name in SOURCE_SCRIPT_FILES:
        (directory / name).write_text(f'# {marker} stand-in for {name}, never imported.\n')
    return {name: sha256(directory / name) for name in SOURCE_SCRIPT_FILES}


def _write_catalog(path, trace_id, directory, expected_sha256, source_script_sha256,
                    label='a fixture package'):
    catalog = dict(schema=CATALOG_SCHEMA,
                   traces=[dict(trace_id=trace_id, label=label, directory=str(directory),
                                expected_sha256=expected_sha256,
                                source_script_sha256=source_script_sha256)])
    Path(path).write_text(json.dumps(catalog))


class LoadCatalogStructuralTests(unittest.TestCase):

    def test_missing_file_refused(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(Path(tmp) / 'nope.json')

    def test_malformed_json_refused(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cat.json'
            path.write_text('{not json')
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_wrong_schema_refused(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cat.json'
            path.write_text(json.dumps({'schema': 'wrong', 'traces': []}))
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_unsupported_top_level_key_refused(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cat.json'
            path.write_text(json.dumps({'schema': CATALOG_SCHEMA, 'traces': [], 'extra': 1}))
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_entry_missing_key_refused(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cat.json'
            path.write_text(json.dumps({'schema': CATALOG_SCHEMA,
                                         'traces': [{'trace_id': 'a', 'label': 'x'}]}))
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_bad_trace_id_grammar_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, '../bad', Path(tmp) / 'pkg', hashes, scripts)
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_duplicate_trace_id_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            catalog = dict(schema=CATALOG_SCHEMA, traces=[
                dict(trace_id='dup', label='one', directory=str(Path(tmp)/'pkg'), expected_sha256=hashes,
                     source_script_sha256=scripts),
                dict(trace_id='dup', label='two', directory=str(Path(tmp)/'pkg'), expected_sha256=hashes,
                     source_script_sha256=scripts),
            ])
            path.write_text(json.dumps(catalog))
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_missing_expected_sha256_file_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            del hashes['calfs3_log.json']
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_not_hex64_digest_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            hashes['cal12_log.json'] = 'not-a-hash'
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_missing_source_script_sha256_key_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            catalog = dict(schema=CATALOG_SCHEMA, traces=[
                dict(trace_id='a', label='x', directory=str(Path(tmp)/'pkg'), expected_sha256=hashes)])
            path.write_text(json.dumps(catalog))
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_source_script_sha256_wrong_filename_set_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            del scripts['calfs4.py']
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_source_script_sha256_not_hex64_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            scripts['cal12.py'] = 'not-a-hash'
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            with self.assertRaises(CalibrationTraceCatalogError):
                load_catalog(path)

    def test_valid_catalog_loads(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            catalog = load_catalog(path)
            self.assertEqual(set(catalog['entries']), {'a'})
            self.assertEqual(catalog['source']['sha256'], sha256(path))


class ResolveAndListEntryTests(unittest.TestCase):

    def test_unknown_trace_id_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            catalog = load_catalog(path)
            with self.assertRaises(CalibrationTraceCatalogError):
                resolve_entry(catalog, 'does-not-exist')

    def test_resolve_valid_entry_returns_config_label_package_scripts(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts, label='My Label')
            catalog = load_catalog(path)
            config, label, package, source_script_sha256 = resolve_entry(catalog, 'a')
            self.assertEqual(config['case_id'], CASE_ID)
            self.assertEqual(config['expected_sha256'], hashes)
            self.assertEqual(label, 'My Label')
            self.assertEqual(package['total_trials'], 5)
            self.assertEqual(source_script_sha256, scripts)

    def test_changed_file_since_registration_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            catalog = load_catalog(path)
            (Path(tmp) / 'pkg' / 'cal12_log.json').write_text(json.dumps(
                [dict(THS=.9, MW=1e-3, KS=1., cpu=1., steps=10, **{'rmse_0-48': 1., 'rmse_48-216': 1., 'J': 1.})]))
            with self.assertRaises(CalibrationTraceCatalogError):
                resolve_entry(catalog, 'a')

    def test_changed_source_script_since_registration_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            catalog = load_catalog(path)
            # The logs (and their hashes) are untouched; only a source script's
            # bytes change after registration -- this alone must be refused.
            (Path(tmp) / 'pkg' / 'cal12.py').write_text('# tampered, not the registered script\n')
            with self.assertRaises(CalibrationTraceCatalogError):
                resolve_entry(catalog, 'a')

    def test_missing_source_script_since_registration_refused(self):
        with TemporaryDirectory() as tmp:
            hashes = _write_fixture_package(Path(tmp) / 'pkg')
            scripts = _write_fixture_scripts(Path(tmp) / 'pkg')
            path = Path(tmp) / 'cat.json'
            _write_catalog(path, 'a', Path(tmp) / 'pkg', hashes, scripts)
            catalog = load_catalog(path)
            (Path(tmp) / 'pkg' / 'calfs2.py').unlink()
            with self.assertRaises(CalibrationTraceCatalogError):
                resolve_entry(catalog, 'a')

    def test_list_entries_reports_available_and_unavailable(self):
        with TemporaryDirectory() as tmp:
            good_hashes = _write_fixture_package(Path(tmp) / 'good')
            good_scripts = _write_fixture_scripts(Path(tmp) / 'good')
            bad_hashes = dict(good_hashes)
            bad_hashes['cal12_log.json'] = 'f' * 64
            path = Path(tmp) / 'cat.json'
            catalog_dict = dict(schema=CATALOG_SCHEMA, traces=[
                dict(trace_id='good', label='Good', directory=str(Path(tmp)/'good'), expected_sha256=good_hashes,
                     source_script_sha256=good_scripts),
                dict(trace_id='bad', label='Bad', directory=str(Path(tmp)/'good'), expected_sha256=bad_hashes,
                     source_script_sha256=good_scripts),
            ])
            path.write_text(json.dumps(catalog_dict))
            catalog = load_catalog(path)
            results = {entry['trace_id']: entry for entry in list_entries(catalog)}
            self.assertTrue(results['good']['available'])
            self.assertIsNone(results['good']['detail'])
            self.assertFalse(results['bad']['available'])
            self.assertIsNotNone(results['bad']['detail'])
            # Never a raw path or hash leaked into the browser-safe listing.
            for entry in results.values():
                self.assertNotIn('directory', entry)
                self.assertNotIn('expected_sha256', entry)
                self.assertNotIn('source_script_sha256', entry)


@unittest.skipUnless(_real_available, 'Real registered calibration package/catalog not present on this host.')
class RealCatalogTests(unittest.TestCase):

    def test_real_catalog_resolves_all_43_trials(self):
        catalog = load_catalog(REAL_CATALOG)
        self.assertEqual(set(catalog['entries']), {'geostudio_12pt_calibration_package'})
        config, label, package, source_script_sha256 = resolve_entry(
            catalog, 'geostudio_12pt_calibration_package')
        self.assertEqual(package['total_trials'], 43)
        self.assertEqual(package['max_J_formula_difference'], 0.0)
        self.assertTrue(label)
        self.assertEqual(set(source_script_sha256), set(SOURCE_SCRIPT_FILES))
        for name, digest in source_script_sha256.items():
            self.assertEqual(digest, sha256(PACKAGE_DIR / name))

    def test_real_catalog_list_entries_available(self):
        catalog = load_catalog(REAL_CATALOG)
        entries = list_entries(catalog)
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]['available'])


if __name__ == '__main__':
    unittest.main()
