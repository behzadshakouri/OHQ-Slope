import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from validation.calibration_trace import (CASE_ID, REQUIRED_FILES, TraceError,
    load_calibration_trace_package)
from validation.calibration_trace_report import (TABLE_SUPPORTED_FILES,
    add_trial_table_section, add_reportfinal_table_section, build_trial_tables_report)
from validation.a1_report_lib import Rep, f
from validation.reference_history import sha256

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
PACKAGE_DIR = DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/Calibration_package_final'


def _real_config():
    expected = {name: sha256(PACKAGE_DIR / name) for name in REQUIRED_FILES}
    return dict(case_id=CASE_ID, directory=str(PACKAGE_DIR), expected_sha256=expected)


def _real_package():
    return load_calibration_trace_package(_real_config())


def _norm(s):
    # Unicode minus (U+2212) / en-dash (U+2013) vs plain hyphen: typography only.
    return s.replace('\u2212', '-').replace('\u2013', '-')


def _assert_table_matches_real_docx(test, mine, real_table):
    test.assertEqual(len(mine.rows), len(real_table.rows))
    test.assertEqual(len(mine.columns), len(real_table.columns))
    for r in range(len(mine.rows)):
        for c in range(len(mine.columns)):
            test.assertEqual(_norm(mine.cell(r, c).text), _norm(real_table.cell(r, c).text),
                              f'row={r} col={c}')


# Independent re-derivation of each supported original script's own row
# formatting / scoring, from the raw stored fields -- not imported from
# the module under test, so a bug there would not be masked by comparing
# it against itself.
def _expected_cal12_row(l):
    return [f"{l['THS']:.3f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
            f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['rmse_0-216']),
            f(l['bias_0-216'], 2, True), f(l['J'])]


def _expected_calfs_row(l):
    return [f"{l['THS']:.2f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
            f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['fs_rmse_0-216'], 4),
            f(l['fs_min'], 4), f(l['fs_min_err'], 4, True), f(l['Jfs'], 3)]


def _reportfs2_independent_scores(rows):
    keys = ('rmse_0-48', 'rmse_48-216', 'fs_rmse_0-216')
    mn = {k: min(r[k] for r in rows) for k in keys}
    m1 = min(abs(r['fs_min_err']) for r in rows) + 1e-3
    m2 = min(abs(r['fs_max_post_err']) for r in rows) + 1e-3
    return [sum([r[k] / mn[k] for k in keys]
                 + [(abs(r['fs_min_err']) + 1e-3) / m1,
                    (abs(r['fs_max_post_err']) + 1e-3) / m2]) / 5.0
            for r in rows]


def _expected_calfs2_row(l, score):
    return [f"{l['THS']:.2f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
            f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['fs_rmse_0-216'], 4),
            f(l['fs_min'], 4), f(l['fs_min_err'], 4, True),
            f(l['fs_max_post'], 4), f(l['fs_max_post_err'], 4, True), f(score, 2)]


def _reportfinal_independent_rows(package):
    l4 = package['files']['calfs4_log.json']
    l3 = package['files']['calfs3_log.json']
    l2 = package['files']['calfs2_log.json']
    rows = (list(l4)
            + [r for r in l3 if abs(r['THS'] - 1) < 1e-9 and r['KS'] in (1.4, 1.8)]
            + [r for r in l2 if abs(r['THS'] - 1) < 1e-9 and abs(r['KS'] - 1.6) < 1e-9
               and abs(r['MW'] - 1e-3) < 1e-12])
    return sorted(rows, key=lambda r: r['KS'])


def _reportfinal_independent_scores(rows):
    keys = ('rmse_0-48', 'rmse_48-216', 'fs_rmse_0-216')
    fs_max_post_err = [r['fs_max_post'] - r['fs_max_post_gs'] for r in rows]
    mn = {k: min(r[k] for r in rows) for k in keys}
    m1 = min(abs(r['fs_min_err']) for r in rows) + 1e-3
    m2 = min(abs(e) for e in fs_max_post_err) + 1e-3
    return [sum([r[k] / mn[k] for k in keys]
                 + [(abs(r['fs_min_err']) + 1e-3) / m1,
                    (abs(fs_max_post_err[i]) + 1e-3) / m2]) / 5.0
            for i, r in enumerate(rows)], fs_max_post_err


def _expected_reportfinal_row(l, err, score):
    return [f"{l['KS']:.1f}", f(l['rmse_0-48']), f(l['rmse_48-216']),
            f(l['fs_rmse_0-216'], 4), f(l['fs_min'], 4), f(l['fs_min_err'], 4, True),
            f(l['fs_max_post'], 4), f(err, 4, True), f(score, 2)]


class SupportedFilesTests(unittest.TestCase):

    def test_exactly_the_three_single_file_tables_are_supported(self):
        self.assertEqual(set(TABLE_SUPPORTED_FILES),
                          {'cal12_log.json', 'calfs_log.json', 'calfs2_log.json'})

    def test_calfs3_and_calfs4_are_refused_as_standalone_sections(self):
        # Only reachable as part of reportfinal.py's own curated subset
        # (add_reportfinal_table_section), never as their own table.
        package = _real_package()
        rep = Rep('t', 's', 'd')
        for name in ('calfs3_log.json', 'calfs4_log.json'):
            with self.assertRaises(TraceError) as ctx:
                add_trial_table_section(rep, package, name)
            self.assertIn(name, str(ctx.exception))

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
                build_trial_tables_report(package, target, source_files=('calfs3_log.json',))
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
        self.assertEqual(header, ['THS', 'mw,min (kPa-1)', 'KS', 'RMSE 0-48 h',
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

    def test_matches_the_real_delivered_docx_exactly(self):
        real = Document(str(PACKAGE_DIR / 'Calibration_12_points_report.docx'))
        _assert_table_matches_real_docx(self, self.table, real.tables[0])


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
        self.assertEqual(header, ['THS', 'mw,min (kPa-1)', 'KS', 'p RMSE 0-48 h',
                                   'p RMSE 48-216 h', 'FS RMSE 0-216 h', 'min FS',
                                   'min FS - GS', 'JFS'])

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

    def test_matches_the_real_delivered_docx_exactly(self):
        real = Document(str(PACKAGE_DIR / 'Calibration_pressure_and_FS_report.docx'))
        _assert_table_matches_real_docx(self, self.table, real.tables[0])


class Calfs2TableTests(unittest.TestCase):
    """reportfs2.py's own bespoke, single-file 5-term score -- re-derived
    from its source, independently recomputed here, and (separately)
    checked byte-exact against the real delivered docx."""

    def setUp(self):
        self.package = _real_package()
        self.rows = self.package['files']['calfs2_log.json']
        self.rep = Rep('t', 's', 'd')
        add_trial_table_section(self.rep, self.package, 'calfs2_log.json')
        self.table = self.rep.d.tables[-1]

    def test_row_count_matches_all_7_recorded_trials(self):
        self.assertEqual(len(self.rows), 7)
        self.assertEqual(len(self.table.rows) - 1, 7)

    def test_header_names_this_as_reportfs2_pys_own_J_not_the_log_J(self):
        header = [self.table.cell(0, c).text for c in range(11)]
        self.assertEqual(header[-1], 'J')
        self.assertIn('FSmin', header)
        self.assertIn('FSmax,post', header)

    def test_every_row_matches_an_independent_recomputation_of_the_bespoke_score(self):
        scores = _reportfs2_independent_scores(self.rows)
        for i, (row, score) in enumerate(zip(self.rows, scores)):
            expected = _expected_calfs2_row(row, score)
            actual = [self.table.cell(i + 1, c).text for c in range(11)]
            self.assertEqual(actual, expected, f'trial_index={i}')

    def test_j_column_is_not_the_logs_own_stored_J(self):
        # calfs2_log.json's own rows already carry a (different, pressure-only) stored J.
        scores = _reportfs2_independent_scores(self.rows)
        for i, (row, score) in enumerate(zip(self.rows, scores)):
            cell = self.table.cell(i + 1, 10).text
            if abs(row['J'] - score) > 0.005:
                self.assertNotEqual(cell, f(row['J']))

    def test_selected_note_names_the_bespoke_lowest_row_not_the_logs_own_best(self):
        scores = _reportfs2_independent_scores(self.rows)
        best = self.rows[min(range(len(self.rows)), key=lambda i: scores[i])]
        note_text = self.rep.d.paragraphs[-1].text
        self.assertIn(f'{best["THS"]:.3f}', note_text)
        self.assertIn(f'{best["KS"]:.2f}', note_text)

    def test_matches_the_real_delivered_docx_exactly(self):
        real = Document(str(PACKAGE_DIR / 'Calibration_FS_min_max_report.docx'))
        _assert_table_matches_real_docx(self, self.table, real.tables[0])


class ReportfinalTableTests(unittest.TestCase):
    """reportfinal.py's own hand-curated cross-file subset (calfs4 whole +
    filtered calfs3/calfs2 rows) and its own bespoke score over that
    subset -- re-derived from its source, independently recomputed here,
    and (separately) checked byte-exact against the real delivered docx."""

    def setUp(self):
        self.package = _real_package()
        self.rows = _reportfinal_independent_rows(self.package)
        self.rep = Rep('t', 's', 'd')
        add_reportfinal_table_section(self.rep, self.package)
        self.table = self.rep.d.tables[-1]

    def test_combines_exactly_7_rows_from_three_files(self):
        self.assertEqual(len(self.rows), 7)
        self.assertEqual([r['KS'] for r in self.rows], [1.0, 1.1, 1.2, 1.3, 1.4, 1.6, 1.8])
        self.assertEqual(len(self.table.rows) - 1, 7)

    def test_every_row_matches_an_independent_recomputation_of_rows_and_score(self):
        scores, errs = _reportfinal_independent_scores(self.rows)
        for i, (row, err, score) in enumerate(zip(self.rows, errs, scores)):
            expected = _expected_reportfinal_row(row, err, score)
            actual = [self.table.cell(i + 1, c).text for c in range(9)]
            self.assertEqual(actual, expected, f'row_index={i}')

    def test_selected_note_names_KS_1_3_the_real_reports_own_pick(self):
        note_text = self.rep.d.paragraphs[-1].text
        self.assertIn('1.3', note_text)

    def test_missing_required_file_is_refused(self):
        package = dict(self.package)
        package['files'] = dict(self.package['files'])
        del package['files']['calfs3_log.json']
        rep = Rep('t', 's', 'd')
        with self.assertRaises(TraceError):
            add_reportfinal_table_section(rep, package)

    def test_matches_the_real_delivered_docx_exactly(self):
        real = Document(str(PACKAGE_DIR / 'Final_Calibration_Report_THS1.docx'))
        _assert_table_matches_real_docx(self, self.table, real.tables[0])


class CombinedReportTests(unittest.TestCase):

    def test_default_saves_all_three_single_file_tables(self):
        package = _real_package()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'trial_tables.docx'
            returned = build_trial_tables_report(package, target)
            self.assertEqual(returned, target)
            self.assertTrue(target.is_file())
            reopened = Document(str(target))
            self.assertEqual(len(reopened.tables), 3)
            self.assertEqual(len(reopened.tables[0].rows) - 1, 19)  # cal12
            self.assertEqual(len(reopened.tables[1].rows) - 1, 8)   # calfs
            self.assertEqual(len(reopened.tables[2].rows) - 1, 7)   # calfs2

    def test_include_reportfinal_adds_a_fourth_table(self):
        package = _real_package()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'trial_tables.docx'
            build_trial_tables_report(package, target, include_reportfinal=True)
            reopened = Document(str(target))
            self.assertEqual(len(reopened.tables), 4)
            self.assertEqual(len(reopened.tables[3].rows) - 1, 7)   # reportfinal's curated subset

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

    def test_refuses_to_overwrite_an_existing_file(self):
        # Per Codex's 442 review: this is a public function, callable on its own,
        # not only via build_and_save_trace_report's already-guarded fresh output
        # directory -- so it needs its own no-overwrite check.
        package = _real_package()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'trial_tables.docx'
            build_trial_tables_report(package, target)
            self.assertTrue(target.is_file())
            with self.assertRaisesRegex(TraceError, 'overwrite'):
                build_trial_tables_report(package, target)

    def test_refuses_output_overlapping_the_source_directory(self):
        # The real delivered package directory must never be written to -- the
        # disjoint-tree check itself is a pure path comparison (no filesystem
        # write) before any output is attempted, so this cannot touch it even on
        # failure; the final assertFalse is a defense-in-depth confirmation, not
        # the primary guard.
        package = _real_package()
        target = PACKAGE_DIR / 'trial_tables_must_never_be_written.docx'
        with self.assertRaisesRegex(TraceError, 'disjoint'):
            build_trial_tables_report(package, target)
        self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
