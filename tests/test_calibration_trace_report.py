import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from validation.calibration_trace import (CASE_ID, REQUIRED_FILES, TraceError,
    load_calibration_trace_package)
from validation.calibration_trace_report import (TABLE_SUPPORTED_FILES,
    add_trial_table_section, build_trial_tables_report)
from validation.a1_report_lib import Rep, f
from validation.reference_history import sha256

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
PACKAGE_DIR = DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/Calibration_package_final'


def _real_config():
    expected = {name: sha256(PACKAGE_DIR / name) for name in REQUIRED_FILES}
    return dict(case_id=CASE_ID, directory=str(PACKAGE_DIR), expected_sha256=expected)


def _real_package():
    return load_calibration_trace_package(_real_config())


# Independent re-derivation of each supported original script's own row
# formatting (report12.py / reportfs.py), from the raw stored fields --
# not imported from the module under test, so a bug there would not be
# masked by comparing it against itself.
def _expected_cal12_row(l):
    return [f"{l['THS']:.3f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
            f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['rmse_0-216']),
            f(l['bias_0-216'], 2, True), f(l['J'])]


def _expected_calfs_row(l):
    return [f"{l['THS']:.2f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
            f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['fs_rmse_0-216'], 4),
            f(l['fs_min'], 4), f(l['fs_min_err'], 4, True), f(l['Jfs'], 3)]


class SupportedFilesTests(unittest.TestCase):

    def test_exactly_the_two_direct_read_files_are_supported(self):
        self.assertEqual(set(TABLE_SUPPORTED_FILES), {'cal12_log.json', 'calfs_log.json'})

    def test_the_three_bespoke_score_files_are_explicitly_refused(self):
        package = _real_package()
        rep = Rep('t', 's', 'd')
        for name in ('calfs2_log.json', 'calfs3_log.json', 'calfs4_log.json'):
            with self.assertRaises(TraceError) as ctx:
                add_trial_table_section(rep, package, name)
            self.assertIn(name, str(ctx.exception))
            self.assertIn('bespoke', str(ctx.exception))

    def test_an_unknown_file_name_is_also_refused(self):
        package = _real_package()
        rep = Rep('t', 's', 'd')
        with self.assertRaises(TraceError):
            add_trial_table_section(rep, package, 'not_a_real_file.json')

    def test_build_report_refuses_before_writing_anything_if_any_file_unsupported(self):
        package = _real_package()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'out.docx'
            with self.assertRaises(TraceError):
                build_trial_tables_report(package, target, source_files=('calfs2_log.json',))
            self.assertFalse(target.exists())


class Cal12TableTests(unittest.TestCase):

    def setUp(self):
        self.package = _real_package()
        self.rows = self.package['files']['cal12_log.json']
        self.rep = Rep('Archived calibration-trial tables (recorded data only)', 'sub', 'date')
        add_trial_table_section(self.rep, self.package, 'cal12_log.json')
        self.table = self.rep.d.tables[-1]

    def test_row_count_matches_all_19_recorded_trials(self):
        self.assertEqual(len(self.rows), 19)
        self.assertEqual(len(self.table.rows) - 1, 19)

    def test_header_matches_report12_pys_own_columns(self):
        header = [self.table.cell(0, c).text for c in range(8)]
        self.assertEqual(header, ['THS', 'm_w,min (kPa^-1)', 'KS', 'RMSE 0-48 h',
                                   'RMSE 48-216 h', 'RMSE 0-216 h', 'Bias 0-216 h', 'J'])

    def test_every_row_matches_an_independent_recomputation_from_the_real_file(self):
        for i, row in enumerate(self.rows):
            expected = _expected_cal12_row(row)
            actual = [self.table.cell(i + 1, c).text for c in range(8)]
            self.assertEqual(actual, expected, f'trial_index={i}')

    def test_selected_note_names_the_genuine_lowest_J_trial(self):
        best = min(self.rows, key=lambda r: r['J'])
        note_text = self.rep.d.paragraphs[-1].text
        self.assertIn(f'{best["THS"]:.3f}', note_text)
        self.assertIn(f'{best["KS"]:.2f}', note_text)

    def test_no_field_is_recomputed_J_is_the_stored_value(self):
        for row in self.rows:
            self.assertEqual(row['J_formula_difference'], 0.0)


class CalfsTableTests(unittest.TestCase):

    def setUp(self):
        self.package = _real_package()
        self.rows = self.package['files']['calfs_log.json']
        self.rep = Rep('t', 's', 'd')
        add_trial_table_section(self.rep, self.package, 'calfs_log.json')
        self.table = self.rep.d.tables[-1]

    def test_row_count_matches_all_8_recorded_trials(self):
        self.assertEqual(len(self.rows), 8)
        self.assertEqual(len(self.table.rows) - 1, 8)

    def test_header_matches_reportfs_pys_own_columns(self):
        header = [self.table.cell(0, c).text for c in range(9)]
        self.assertEqual(header, ['THS', 'm_w,min (kPa^-1)', 'KS', 'p RMSE 0-48 h',
                                   'p RMSE 48-216 h', 'FS RMSE 0-216 h', 'min FS',
                                   'min FS - GS', 'J_FS'])

    def test_every_row_matches_an_independent_recomputation_from_the_real_file(self):
        for i, row in enumerate(self.rows):
            expected = _expected_calfs_row(row)
            actual = [self.table.cell(i + 1, c).text for c in range(9)]
            self.assertEqual(actual, expected, f'trial_index={i}')

    def test_j_fs_column_is_the_stored_Jfs_not_a_recomputed_value(self):
        # reportfs2.py/reportfinal.py recompute their own J; this table must not.
        for i, row in enumerate(self.rows):
            cell = self.table.cell(i + 1, 8).text
            self.assertEqual(cell, f(row['Jfs'], 3))


class CombinedReportTests(unittest.TestCase):

    def test_saves_both_tables_and_reopens_with_matching_row_counts(self):
        package = _real_package()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'trial_tables.docx'
            returned = build_trial_tables_report(package, target)
            self.assertEqual(returned, target)
            self.assertTrue(target.is_file())
            reopened = Document(str(target))
            self.assertEqual(len(reopened.tables), 2)
            self.assertEqual(len(reopened.tables[0].rows) - 1, 19)  # cal12
            self.assertEqual(len(reopened.tables[1].rows) - 1, 8)   # calfs

    def test_source_files_argument_can_select_just_one_table(self):
        package = _real_package()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'one.docx'
            build_trial_tables_report(package, target, source_files=('calfs_log.json',))
            reopened = Document(str(target))
            self.assertEqual(len(reopened.tables), 1)
            self.assertEqual(len(reopened.tables[0].rows) - 1, 8)

    def test_document_text_states_this_is_not_the_original_reports(self):
        package = _real_package()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'trial_tables.docx'
            build_trial_tables_report(package, target)
            reopened = Document(str(target))
            full_text = '\n'.join(p.text for p in reopened.paragraphs)
            self.assertIn('not', full_text.lower())
            self.assertIn('recorded', full_text.lower())


if __name__ == '__main__':
    unittest.main()
