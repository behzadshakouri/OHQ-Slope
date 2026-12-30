import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from validation.calibration_trace import (CASE_ID, REQUIRED_FILES, SCHEMA, TraceError,
    build_and_save_trace_report, check_J_formula, load_calibration_trace_package,
    load_trace_file, lowest_recorded, main, normalize_trace_file, validate_report_settings)
from validation.reference_history import sha256

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
PACKAGE_DIR = DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/Calibration_package_final'

EXPECTED_ROW_COUNTS = {
    'cal12_log.json': 19,
    'calfs_log.json': 8,
    'calfs2_log.json': 7,
    'calfs3_log.json': 5,
    'calfs4_log.json': 4,
}
EXPECTED_HAS_JFS = {
    'cal12_log.json': False,
    'calfs_log.json': True,
    'calfs2_log.json': True,
    'calfs3_log.json': False,
    'calfs4_log.json': False,
}


def _real_expected_sha256():
    return {name: sha256(PACKAGE_DIR / name) for name in REQUIRED_FILES}


def _real_config():
    return dict(case_id=CASE_ID, directory=str(PACKAGE_DIR), expected_sha256=_real_expected_sha256())


class RealPackageTests(unittest.TestCase):
    """Exercises the actual, delivered 5 files -- no fixture, no mutation."""

    def test_package_dir_has_all_five_files(self):
        for name in REQUIRED_FILES:
            self.assertTrue((PACKAGE_DIR / name).is_file(), name)

    def test_loads_all_43_rows_in_exact_order_per_file(self):
        package = load_calibration_trace_package(_real_config())
        self.assertEqual(package['schema'], SCHEMA)
        self.assertEqual(package['total_trials'], 43)
        for name, expected_count in EXPECTED_ROW_COUNTS.items():
            rows = package['files'][name]
            self.assertEqual(len(rows), expected_count, name)
            # recorded trial order preserved: trial_index is 0..n-1 in file order
            self.assertEqual([r['trial_index'] for r in rows], list(range(expected_count)), name)

    def test_row_values_are_exact_roundtrip_of_the_real_file(self):
        package = load_calibration_trace_package(_real_config())
        for name in REQUIRED_FILES:
            raw_rows = json.loads((PACKAGE_DIR / name).read_text())
            normalized = package['files'][name]
            self.assertEqual(len(raw_rows), len(normalized))
            for raw, norm in zip(raw_rows, normalized):
                for key, value in raw.items():
                    self.assertEqual(norm[key], value, f'{name} field {key!r}')

    def test_J_formula_reproduces_exactly_zero_difference(self):
        package = load_calibration_trace_package(_real_config())
        self.assertEqual(package['max_J_formula_difference'], 0.0)
        for rows in package['files'].values():
            for row in rows:
                self.assertEqual(row['J_formula_difference'], 0.0)

    def test_missing_Jfs_is_explicit_none_with_reason_never_fabricated(self):
        package = load_calibration_trace_package(_real_config())
        for name, has_jfs in EXPECTED_HAS_JFS.items():
            rows = package['files'][name]
            for row in rows:
                if has_jfs:
                    self.assertIsNotNone(row['Jfs'], name)
                    self.assertNotIn('Jfs_reason', row, name)
                else:
                    self.assertIsNone(row['Jfs'], name)
                    self.assertIn(name, row['Jfs_reason'])

    def test_lowest_recorded_J_is_a_genuine_per_file_minimum(self):
        package = load_calibration_trace_package(_real_config())
        for name, rows in package['files'].items():
            direct_min = min(r['J'] for r in rows)
            reported = package['lowest_recorded_J_by_file'][name]
            self.assertEqual(reported['value'], direct_min, name)
            self.assertEqual(reported['source_file'], name)
            self.assertIn('not a cross-file joint optimum', reported['label'])

    def test_lowest_recorded_Jfs_only_present_for_files_that_have_it(self):
        package = load_calibration_trace_package(_real_config())
        self.assertEqual(set(package['lowest_recorded_Jfs_by_file']), {'calfs_log.json', 'calfs2_log.json'})

    def test_units_note_states_units_unverified_and_cpu_not_a_benchmark(self):
        package = load_calibration_trace_package(_real_config())
        self.assertIn('not independently established', package['units_note'])
        self.assertIn('cpu', package['units_note'])
        self.assertIn('not a benchmark', package['units_note'])

    def test_wrong_case_id_refused(self):
        config = _real_config()
        config['case_id'] = 'xu2022_a1_rainfall'
        with self.assertRaises(TraceError):
            load_calibration_trace_package(config)

    def test_changed_hash_refused(self):
        config = _real_config()
        config['expected_sha256']['cal12_log.json'] = 'f' * 64
        with self.assertRaises(TraceError):
            load_calibration_trace_package(config)

    def test_missing_expected_sha256_entry_refused(self):
        config = _real_config()
        del config['expected_sha256']['calfs3_log.json']
        with self.assertRaises(TraceError):
            load_calibration_trace_package(config)

    def test_unexpected_extra_file_declaration_refused(self):
        config = _real_config()
        config['expected_sha256']['not_a_real_file.json'] = 'a' * 64
        with self.assertRaises(TraceError):
            load_calibration_trace_package(config)


class SyntheticMalformedInputTests(unittest.TestCase):
    """Fixtures only -- never mutates the real delivered files."""

    def _write(self, directory, name, rows):
        path = Path(directory) / name
        path.write_text(json.dumps(rows))
        return path

    def test_non_finite_value_refused(self):
        with TemporaryDirectory() as tmp:
            path = self._write(tmp, 'cal12_log.json',
                [dict(THS=0.5, MW=1e-3, KS=1.0, cpu=1.0, steps=10,
                      **{'rmse_0-48': float('nan'), 'rmse_48-216': 1.0, 'J': 0.5})])
            with self.assertRaises(TraceError):
                load_trace_file(path, sha256(path))

    def test_non_finite_vector_entry_refused(self):
        with TemporaryDirectory() as tmp:
            path = self._write(tmp, 'cal12_log.json',
                [dict(THS=0.5, MW=1e-3, KS=1.0, cpu=1.0, steps=10,
                      **{'rmse_0-48': 1.0, 'rmse_48-216': 1.0, 'J': 1.0,
                         'rmse_pt': [1.0, float('inf')]})])
            with self.assertRaises(TraceError):
                load_trace_file(path, sha256(path))

    def test_missing_required_field_refused(self):
        with TemporaryDirectory() as tmp:
            path = self._write(tmp, 'cal12_log.json', [dict(THS=0.5, MW=1e-3, KS=1.0, cpu=1.0)])
            with self.assertRaises(TraceError):
                load_trace_file(path, sha256(path))

    def test_empty_array_refused(self):
        with TemporaryDirectory() as tmp:
            path = self._write(tmp, 'cal12_log.json', [])
            with self.assertRaises(TraceError):
                load_trace_file(path, sha256(path))

    def test_non_object_row_refused(self):
        with TemporaryDirectory() as tmp:
            path = self._write(tmp, 'cal12_log.json', [1, 2, 3])
            with self.assertRaises(TraceError):
                load_trace_file(path, sha256(path))

    def test_malformed_json_refused(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cal12_log.json'
            path.write_text('{not valid json')
            with self.assertRaises(TraceError):
                load_trace_file(path, sha256(path))

    def test_missing_file_refused(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(TraceError):
                load_trace_file(Path(tmp) / 'does_not_exist.json', 'a' * 64)


class CheckJFormulaTests(unittest.TestCase):

    def test_matches_when_stored_J_is_correct(self):
        row = {'rmse_0-48': 2.0, 'rmse_48-216': 4.0, 'J': 3.0}
        self.assertEqual(check_J_formula(row), 0.0)

    def test_nonzero_when_stored_J_disagrees(self):
        row = {'rmse_0-48': 2.0, 'rmse_48-216': 4.0, 'J': 999.0}
        self.assertAlmostEqual(check_J_formula(row), 996.0)


class NormalizeTraceFileTests(unittest.TestCase):

    def test_adds_provenance_without_altering_original_fields(self):
        rows = [{'THS': 0.5, 'MW': 1e-3, 'KS': 1.0, 'rmse_0-48': 1.0, 'rmse_48-216': 1.0, 'J': 1.0}]
        normalized = normalize_trace_file('cal12_log.json', rows, 'deadbeef')
        record = normalized[0]
        self.assertEqual(record['THS'], 0.5)
        self.assertEqual(record['trial_index'], 0)
        self.assertEqual(record['source_file'], 'cal12_log.json')
        self.assertEqual(record['source_sha256'], 'deadbeef')
        self.assertIsNone(record['Jfs'])
        self.assertIn('cal12_log.json', record['Jfs_reason'])

    def test_real_Jfs_value_is_preserved_unchanged(self):
        rows = [{'THS': 0.5, 'MW': 1e-3, 'KS': 1.0, 'rmse_0-48': 1.0, 'rmse_48-216': 1.0, 'J': 1.0,
                  'Jfs': 0.42}]
        normalized = normalize_trace_file('calfs_log.json', rows, 'deadbeef')
        self.assertEqual(normalized[0]['Jfs'], 0.42)
        self.assertNotIn('Jfs_reason', normalized[0])


class LowestRecordedTests(unittest.TestCase):

    def test_returns_genuine_minimum_and_none_when_metric_absent(self):
        rows = [dict(trial_index=0, source_file='x.json', J=5.0),
                dict(trial_index=1, source_file='x.json', J=2.0),
                dict(trial_index=2, source_file='x.json', J=9.0)]
        best = lowest_recorded(rows, 'J')
        self.assertEqual(best['trial_index'], 1)
        self.assertEqual(best['value'], 2.0)
        self.assertIsNone(lowest_recorded(rows, 'does_not_exist'))


class ValidateReportSettingsTests(unittest.TestCase):
    """Regression for Codex's 448 review: validate_report_settings is the
    one shared contract load_calibration_trace_package and backend.
    calibration_trace_catalog both enforce for docx/include_reportfinal,
    so a fix made here cannot silently fail to reach the other caller."""

    def test_defaults_accepted(self):
        validate_report_settings(False, False)  # must not raise

    def test_docx_true_include_reportfinal_false_accepted(self):
        validate_report_settings(True, False)

    def test_docx_true_include_reportfinal_true_accepted(self):
        validate_report_settings(True, True)

    def test_non_bool_docx_refused(self):
        with self.assertRaisesRegex(TraceError, 'docx must be a plain boolean'):
            validate_report_settings('yes', False)

    def test_non_bool_include_reportfinal_refused(self):
        with self.assertRaisesRegex(TraceError, 'include_reportfinal must be a plain boolean'):
            validate_report_settings(True, 1)

    def test_include_reportfinal_true_without_docx_refused(self):
        with self.assertRaisesRegex(TraceError, 'include_reportfinal is true but docx is not'):
            validate_report_settings(False, True)

    def test_calibration_trace_catalog_reuses_this_exact_function(self):
        # Not a second, independently-written copy of the same rule (the
        # drift Codex's 448 review flagged): the catalog module must import
        # and call this identical function object.
        from backend import calibration_trace_catalog
        self.assertIs(calibration_trace_catalog.validate_report_settings, validate_report_settings)


class BuildAndSaveTraceReportTests(unittest.TestCase):

    def test_writes_report_csvs_and_plot_real_package(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            package, written = build_and_save_trace_report(_real_config(), output)
            self.assertEqual(written, output.resolve())
            self.assertTrue((output / 'trace_report.json').is_file())
            self.assertTrue((output / 'trace_overview.png').is_file())
            for name in REQUIRED_FILES:
                self.assertTrue((output / name.replace('.json', '.csv')).is_file(), name)
            reloaded = json.loads((output / 'trace_report.json').read_text())
            self.assertEqual(reloaded['total_trials'], 43)

    def test_refuses_to_overwrite_existing_output(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            build_and_save_trace_report(_real_config(), output)
            with self.assertRaises(FileExistsError):
                build_and_save_trace_report(_real_config(), output)

    def test_refuses_output_overlapping_source(self):
        config = _real_config()
        with self.assertRaises(ValueError):
            build_and_save_trace_report(config, PACKAGE_DIR)

    def test_csv_rows_match_json_for_one_file(self):
        import csv
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            package, _ = build_and_save_trace_report(_real_config(), output)
            with open(output / 'cal12_log.csv', newline='') as handle:
                csv_rows = list(csv.DictReader(handle))
            json_rows = package['files']['cal12_log.json']
            self.assertEqual(len(csv_rows), len(json_rows))
            self.assertEqual(float(csv_rows[0]['J']), json_rows[0]['J'])
            self.assertEqual(csv_rows[0]['source_file'], 'cal12_log.json')

    def test_docx_defaults_off_no_trial_tables_file_written(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            build_and_save_trace_report(_real_config(), output)
            self.assertFalse((output / 'trial_tables.docx').exists())
            self.assertFalse((output / 'score_companion.json').exists())
            self.assertFalse((output / 'score_companion.csv').exists())

    def test_docx_true_writes_the_trial_tables_file(self):
        from docx import Document
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), docx=True)
            build_and_save_trace_report(config, output)
            written = output / 'trial_tables.docx'
            self.assertTrue(written.is_file())
            reopened = Document(str(written))
            self.assertEqual(len(reopened.tables), 3)  # cal12, calfs, calfs2 (default tables)

    def test_docx_true_also_writes_a_matching_score_companion(self):
        # Codex's 448 review: the companion must come from the exact same
        # helper the docx tables use, so it cannot drift from them.
        from validation.calibration_trace_report import build_score_companion_rows
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), docx=True)
            package, _ = build_and_save_trace_report(config, output)
            json_path, csv_path = output / 'score_companion.json', output / 'score_companion.csv'
            self.assertTrue(json_path.is_file())
            self.assertTrue(csv_path.is_file())
            companion = json.loads(json_path.read_text())
            expected = build_score_companion_rows(package)
            self.assertEqual(companion, expected)
            with open(csv_path, newline='') as handle:
                import csv as csv_module
                csv_rows = list(csv_module.DictReader(handle))
            self.assertEqual(len(csv_rows), len(companion))
            self.assertNotIn('denominators', csv_rows[0])  # group-level, JSON only

    def test_docx_true_does_not_alter_raw_J_Jfs_or_trial_history(self):
        # The companion is a read-only derived view: trace_report.json/the 5
        # CSVs must be identical whether or not docx/the companion was
        # requested at all.
        with TemporaryDirectory() as tmp:
            plain_out, docx_out = Path(tmp) / 'plain', Path(tmp) / 'docx'
            build_and_save_trace_report(_real_config(), plain_out)
            build_and_save_trace_report(dict(_real_config(), docx=True), docx_out)
            self.assertEqual((plain_out / 'trace_report.json').read_text(),
                              (docx_out / 'trace_report.json').read_text())
            for name in REQUIRED_FILES:
                csv_name = name.replace('.json', '.csv')
                self.assertEqual((plain_out / csv_name).read_text(), (docx_out / csv_name).read_text())

    def test_companion_validation_failure_leaves_no_output_before_new_output(self):
        # Codex's 448 follow-up review: build_score_companion_rows' own
        # validation must run BEFORE new_output, so a failure there (e.g. an
        # unsupported file, or a zero/non-finite denominator or score) leaves
        # nothing on disk at all -- not trace_report.json/the CSVs/the PNG
        # already written, with only the docx/companion missing.
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), docx=True)
            with mock.patch('validation.calibration_trace_report.build_score_companion_rows',
                             side_effect=TraceError('synthetic failure for this test')):
                with self.assertRaises(TraceError):
                    build_and_save_trace_report(config, output)
            self.assertFalse(output.exists())

    def test_docx_non_bool_is_refused_before_writing_anything(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), docx='true')
            with self.assertRaises(TraceError):
                build_and_save_trace_report(config, output)
            self.assertFalse(output.exists())

    def test_include_reportfinal_defaults_off_three_tables_only(self):
        from docx import Document
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), docx=True)
            build_and_save_trace_report(config, output)
            reopened = Document(str(output / 'trial_tables.docx'))
            self.assertEqual(len(reopened.tables), 3)

    def test_include_reportfinal_true_adds_the_fourth_table(self):
        from docx import Document
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), docx=True, include_reportfinal=True)
            build_and_save_trace_report(config, output)
            reopened = Document(str(output / 'trial_tables.docx'))
            self.assertEqual(len(reopened.tables), 4)

    def test_include_reportfinal_non_bool_is_refused_before_writing_anything(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), docx=True, include_reportfinal='true')
            with self.assertRaises(TraceError):
                build_and_save_trace_report(config, output)
            self.assertFalse(output.exists())

    def test_include_reportfinal_true_with_docx_false_refused_before_output(self):
        # Codex's 448 review: this combination used to be silently accepted here
        # (docx defaulting to False just meant include_reportfinal was quietly
        # ignored) while backend.calibration_trace_catalog already rejected the
        # same combination -- two validation contracts that could drift. Now
        # both call the same validate_report_settings, so this is refused here
        # too, before load_calibration_trace_package does any file I/O, and
        # nothing is written.
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'out'
            config = dict(_real_config(), include_reportfinal=True)
            with self.assertRaisesRegex(TraceError, 'include_reportfinal is true but docx is not'):
                build_and_save_trace_report(config, output)
            self.assertFalse(output.exists())

    def test_missing_python_docx_blocks_only_a_requested_docx_before_output_created(self):
        # Per Codex's 442 review: require_docx() must run before new_output creates
        # anything, so a missing optional python-docx dependency fails cleanly, not
        # partway through (after trace_report.json/the five CSVs/the PNG already
        # exist). Same mock target/rationale as
        # test_a1_archived_workflow.py's test_missing_python_docx_blocks_only_the_
        # requested_report_before_output_created: _DOCX_IMPORT_ERROR is cached once
        # at a1_report_lib's own import, already-successful by the time this test
        # runs, so simulating "docx was missing" means patching that cached
        # sentinel directly.
        with TemporaryDirectory() as tmp:
            with mock.patch('validation.a1_report_lib._DOCX_IMPORT_ERROR', ImportError('no module named docx')):
                default_out = Path(tmp) / 'out_default'
                build_and_save_trace_report(_real_config(), default_out)  # docx not requested
                self.assertTrue((default_out / 'trace_report.json').is_file())
                self.assertFalse((default_out / 'trial_tables.docx').exists())

                docx_out = Path(tmp) / 'out_docx'
                with self.assertRaisesRegex(ValueError, 'python-docx'):
                    build_and_save_trace_report(dict(_real_config(), docx=True), docx_out)
                self.assertFalse(docx_out.exists())  # nothing created on the readiness failure


class MainCliTests(unittest.TestCase):

    def test_cli_end_to_end_real_package(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / 'config.json'
            config_path.write_text(json.dumps(_real_config()))
            output = Path(tmp) / 'cli_out'
            main(['--config', str(config_path), '--output', str(output)])
            self.assertTrue((output / 'trace_report.json').is_file())


if __name__ == '__main__':
    unittest.main()
