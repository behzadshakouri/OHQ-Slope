"""Tests for a1_report_lib.Rep (the docx formatting helper) and the
narrative-report sections built on it so far (a1_narrative_report's
write_abstract / write_introduction / write_reference_data_section /
write_numerical_model_section). See validation/a1_narrative_report.py's
own module docstring for what is and is not in scope this tick.
"""
import copy
import math
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from docx import Document

from validation.a1_fs_protocol import (FS_FAILURE_TIME_H, PAPER_ANALYTICAL_AFTER_H,
                                         PAPER_ANALYTICAL_THROUGH_H, fs_period_statistics,
                                         source_fs_protocol)
from validation.a1_hydrology_protocol import (CAL_HELD_OUT_VARIANT, FIT_VARIANT, SENSORS,
                                                pooled_rmse_statistics, sensor_period_statistics,
                                                source_hydrology_protocol)
from validation.a1_narrative_report import (CALIBRATED_PARAMETERS, CASE, KEYWORDS,
                                             MASS_BALANCE_ERROR, REFERENCES, SENSOR_COORDINATES_M,
                                             SENSOR_POSITION_NOTES, SUBTITLE, TITLE, _history_identity,
                                             _REFERENCE_RUN_HISTORY_IDENTITY, _require_reference_run_identity,
                                             build_report, write_abstract, write_characteristic_times_section,
                                             write_conclusions_section, write_data_availability_section,
                                             write_discussion_section, write_factor_of_safety_section,
                                             write_introduction, write_numerical_model_section,
                                             write_paper_comparison_section, write_reference_data_section,
                                             write_references_section, write_results_pressure_fit_section,
                                             write_scientific_summary_frontmatter,
                                             write_statistical_diagnostics_section,
                                             write_statistical_framework_section)
from validation.a1_report_lib import Rep, f
from validation.reference_history import read_history

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
DELIVERED_REPORT_TEXT = DROPBOX_ROOT / 'Milad_delivery_2026-12-20/review_text/Final_Report_1_Verification_Test_A1.txt'
A1_VALIDATED_CODE = (DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/A1_validated_code/'
                     'A1_validated_code')
ANALYTICAL_CSV_PATH = A1_VALIDATED_CODE / 'Fig15_A1_analytical.csv'


def _all_text(document):
    return '\n'.join(p.text for p in document.paragraphs)


def _build_abstract_document(rows):
    """write_abstract alone, saved and reopened -- the real docx round
    trip, not just the raw in-memory text, exactly like
    FullDocumentAssemblyTests already does for the no-data sections."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_abstract(rep, rows)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'abstract_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_numerical_model_document(rows, parameters=None, mass_balance_error=None):
    """write_numerical_model_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_numerical_model_section(rep, rows, parameters=parameters, mass_balance_error=mass_balance_error)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'section3_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_pressure_fit_document(rows, by_sensor=None):
    """write_results_pressure_fit_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    with TemporaryDirectory() as tmp:
        write_results_pressure_fit_section(rep, rows, Path(tmp) / 'figs', by_sensor=by_sensor)
        path = Path(tmp) / 'section5_1_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_characteristic_times_document(rows, by_sensor=None, **kwargs):
    """write_characteristic_times_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_characteristic_times_section(rep, rows, by_sensor=by_sensor, **kwargs)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'section5_2_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_statistical_diagnostics_document(rows, protocol=None):
    """write_statistical_diagnostics_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    with TemporaryDirectory() as tmp:
        write_statistical_diagnostics_section(rep, rows, Path(tmp) / 'figs', protocol=protocol)
        path = Path(tmp) / 'section5_3_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_factor_of_safety_document(rows, fs_protocol=None, analytical_csv=None,
                                       analytical_csv_expected_sha256=None):
    """write_factor_of_safety_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    with TemporaryDirectory() as tmp:
        write_factor_of_safety_section(rep, rows, Path(tmp) / 'figs', fs_protocol=fs_protocol,
                                         analytical_csv=analytical_csv,
                                         analytical_csv_expected_sha256=analytical_csv_expected_sha256)
        path = Path(tmp) / 'section5_4_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_paper_comparison_document(rows, by_sensor=None, fs_protocol=None):
    """write_paper_comparison_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_paper_comparison_section(rep, rows, by_sensor=by_sensor, fs_protocol=fs_protocol)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'section5_5_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_discussion_document(rows, pooled=None, fs_protocol=None):
    """write_discussion_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_discussion_section(rep, rows, pooled=pooled, fs_protocol=fs_protocol)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'section6_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_conclusions_document(rows, by_sensor=None, pooled=None, fs_protocol=None):
    """write_conclusions_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_conclusions_section(rep, rows, by_sensor=by_sensor, pooled=pooled, fs_protocol=fs_protocol)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'section7_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_data_availability_document():
    """write_data_availability_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_data_availability_section(rep)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'data_availability_only.docx'
        rep.save(path)
        return Document(str(path))


def _build_references_document():
    """write_references_section alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_references_section(rep)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'references_only.docx'
        rep.save(path)
        return Document(str(path))


def _synthetic_scientific_summary(overall_pass, evaluated=12, expected=12, failing=(), gaps=(),
                                    pa_enabled=False, pa_passed=None):
    """A minimal synthetic scientific_summary -- only the fields
    write_scientific_summary_frontmatter actually reads -- so these
    tests exercise every PASS/FAIL/INCOMPLETE/gap/supplement
    combination directly, without needing a real archived workflow run
    for each one."""
    return dict(overall_pass_including_enabled_supplement=overall_pass,
                criteria_evaluated_count=evaluated, expected_criteria_count=expected,
                known_failing_source_criteria=list(failing), coverage_gaps=list(gaps),
                paper_analytical_0_26=dict(enabled=pa_enabled, passed=pa_passed))


def _build_frontmatter_document(scientific_summary):
    """write_scientific_summary_frontmatter alone, saved and reopened."""
    rep = Rep(TITLE, SUBTITLE, '30 December 2026')
    write_scientific_summary_frontmatter(rep, scientific_summary)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'frontmatter_only.docx'
        rep.save(path)
        return Document(str(path))


class FormatterTests(unittest.TestCase):

    def test_none_and_nan_are_an_en_dash(self):
        self.assertEqual(f(None), '\u2013')
        self.assertEqual(f(float('nan')), '\u2013')

    def test_negative_uses_the_minus_sign_not_a_hyphen(self):
        self.assertEqual(f(-1.5, 1), '\u22121.5')
        self.assertNotIn('-', f(-1.5, 1))

    def test_sign_flag_adds_explicit_plus(self):
        self.assertEqual(f(2.0, 1, sign=True), '+2.0')
        self.assertEqual(f(-2.0, 1, sign=True), '\u22122.0')

    def test_decimals_argument_is_honoured(self):
        self.assertEqual(f(1.23456, 3), '1.235')
        self.assertEqual(f(1.0, 0), '1')


class RepMarkupTests(unittest.TestCase):

    def setUp(self):
        self.rep = Rep('T', 'S', 'D')

    def _last_paragraph_runs(self):
        return self.rep.d.paragraphs[-1].runs

    def test_bold_markup(self):
        self.rep.p('plain **bold** plain')
        runs = self._last_paragraph_runs()
        self.assertEqual([r.text for r in runs], ['plain ', 'bold', ' plain'])
        self.assertFalse(runs[0].bold)
        self.assertTrue(runs[1].bold)
        self.assertFalse(runs[2].bold)

    def test_italic_markup(self):
        self.rep.p('a //fit// b')
        runs = self._last_paragraph_runs()
        self.assertEqual([r.text for r in runs], ['a ', 'fit', ' b'])
        self.assertTrue(runs[1].italic)

    def test_subscript_and_superscript_markup(self):
        self.rep.p('K~s~ and x^2^')
        runs = self._last_paragraph_runs()
        self.assertEqual([r.text for r in runs], ['K', 's', ' and x', '2'])
        self.assertTrue(runs[1].font.subscript)
        self.assertTrue(runs[3].font.superscript)

    def test_plain_text_has_no_markup_runs(self):
        self.rep.p('nothing special here')
        runs = self._last_paragraph_runs()
        self.assertEqual(len(runs), 1)
        self.assertFalse(runs[0].bold or runs[0].italic)


class RepStructureTests(unittest.TestCase):

    def setUp(self):
        self.rep = Rep('My title', 'My subtitle', '1 January 2027')

    def test_title_block(self):
        texts = [p.text for p in self.rep.d.paragraphs[:3]]
        self.assertEqual(texts, ['My title', 'My subtitle', '1 January 2027'])

    def test_headings_use_the_right_style(self):
        self.rep.h1('Section one')
        self.rep.h2('Subsection')
        self.assertEqual(self.rep.d.paragraphs[-2].style.name, 'Heading 1')
        self.assertEqual(self.rep.d.paragraphs[-2].text, 'Section one')
        self.assertEqual(self.rep.d.paragraphs[-1].style.name, 'Heading 2')

    def test_table_returns_an_incrementing_number_and_right_shape(self):
        first = self.rep.table(['A', 'B'], [['1', '2'], ['3', '4']], 'caption one')
        second = self.rep.table(['A'], [['x']], 'caption two')
        self.assertEqual((first, second), (1, 2))
        tables = self.rep.d.tables
        self.assertEqual(len(tables), 2)
        self.assertEqual((len(tables[0].rows), len(tables[0].columns)), (3, 2))
        self.assertEqual(tables[0].cell(1, 0).text, '1')
        self.assertEqual(tables[0].cell(2, 1).text, '4')

    def test_table_header_cells_are_bold(self):
        self.rep.table(['Head'], [['v']], 'caption')
        header_cell = self.rep.d.tables[-1].cell(0, 0)
        self.assertTrue(all(r.bold for r in header_cell.paragraphs[0].runs))

    def test_bullets_use_list_bullet_style(self):
        self.rep.bullets(['first point', 'second point'])
        bullet_paragraphs = [p for p in self.rep.d.paragraphs if p.style.name == 'List Bullet']
        self.assertEqual([p.text for p in bullet_paragraphs], ['first point', 'second point'])

    def test_abstract_and_keywords(self):
        self.rep.abstract('some abstract text', 'kw1; kw2')
        texts = [p.text for p in self.rep.d.paragraphs[-2:]]
        self.assertEqual(texts[0], 'Abstract. some abstract text')
        self.assertEqual(texts[1], 'Keywords: kw1; kw2')

    def test_refs_adds_a_references_heading_and_one_paragraph_per_item(self):
        self.rep.refs(['Ref one.', 'Ref two.'])
        self.assertEqual(self.rep.d.paragraphs[-3].text, 'References')
        self.assertEqual(self.rep.d.paragraphs[-3].style.name, 'Heading 1')
        self.assertEqual([p.text for p in self.rep.d.paragraphs[-2:]], ['Ref one.', 'Ref two.'])

    def test_eq_with_number_appends_a_tab_and_the_number(self):
        self.rep.eq('a = b', 1)
        self.assertTrue(self.rep.d.paragraphs[-1].text.endswith('\t(1)'))

    def test_page_break_does_not_raise(self):
        self.rep.page_break()

    def test_fig_embeds_a_real_image_and_numbers_captions(self):
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'tiny.png'
            fig, ax = plt.subplots(figsize=(1, 1))
            ax.plot([0, 1], [0, 1])
            fig.savefig(path)
            plt.close(fig)
            first = self.rep.fig(path, 'first figure')
            second = self.rep.fig(path, 'second figure')
        self.assertEqual((first, second), (1, 2))
        captions = [p.text for p in self.rep.d.paragraphs if p.text.startswith('Figure ')]
        self.assertEqual(captions, ['Figure 1. first figure', 'Figure 2. second figure'])
        self.assertEqual(len(self.rep.d.inline_shapes), 2)


class RepSaveRoundTripTests(unittest.TestCase):

    def test_saved_document_reopens_with_the_same_text(self):
        rep = Rep('Round trip title', 'Round trip subtitle', '1 January 2027')
        rep.h1('A heading')
        rep.p('Some **bold** prose.')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'out.docx'
            rep.save(path)
            self.assertTrue(path.is_file())
            reopened = Document(str(path))
        text = _all_text(reopened)
        self.assertIn('Round trip title', text)
        self.assertIn('A heading', text)
        self.assertIn('Some bold prose.', text)

    def test_save_accepts_a_path_object_not_just_a_string(self):
        rep = Rep('T', 'S', 'D')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sub' / 'out.docx'
            path.parent.mkdir()
            rep.save(path)
            self.assertTrue(path.is_file())


class IntroductionSectionTests(unittest.TestCase):

    def setUp(self):
        self.rep = Rep(TITLE, SUBTITLE, '1 January 2027')
        write_introduction(self.rep)
        self.text = _all_text(self.rep.d)

    def test_heading_present(self):
        self.assertIn('1. Introduction and objective', self.text)

    def test_case_is_named_and_is_the_rainfall_only_test(self):
        self.assertIn('centrifuge test A1 reported by Xu, Ueda and Uzuoka (2022)', self.text)
        self.assertIn('Test A1 is the rainfall-only test', self.text)

    def test_fit_and_hold_out_definitions_present(self):
        self.assertIn('fit', self.text)
        self.assertIn('hold-out', self.text)
        self.assertIn('calibrated on the entire 0\u201326 h record', self.text)
        self.assertIn('calibrated on 0\u201320 h', self.text)

    def test_provenance_sentence_names_this_projects_own_modules_not_validate_py(self):
        self.assertIn('a1_hydrology_protocol.py', self.text)
        self.assertIn('a1_fs_protocol.py', self.text)
        self.assertNotIn('(validate.py)', self.text)

    def test_distinguishes_recomputed_statistics_from_reference_metadata(self):
        """Per Codex's 17:15 review (the sibling instance of the fix
        named for DATA_AVAILABILITY_TEXT): must not claim ALL figures
        were "generated by" this package -- calibrated parameters and
        source-paper quantities are reference metadata of the archived
        case, reproduced rather than newly derived."""
        self.assertIn('reference metadata', self.text)
        self.assertNotIn('All figures and tables are generated', self.text)

    def test_workbook_is_described_as_optional_not_unconditional(self):
        """Same reasoning as the data-availability section: xlsx is an
        independent flag from docx, so this must not assert the
        workbook is present in THIS report."""
        self.assertIn('can optionally also export', self.text)
        self.assertNotIn('numerical values are provided in the native-chart Excel workbook produced', self.text)

    def test_only_one_section_1_heading(self):
        headings = [p for p in self.rep.d.paragraphs if p.style.name == 'Heading 1']
        self.assertEqual(len(headings), 1)


class ReferenceDataSectionTests(unittest.TestCase):

    def setUp(self):
        self.rep = Rep(TITLE, SUBTITLE, '1 January 2027')
        write_reference_data_section(self.rep)
        self.text = _all_text(self.rep.d)

    def test_headings_present(self):
        self.assertIn('2. Reference experiment and data', self.text)
        self.assertIn('2.1 Test configuration', self.text)
        self.assertIn('2.2 Digitised data', self.text)

    def test_default_failure_time_is_the_shared_validated_constant(self):
        self.assertEqual(FS_FAILURE_TIME_H, 23.1)
        self.assertIn('Slope failure was observed at 23.1 h', self.text)

    def test_custom_failure_time_is_actually_used_not_ignored(self):
        rep = Rep(TITLE, SUBTITLE, 'D')
        write_reference_data_section(rep, failure_time_h=12.0)
        self.assertIn('Slope failure was observed at 12.0 h', _all_text(rep.d))

    def test_p1_faulty_note_present(self):
        self.assertIn('P1 was faulty in test A1 and is absent from that test', self.text)

    def test_sensor_table_has_exactly_the_project_sensors_in_order(self):
        table = self.rep.d.tables[-1]
        self.assertEqual(len(table.rows), 1 + len(SENSORS))
        self.assertEqual([table.cell(i + 1, 0).text for i in range(len(SENSORS))], list(SENSORS))

    def test_sensor_table_coordinates_match_the_cited_source_exactly(self):
        table = self.rep.d.tables[-1]
        for i, sensor in enumerate(SENSORS):
            x, y = SENSOR_COORDINATES_M[sensor]
            self.assertEqual(table.cell(i + 1, 1).text, f'{x:.2f}')
            self.assertEqual(table.cell(i + 1, 2).text, f'{y:.2f}')
            self.assertEqual(table.cell(i + 1, 3).text, SENSOR_POSITION_NOTES[sensor])

    def test_sensors_argument_is_actually_used_not_ignored(self):
        rep = Rep(TITLE, SUBTITLE, 'D')
        write_reference_data_section(rep, sensors=['P4'])
        table = rep.d.tables[-1]
        self.assertEqual(len(table.rows), 2)
        self.assertEqual(table.cell(1, 0).text, 'P4')

    def test_every_project_sensor_has_a_coordinate_and_a_position_note(self):
        self.assertEqual(set(SENSOR_COORDINATES_M), set(SENSORS))
        self.assertEqual(set(SENSOR_POSITION_NOTES), set(SENSORS))

    def test_coordinates_are_finite_and_within_the_published_domain(self):
        # Domain per Section 3.1's own prose: toe at x=0, flat crest to
        # x=16.9 m, shoulder at (7.0, 5.7) m -- a loose sanity bound, not
        # a re-digitisation.
        for x, y in SENSOR_COORDINATES_M.values():
            self.assertTrue(math.isfinite(x) and math.isfinite(y))
            self.assertTrue(0.0 <= x <= 16.9)
            self.assertTrue(0.0 <= y <= 5.7)


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class AbstractSectionTests(unittest.TestCase):
    """write_abstract against the real archive -- checked against the
    delivered report's own Abstract paragraph (not merely against this
    project's own numbers restated), via the real saved/reopened docx."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _abstract_paragraph_text(self, rows=None):
        document = _build_abstract_document(self.rows if rows is None else rows)
        return next(p.text for p in document.paragraphs if p.text.startswith('Abstract. '))

    def test_matches_the_delivered_reports_own_abstract_paragraph_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        delivered_line = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()[3].strip()
        self.assertTrue(delivered_line.startswith('Abstract. '))
        self.assertEqual(self._abstract_paragraph_text(), delivered_line)

    def test_states_every_headline_number_the_delivered_abstract_gives(self):
        text = self._abstract_paragraph_text()
        for expected_number in ('0.88 kPa', '0.87', '0.88', '0.97', '11.0', '11.9', '5.5', '1.1 kPa',
                                 '23.0 %', '7.8 %', '0.042', '2.74 kPa', '18.9 %'):
            self.assertIn(expected_number, text)

    def test_keywords_paragraph_matches_the_delivered_reports_own_list(self):
        document = _build_abstract_document(self.rows)
        keywords_text = next(p.text for p in document.paragraphs if p.text.startswith('Keywords: '))
        self.assertEqual(keywords_text, 'Keywords: ' + KEYWORDS)

    def test_the_abstract_label_run_is_bold_in_the_saved_document(self):
        document = _build_abstract_document(self.rows)
        abstract_paragraph = next(p for p in document.paragraphs if p.text.startswith('Abstract. '))
        self.assertTrue(abstract_paragraph.runs[0].bold)
        self.assertEqual(abstract_paragraph.runs[0].text, 'Abstract. ')

    def test_a_mutated_sensor_value_changes_the_abstract_text(self):
        """Non-tautological: perturbing the real archive's own P3 model
        series must change the rendered text, confirming every number is
        read from history_rows, not accidentally hardcoded. Shifts
        'full_raw' and then re-derives 'full' as its positive part (never
        shifting 'full' independently), since sensor_period_statistics
        itself requires 'full' == max('full_raw', 0) pointwise and would
        otherwise reject this fixture outright rather than score it."""
        original = self._abstract_paragraph_text()
        mutated_rows = [dict(r) for r in self.rows]
        shifted_raw_by_time = {}
        for r in mutated_rows:
            if r['location_id'] == 'P3' and r['variant'] == 'full_raw':
                r['value'] = r['value'] + 3.0
                shifted_raw_by_time[r['time_h']] = r['value']
        for r in mutated_rows:
            if r['location_id'] == 'P3' and r['variant'] == 'full' and r['time_h'] in shifted_raw_by_time:
                r['value'] = max(shifted_raw_by_time[r['time_h']], 0.0)
        mutated = self._abstract_paragraph_text(rows=mutated_rows)
        self.assertNotEqual(original, mutated)


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class NumericalModelSectionTests(unittest.TestCase):
    """write_numerical_model_section (Section 3) against the real
    archive -- checked against the delivered report's own Section 3
    text and Table 2, not merely against this project's own numbers
    restated."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _paragraphs(self, rows=None, parameters=None, mass_balance_error=None):
        document = _build_numerical_model_document(self.rows if rows is None else rows,
                                                     parameters=parameters,
                                                     mass_balance_error=mass_balance_error)
        return [p.text for p in document.paragraphs if p.text.strip()]

    def _delivered_line(self, index):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        return DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()[index].strip()

    def test_matches_the_delivered_reports_own_section_3_1_prose_exactly(self):
        paragraphs = self._paragraphs()
        # Title paragraphs (title/subtitle/date) come first; section text follows.
        body = paragraphs[3:]
        self.assertEqual(body[0], '3. Numerical model and calibration')
        self.assertEqual(body[1], '3.1 Governing equations and discretisation')
        self.assertEqual(body[2], self._delivered_line(16))
        self.assertEqual(body[3], self._delivered_line(17))
        self.assertEqual(body[4], self._delivered_line(18))
        self.assertEqual(body[5], self._delivered_line(19))

    def test_matches_the_delivered_reports_own_section_3_2_prose_exactly(self):
        body = self._paragraphs()[3:]
        self.assertEqual(body[6], '3.2 Factor of safety and seismic module')
        self.assertEqual(body[7], self._delivered_line(21))

    def test_matches_the_delivered_reports_own_closing_cmaes_paragraph_exactly(self):
        body = self._paragraphs()[3:]
        self.assertEqual(body[8], '3.3 Calibrated parameters')
        self.assertEqual(body[10], self._delivered_line(24))

    def test_matches_the_delivered_reports_own_table_2_exactly(self):
        document = _build_numerical_model_document(self.rows)
        table = document.tables[0]
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        self.assertEqual(rows, [
            ['Parameter', 'Fit (calibrated 0\u201326 h)', 'Hold-out calibration (0\u201320 h)'],
            ['Saturated conductivity Ks (mm/h)', '50.0', '23.5'],
            ['Anisotropy Ka = Kx/Ky', '3.89', '3.02'],
            ['Effective porosity', '0.443', '0.388'],
            ['Initial suction \u03c80 (kPa)', '17.9', '18.0'],
            ['K multipliers of horizontal layers (y < 2.5, 2.5\u20133.9, 3.9\u20135.0 m)',
             '0.44 / 0.19 / 1.18', '0.90 / 1.13 / 1.72'],
            ['Crest ponding head hp (m)', '0.413', '0.357'],
        ])

    def test_fs0_matches_this_projects_own_live_fs_period_statistics_computation(self):
        """Non-tautological cross-check: FS0 in the rendered text must
        agree with an INDEPENDENT direct call to fs_period_statistics,
        confirming Section 3.2 reads the live computation rather than a
        second, potentially drifting hardcoded copy."""
        fs0, _ = fs_period_statistics(self.rows)
        body = self._paragraphs()[3:]
        self.assertIn(f'FS0 = {f(fs0, 3)}', body[7])

    def test_a_different_fit_parameter_set_changes_the_table_and_prose(self):
        """Non-tautological: overriding CALIBRATED_PARAMETERS must change
        both the rendered table and the CMA-ES paragraph's own restated
        Ks/ratio figures, confirming they are read from the parameters
        argument, not hardcoded a second time in the prose."""
        original_rows = [[cell.text for cell in row.cells]
                          for row in _build_numerical_model_document(self.rows).tables[0].rows]
        mutated_parameters = copy.deepcopy(CALIBRATED_PARAMETERS)
        mutated_parameters[FIT_VARIANT]['Ks'] = 0.08
        mutated_rows = [[cell.text for cell in row.cells]
                         for row in _build_numerical_model_document(
                             self.rows, parameters=mutated_parameters).tables[0].rows]
        self.assertNotEqual(original_rows, mutated_rows)
        self.assertEqual(mutated_rows[1][1], '80.0')
        original_prose = self._paragraphs()[3:][10]
        mutated_prose = self._paragraphs(parameters=mutated_parameters)[3:][10]
        self.assertNotEqual(original_prose, mutated_prose)
        self.assertIn('80 mm/h', mutated_prose)

    def test_a_different_mass_balance_error_changes_the_3_1_closing_sentence(self):
        """Non-tautological: overriding MASS_BALANCE_ERROR must change
        the rendered 3.1 text, confirming it is read from the
        mass_balance_error argument, not hardcoded directly in the
        prose string."""
        original = self._paragraphs()[3:][5]
        mutated = self._paragraphs(
            mass_balance_error={FIT_VARIANT: -9.9e-05, CAL_HELD_OUT_VARIANT: -2.637871642979498e-06})[3:][5]
        self.assertNotEqual(original, mutated)
        self.assertIn('9.9e-05', mutated)

    def test_table_numbers_round_trip_params_a1_json_values_to_stated_precision(self):
        """Independent recomputation: format CALIBRATED_PARAMETERS with
        a bare f-string (not this module's own f() helper) and confirm
        it reproduces the delivered report's own Table 2 numbers, so the
        test does not just restate a1_report_lib.f()'s own output."""
        fit, held_out = CALIBRATED_PARAMETERS[FIT_VARIANT], CALIBRATED_PARAMETERS[CAL_HELD_OUT_VARIANT]
        self.assertEqual(f'{fit["Ks"]*1000:.1f}', '50.0')
        self.assertEqual(f'{held_out["Ks"]*1000:.1f}', '23.5')
        self.assertEqual(f'{fit["Ka"]:.2f}', '3.89')
        self.assertEqual(f'{held_out["Ka"]:.2f}', '3.02')
        self.assertEqual(f'{fit["por"]:.3f}', '0.443')
        self.assertEqual(f'{held_out["por"]:.3f}', '0.388')
        self.assertEqual(f'{fit["psi0"]:.1f}', '17.9')
        self.assertEqual(f'{held_out["psi0"]:.1f}', '18.0')
        self.assertEqual(f'{fit["hp"]:.3f}', '0.413')
        self.assertEqual(f'{held_out["hp"]:.3f}', '0.357')

    def test_real_run_rows_match_the_pinned_identity(self):
        """The constant this whole binding scheme rests on: the real
        archive's own rows must actually hash to _REFERENCE_RUN_HISTORY_
        IDENTITY, and that identity must be stable across an independent
        re-read of the same file (never trusting a single in-memory copy)."""
        self.assertEqual(_history_identity(self.rows), _REFERENCE_RUN_HISTORY_IDENTITY)
        reread = read_history(REAL_RUN / 'history.csv')
        self.assertEqual(_history_identity(reread), _REFERENCE_RUN_HISTORY_IDENTITY)

    def test_require_reference_run_identity_accepts_the_real_rows(self):
        _require_reference_run_identity(self.rows, 'test')  # must not raise

    def test_require_reference_run_identity_rejects_different_rows(self):
        mutated = copy.deepcopy(self.rows)
        mutated[0]['value'] += 1.0
        with self.assertRaises(ValueError) as caught:
            _require_reference_run_identity(mutated, 'test_caller_name')
        self.assertIn('test_caller_name', str(caught.exception))
        self.assertIn('history_rows has a different identity', str(caught.exception))

    def test_default_parameters_on_a_different_history_raises_not_silently_wrong(self):
        """Codex's 390 review, item 4, exercised through the real public
        function rather than only the private helper directly: a
        history_rows that is NOT the one CALIBRATED_PARAMETERS/MASS_
        BALANCE_ERROR are pinned to (here, the real rows with one value
        perturbed -- still shaped correctly, so fs_period_statistics
        itself has no reason to reject it; only the identity differs)
        must raise when the defaults would otherwise be used silently,
        whether both default or only one does."""
        mutated = copy.deepcopy(self.rows)
        mutated[0]['value'] += 1.0
        rep = Rep(TITLE, SUBTITLE, '30 December 2026')
        with self.assertRaises(ValueError):
            write_numerical_model_section(rep, mutated)
        rep2 = Rep(TITLE, SUBTITLE, '30 December 2026')
        with self.assertRaises(ValueError):
            write_numerical_model_section(rep2, mutated, parameters=CALIBRATED_PARAMETERS)
        rep3 = Rep(TITLE, SUBTITLE, '30 December 2026')
        with self.assertRaises(ValueError):
            write_numerical_model_section(rep3, mutated, mass_balance_error=MASS_BALANCE_ERROR)

    def test_explicit_overrides_for_both_bypass_the_identity_check(self):
        """The escape hatch Codex's own guidance asks for: a caller that
        explicitly supplies BOTH parameters and mass_balance_error for a
        genuinely different history_rows is never blocked -- the identity
        check exists to stop a SILENT default, not a deliberate, explicit
        one."""
        mutated = copy.deepcopy(self.rows)
        mutated[0]['value'] += 1.0
        rep = Rep(TITLE, SUBTITLE, '30 December 2026')
        write_numerical_model_section(rep, mutated, parameters=CALIBRATED_PARAMETERS,
                                       mass_balance_error=MASS_BALANCE_ERROR)  # must not raise


class StatisticalFrameworkSectionTests(unittest.TestCase):
    """write_statistical_framework_section (Section 4): entirely static,
    no history_rows -- same shape as IntroductionSectionTests above."""

    def setUp(self):
        self.rep = Rep(TITLE, SUBTITLE, '1 January 2027')
        write_statistical_framework_section(self.rep)
        self.text = _all_text(self.rep.d)

    def test_heading_present(self):
        self.assertIn('4. Statistical framework', self.text)

    def test_only_one_section_4_heading(self):
        headings = [p for p in self.rep.d.paragraphs if p.style.name == 'Heading 1']
        self.assertEqual(len(headings), 1)

    def test_every_defined_measure_is_named(self):
        for measure in ('bias', 'MAE', 'RMSE', 'NRMSE', 'NSE', 'KGE'):
            self.assertIn(measure, self.text)

    def test_acceptance_criterion_and_methods_cited(self):
        self.assertIn('NRMSE \u2264 15 %', self.text)
        self.assertIn('maximum relative factor-of-safety error \u2264 15 %', self.text)
        self.assertIn('K\u00fcnsch, 1989', self.text)
        self.assertIn('Shapiro\u2013Wilk test (1965)', self.text)
        self.assertIn('Nash and Sutcliffe, 1970', self.text)

    def test_matches_the_delivered_reports_own_text_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        paragraphs = [p.text for p in self.rep.d.paragraphs if p.text.strip()][3:]
        expected = [lines[i].strip() for i in (25, 26, 27, 28, 29)]
        self.assertEqual(paragraphs, expected)


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class ResultsPressureFitSectionTests(unittest.TestCase):
    """write_results_pressure_fit_section (Section 5 heading + 5.1) --
    the three goodness-of-fit tables and the closing summary paragraph,
    checked against the delivered report's own Tables 3-5 and text."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _closing_paragraph(self, rows=None, by_sensor=None):
        document = _build_pressure_fit_document(self.rows if rows is None else rows, by_sensor=by_sensor)
        return next(p.text for p in document.paragraphs
                     if p.text.startswith('With the parameters calibrated on the entire record'))

    def test_headings_present(self):
        document = _build_pressure_fit_document(self.rows)
        text = '\n'.join(p.text for p in document.paragraphs)
        self.assertIn('5. Results', text)
        self.assertIn('5.1 Pore-water pressure: time histories', text)

    def test_figure_one_is_present_with_the_delivered_caption(self):
        document = _build_pressure_fit_document(self.rows)
        self.assertEqual(len(document.inline_shapes), 1)
        caption = next(p.text for p in document.paragraphs if p.text.startswith('Figure 1. '))
        self.assertEqual(caption, 'Figure 1. Test A1: measured pore-water pressure (black), model '
                          'calibrated on 0\u201326 h (orange, dashed) and model calibrated on 0\u201320 h '
                          '(blue, dash-dot). The grey band marks the 20\u201326 h hold-out window. Panel '
                          'titles give the RMSE of the fit and of the hold-out prediction.')

    def test_matches_the_delivered_reports_own_tables_3_4_5_exactly(self):
        document = _build_pressure_fit_document(self.rows)
        expected = {
            'fit': [['P2', '0.26 (0.04\u20130.34)', '\u22120.10', '0.13', '\u2013', '\u2013', '\u22120.16',
                     '\u2013', '23.0', 'Fail'],
                    ['P3', '1.06 (0.49\u20131.51)', '\u22120.24', '0.62', '0.91', '1.10', '0.87', '0.80',
                     '11.0', 'Pass'],
                    ['P4', '1.26 (0.47\u20131.65)', '\u22120.04', '0.71', '0.90', '0.74', '0.88', '0.78',
                     '11.9', 'Pass'],
                    ['P5', '0.54 (0.37\u20130.75)', '\u22120.19', '0.43', '0.98', '1.03', '0.97', '0.95',
                     '5.5', 'Pass']],
            'cal': [['P2', '0.04 (0.02\u20130.04)', '+0.01', '0.03', '\u2013', '\u2013', '\u22120.18',
                     '\u2013', '3.4', 'Pass'],
                    ['P3', '0.52 (0.02\u20130.72)', '\u22120.09', '0.25', '0.75', '1.10', '0.57', '0.62',
                     '5.4', 'Pass'],
                    ['P4', '0.40 (0.02\u20130.49)', '\u22120.02', '0.17', '0.87', '0.63', '0.80', '0.66',
                     '3.8', 'Pass'],
                    ['P5', '0.56 (0.36\u20130.72)', '\u22120.16', '0.44', '0.97', '0.99', '0.97', '0.97',
                     '5.7', 'Pass']],
            'held_out': [['P2', '0.54 (0.31\u20130.66)', '\u22120.47', '0.47', '\u2013', '\u2013',
                          '\u22123.58', '\u2013', '47.7', 'Fail'],
                         ['P3', '1.87 (1.58\u20132.16)', '+1.84', '1.84', '0.99', '0.87', '0.12', '0.70',
                          '19.4', 'Fail'],
                         ['P4', '4.94 (3.75\u20136.04)', '\u22124.73', '4.73', '0.98', '0.29', '\u22125.28',
                          '0.09', '46.8', 'Fail'],
                         ['P5', '1.37 (1.33\u20131.50)', '\u22121.36', '1.36', '0.32', '0.12', '\u221266.88',
                          '0.10', '13.9', 'Pass']],
        }
        for table, period in zip(document.tables[-3:], ('fit', 'cal', 'held_out')):
            rows = [[cell.text for cell in row.cells] for row in table.rows[1:]]
            self.assertEqual(rows, expected[period], f'table for period {period!r}')

    def test_matches_the_delivered_reports_own_closing_paragraph_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        expected = next(l.strip() for l in lines if l.startswith('With the parameters calibrated'))
        # The delivered text's own cross-references are to its Tables 3/5; this
        # section alone (no sections 1-4 composed first) produces Tables 1/3,
        # so rewrite only those two literal references before comparing.
        expected_standalone = expected.replace('(Table 3)', '(Table 1)').replace('(Table 5)', '(Table 3)')
        self.assertEqual(self._closing_paragraph(), expected_standalone)

    def test_table_cross_references_are_correct_once_composed_after_earlier_sections(self):
        rep = Rep(TITLE, SUBTITLE, '30 December 2026')
        write_reference_data_section(rep)
        write_numerical_model_section(rep, self.rows)
        with TemporaryDirectory() as tmp:
            write_results_pressure_fit_section(rep, self.rows, Path(tmp) / 'figs')
            path = Path(tmp) / 'composed.docx'
            rep.save(path)
            document = Document(str(path))
        closing = next(p.text for p in document.paragraphs
                        if p.text.startswith('With the parameters calibrated on the entire record'))
        self.assertIn('(Table 3)', closing)
        self.assertIn('(Table 5)', closing)

    def test_a_mutated_sensor_statistic_changes_the_table_and_prose(self):
        """Non-tautological: perturbing one already-computed by_sensor
        value (not re-deriving it) must change both the rendered table
        and the closing paragraph, confirming both are read from
        by_sensor rather than a second hardcoded copy."""
        original_by_sensor = sensor_period_statistics(self.rows)
        original_table = [[cell.text for cell in row.cells]
                           for row in _build_pressure_fit_document(self.rows, original_by_sensor).tables[-3].rows]
        mutated_by_sensor = copy.deepcopy(original_by_sensor)
        mutated_by_sensor['P3']['periods']['fit']['nse'] = 0.5
        mutated_table = [[cell.text for cell in row.cells]
                          for row in _build_pressure_fit_document(self.rows, mutated_by_sensor).tables[-3].rows]
        self.assertNotEqual(original_table, mutated_table)
        self.assertIn('0.50', mutated_table[2])
        original_closing = self._closing_paragraph(by_sensor=original_by_sensor)
        mutated_closing = self._closing_paragraph(by_sensor=mutated_by_sensor)
        self.assertNotEqual(original_closing, mutated_closing)
        self.assertIn('0.50', mutated_closing)

    def test_pooled_rmse_in_the_prose_matches_an_independently_called_pooled_rmse_statistics(self):
        """Cross-check against a SEPARATE call to pooled_rmse_statistics
        (not the one write_results_pressure_fit_section makes
        internally), confirming the two can never silently diverge."""
        pooled = pooled_rmse_statistics(self.rows)
        closing = self._closing_paragraph()
        self.assertIn(f'{f(pooled["fit"]["rmse"])} kPa', closing)
        self.assertIn(f'{f(pooled["held_out"]["rmse"])} kPa', closing)


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class CharacteristicTimesSectionTests(unittest.TestCase):
    """write_characteristic_times_section (Section 5.2) -- the one
    onset/peak/u26h table and the closing onset-timing paragraph,
    checked against the delivered report's own Table 6 and text."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _closing_paragraph(self, rows=None, by_sensor=None, **kwargs):
        document = _build_characteristic_times_document(self.rows if rows is None else rows,
                                                          by_sensor=by_sensor, **kwargs)
        return next(p.text for p in document.paragraphs
                     if p.text.startswith('The model rises later than the measurements'))

    def test_heading_present(self):
        document = _build_characteristic_times_document(self.rows)
        text = _all_text(document)
        self.assertIn('5.2 Characteristic times and values', text)

    def test_matches_the_delivered_reports_own_table_6_exactly(self):
        document = _build_characteristic_times_document(self.rows)
        expected = [['P2', '24.3', 'none', '\u2013', '1.1', '0.0', '1.1', '0.0', '\u22121.1'],
                    ['P3', '15.7', '20.3', '+4.7', '9.6', '11.5', '9.6', '11.5', '+1.8'],
                    ['P4', '17.8', '15.3', '\u22122.5', '10.5', '7.4', '10.3', '7.4', '\u22122.9'],
                    ['P5', '2.6', '4.5', '+1.9', '9.8', '9.1', '9.4', '9.1', '\u22120.3']]
        rows = [[cell.text for cell in row.cells] for row in document.tables[-1].rows[1:]]
        self.assertEqual(rows, expected)

    def test_matches_the_delivered_reports_own_closing_paragraph_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        expected = next(l.strip() for l in lines if l.startswith('The model rises later than'))
        # fit_table_number/held_out_table_number default to 3/5 (this
        # report's own real, composed-order numbers), so unlike the
        # 5.1 test's own standalone comparison, no rewriting is needed.
        self.assertEqual(self._closing_paragraph(), expected)

    def test_table_cross_references_are_correct_once_composed_after_earlier_sections(self):
        rep = Rep(TITLE, SUBTITLE, '30 December 2026')
        write_reference_data_section(rep)
        write_numerical_model_section(rep, self.rows)
        with TemporaryDirectory() as tmp:
            write_results_pressure_fit_section(rep, self.rows, Path(tmp) / 'figs')
            write_characteristic_times_section(rep, self.rows)
            path = Path(tmp) / 'composed.docx'
            rep.save(path)
            document = Document(str(path))
        table_caption = next(p.text for p in document.paragraphs if p.text.startswith('Table 6. Test A1'))
        self.assertTrue(table_caption.startswith('Table 6. '))
        closing = next(p.text for p in document.paragraphs
                        if p.text.startswith('The model rises later than the measurements'))
        self.assertIn('Tables 3\u20135', closing)

    def test_a_mutated_onset_value_changes_the_table_and_prose(self):
        """Non-tautological: perturbing one already-computed by_sensor
        value (not re-deriving it) must change both the rendered table
        and the closing paragraph, confirming both are read from
        by_sensor rather than a second hardcoded copy."""
        original_by_sensor = sensor_period_statistics(self.rows)
        mutated_by_sensor = copy.deepcopy(original_by_sensor)
        mutated_by_sensor['P3']['onset_peak_u26']['onset_model_h'] = 99.0
        original_table = [[cell.text for cell in row.cells]
                           for row in _build_characteristic_times_document(
                               self.rows, original_by_sensor).tables[-1].rows]
        mutated_table = [[cell.text for cell in row.cells]
                          for row in _build_characteristic_times_document(
                              self.rows, mutated_by_sensor).tables[-1].rows]
        self.assertNotEqual(original_table, mutated_table)
        self.assertIn('99.0', mutated_table[2])
        original_closing = self._closing_paragraph(by_sensor=original_by_sensor)
        mutated_closing = self._closing_paragraph(by_sensor=mutated_by_sensor)
        self.assertNotEqual(original_closing, mutated_closing)
        # The prose states the onset *delta*, not the raw onset_model_h;
        # 99.0 - 15.656... = 83.3 (1 dp), confirming it is read live
        # rather than copied from a second, independently-written value.
        self.assertIn('83.3', mutated_closing)

    def test_onset_fields_match_an_independently_called_sensor_period_statistics(self):
        """Cross-check against a SEPARATE call to sensor_period_statistics
        (not the one write_characteristic_times_section makes
        internally), confirming the two can never silently diverge."""
        by_sensor = sensor_period_statistics(self.rows)
        document = _build_characteristic_times_document(self.rows)
        rows = {row[0]: row for row in
                ([cell.text for cell in r.cells] for r in document.tables[-1].rows[1:])}
        for sensor in SENSORS:
            d = by_sensor[sensor]['onset_peak_u26']
            self.assertEqual(rows[sensor][4], f(d['peak_meas_kPa'], 1))
            self.assertEqual(rows[sensor][5], f(d['peak_model_kPa'], 1))
            self.assertEqual(rows[sensor][6], f(d['u26_meas_kPa'], 1))
            self.assertEqual(rows[sensor][7], f(d['u26_model_kPa'], 1))

    def test_raises_if_more_than_one_sensor_has_no_modelled_onset(self):
        by_sensor = copy.deepcopy(sensor_period_statistics(self.rows))
        by_sensor['P4']['onset_peak_u26']['onset_model_h'] = None
        with self.assertRaises(ValueError):
            _build_characteristic_times_document(self.rows, by_sensor=by_sensor)

    def test_custom_table_numbers_are_honoured(self):
        closing = self._closing_paragraph(fit_table_number=7, held_out_table_number=9)
        self.assertIn('Tables 7\u20139', closing)


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class StatisticalDiagnosticsSectionTests(unittest.TestCase):
    """write_statistical_diagnostics_section (Section 5.3) -- the four
    figures and the closing normality paragraph, checked against the
    delivered report's own Figures 2-4 and text."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _closing_paragraph(self, rows=None, protocol=None):
        document = _build_statistical_diagnostics_document(self.rows if rows is None else rows,
                                                             protocol=protocol)
        return next(p.text for p in document.paragraphs
                     if p.text.startswith('The pooled residuals of the fit'))

    def test_heading_and_four_figures_present(self):
        document = _build_statistical_diagnostics_document(self.rows)
        text = _all_text(document)
        self.assertIn('5.3 Statistical diagnostics', text)
        self.assertEqual(len(document.inline_shapes), 4)
        captions = [p.text for p in document.paragraphs if p.text.startswith('Figure ')]
        self.assertEqual(len(captions), 4)
        self.assertIn('model versus measured pore-water pressure', captions[0])
        self.assertIn('histogram with normal density and normal Q\u2013Q plot', captions[1])
        self.assertIn('residuals per sensor for the fit (orange) and the hold-out (blue)', captions[2])
        self.assertIn('NRMSE', captions[3])
        self.assertIn('Nash\u2013Sutcliffe efficiency', captions[3])

    def test_matches_the_delivered_reports_own_closing_paragraph_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        expected = next(l.strip() for l in lines if l.startswith('The pooled residuals of the fit'))
        self.assertEqual(self._closing_paragraph(), expected)

    def test_a_mutated_normality_value_changes_the_prose(self):
        """Non-tautological: perturbing one already-computed protocol
        value (not re-deriving it) must change the closing paragraph,
        confirming it is read from protocol rather than a second
        hardcoded copy."""
        original_protocol = source_hydrology_protocol(self.rows)
        mutated_protocol = copy.deepcopy(original_protocol)
        mutated_protocol['pooled_fit_residual_normality']['mean'] = 3.21
        original_closing = self._closing_paragraph(protocol=original_protocol)
        mutated_closing = self._closing_paragraph(protocol=mutated_protocol)
        self.assertNotEqual(original_closing, mutated_closing)
        self.assertIn('3.21', mutated_closing)

    def test_normality_wording_flips_above_the_alpha_threshold(self):
        """Non-tautological: a shapiro_p above 0.05 must flip the
        rendered wording, confirming it is a live conditional, not fixed
        text that happens to match this one archive's own p-value."""
        mutated_protocol = copy.deepcopy(source_hydrology_protocol(self.rows))
        mutated_protocol['pooled_fit_residual_normality']['shapiro_p'] = 0.5
        closing = self._closing_paragraph(protocol=mutated_protocol)
        self.assertIn('are not distinguishable from a normal distribution', closing)
        self.assertNotIn('are not normally distributed', closing)

    def test_mean_sd_shapiro_p_match_an_independently_called_protocol(self):
        """Cross-check against a SEPARATE call to source_hydrology_protocol
        (not the one write_statistical_diagnostics_section makes
        internally), confirming the two can never silently diverge."""
        normality = source_hydrology_protocol(self.rows)['pooled_fit_residual_normality']
        closing = self._closing_paragraph()
        self.assertIn(f'{f(normality["mean"], 2)} kPa', closing)
        self.assertIn(f'{f(normality["sd"], 2)} kPa', closing)
        self.assertIn(f'{normality["shapiro_p"]:.1e}', closing)

    def test_raises_clearly_when_scipy_is_unavailable(self):
        with mock.patch.dict(sys.modules, {'scipy': None}):
            with TemporaryDirectory() as tmp:
                with self.assertRaises(RuntimeError):
                    write_statistical_diagnostics_section(Rep(TITLE, SUBTITLE, '30 December 2026'),
                                                           self.rows, Path(tmp) / 'figs')

    def test_output_dir_is_created_if_missing(self):
        with TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'nested' / 'figs'
            self.assertFalse(missing.exists())
            write_statistical_diagnostics_section(Rep(TITLE, SUBTITLE, '30 December 2026'),
                                                   self.rows, missing)
            self.assertTrue((missing / 'parity_view.png').is_file())


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class FactorOfSafetySectionTests(unittest.TestCase):
    """write_factor_of_safety_section (Section 5.4) -- Table 7 (FS error
    against the experimental curve, with the authors' analytical
    solution as an optional fifth row), the one time-histories figure,
    and the closing paragraph, checked against the delivered report's
    own Figure 5/Table 7/text."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _closing_paragraph(self, document):
        return next(p.text for p in document.paragraphs
                     if p.text.startswith('At the observed failure time'))

    def _table_text(self, document):
        return '\n'.join(cell.text for table in document.tables for row in table.rows
                          for cell in row.cells)

    def test_heading_table_and_figure_present_without_analytical(self):
        document = _build_factor_of_safety_document(self.rows)
        text = _all_text(document)
        self.assertIn('5.4 Factor of safety', text)
        self.assertEqual(len(document.inline_shapes), 1)
        self.assertEqual(len(document.tables), 1)
        self.assertEqual(len(document.tables[0].rows), 5)  # header + 4 (no analytical row)
        caption = next(p.text for p in document.paragraphs if p.text.startswith('Figure '))
        self.assertIn('Left: time histories; centre: parity; right: residuals.', caption)
        self.assertNotIn('and with their analytical', caption)

    @unittest.skipUnless(ANALYTICAL_CSV_PATH.is_file(), 'Fig15_A1_analytical.csv is not available.')
    def test_table_gains_the_analytical_row_when_configured(self):
        document = _build_factor_of_safety_document(self.rows, analytical_csv=str(ANALYTICAL_CSV_PATH))
        self.assertEqual(len(document.tables[0].rows), 6)  # header + 4 + the analytical row
        last_row = document.tables[0].rows[-1]
        self.assertTrue(last_row.cells[0].text.startswith('Authors\u2019 analytical solution, 3.4\u201326 h'))
        caption = next(p.text for p in document.paragraphs if p.text.startswith('Figure '))
        self.assertIn('and with their analytical (Iverson, 2000) solution', caption)

    def test_table_rows_match_the_real_archive(self):
        document = _build_factor_of_safety_document(self.rows)
        table_text = self._table_text(document)
        fs0, periods = fs_period_statistics(self.rows)
        for period in ('check_measured_0_26', 'fit_0_26', 'cal_0_20', 'blind_20_26'):
            d = periods[period]
            self.assertIn(f(d['rmse'], 3), table_text)
            self.assertIn(f(d['max_rel_pct'], 1), table_text)

    @unittest.skipUnless(ANALYTICAL_CSV_PATH.is_file(), 'Fig15_A1_analytical.csv is not available.')
    @unittest.skipUnless(DELIVERED_REPORT_TEXT.is_file(), 'Delivered report text extraction is not available.')
    def test_matches_the_delivered_reports_own_closing_paragraph_exactly(self):
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        expected = next(l.strip() for l in lines if l.startswith('At the observed failure time'))
        document = _build_factor_of_safety_document(self.rows, analytical_csv=str(ANALYTICAL_CSV_PATH))
        self.assertEqual(self._closing_paragraph(document), expected)

    @unittest.skipUnless(ANALYTICAL_CSV_PATH.is_file(), 'Fig15_A1_analytical.csv is not available.')
    def test_a_mutated_at_failure_value_changes_the_prose(self):
        """Non-tautological: perturbing one already-computed fs_protocol
        value (not re-deriving it) must change the closing paragraph,
        confirming it is read from fs_protocol rather than a second
        hardcoded copy."""
        original = source_fs_protocol(self.rows, analytical_csv=str(ANALYTICAL_CSV_PATH))
        mutated = copy.deepcopy(original)
        mutated['fs_at_failure']['paper'] = 3.21
        original_closing = self._closing_paragraph(_build_factor_of_safety_document(self.rows,
                                                                                       fs_protocol=original))
        mutated_closing = self._closing_paragraph(_build_factor_of_safety_document(self.rows,
                                                                                      fs_protocol=mutated))
        self.assertNotEqual(original_closing, mutated_closing)
        self.assertIn('3.21', mutated_closing)

    @unittest.skipUnless(ANALYTICAL_CSV_PATH.is_file(), 'Fig15_A1_analytical.csv is not available.')
    def test_cross_checks_against_an_independently_called_source_fs_protocol(self):
        """Cross-check against a SEPARATE call to source_fs_protocol (not
        the one write_factor_of_safety_section makes internally),
        confirming the two can never silently diverge."""
        independent = source_fs_protocol(self.rows, analytical_csv=str(ANALYTICAL_CSV_PATH))
        document = _build_factor_of_safety_document(self.rows, analytical_csv=str(ANALYTICAL_CSV_PATH))
        closing = self._closing_paragraph(document)
        self.assertIn(f(independent['fs_at_failure']['paper'], 2), closing)
        self.assertIn(f(independent['fs_depth_fit']['hs_P4'], 2), closing)
        self.assertIn(f(independent['paper_analytical_0_26']['rmse'], 3), closing)

    def test_analytical_row_and_sentence_omitted_with_reason_when_not_configured(self):
        document = _build_factor_of_safety_document(self.rows)
        self.assertEqual(len(document.tables[0].rows), 5)
        closing = self._closing_paragraph(document)
        self.assertIn('is omitted here: No analytical_csv configured for this run', closing)
        self.assertNotIn('departs strongly', closing)

    def test_undefined_depth_fit_reason_is_used_when_degenerate(self):
        """Non-tautological: a degenerate fs_depth_fit (as the real
        function itself would produce and document, never fabricated
        here) must switch the prose to the undefined-reason branch
        instead of the normal 'Fitting it...' sentence."""
        fs_protocol = copy.deepcopy(source_fs_protocol(self.rows))
        fs_protocol['fs_depth_fit']['hs_P4'] = None
        fs_protocol['fs_depth_fit']['rmse_with_fitted_depths'] = None
        fs_protocol['fs_depth_fit']['depth_fit_undefined_reason'] = 'synthetic test reason, degenerate input'
        document = _build_factor_of_safety_document(self.rows, fs_protocol=fs_protocol)
        closing = self._closing_paragraph(document)
        self.assertIn('synthetic test reason, degenerate input', closing)
        self.assertNotIn('Fitting it', closing)

    def test_output_dir_is_created_if_missing(self):
        with TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'nested' / 'figs'
            self.assertFalse(missing.exists())
            write_factor_of_safety_section(Rep(TITLE, SUBTITLE, '30 December 2026'), self.rows, missing)
            self.assertTrue((missing / 'fs_report_figure.png').is_file())


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class PaperComparisonSectionTests(unittest.TestCase):
    """write_paper_comparison_section (Section 5.5) -- the one three-row
    table (plus its own note, no separate closing paragraph) comparing
    the paper's own reported quantities with the digitised data and the
    model, checked against the delivered report's own Table 8 and note."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _table_rows(self, document):
        return [[cell.text for cell in row.cells] for row in document.tables[-1].rows]

    def _note(self, document):
        return next(p.text for p in document.paragraphs if p.text.startswith('Onset = time at which'))

    def test_heading_present(self):
        document = _build_paper_comparison_document(self.rows)
        text = _all_text(document)
        self.assertIn('5.5 Comparison with quantities reported by Xu et al. (2022)', text)

    def test_matches_the_delivered_reports_own_table_8_exactly(self):
        document = _build_paper_comparison_document(self.rows)
        expected = [['Quantity', 'Paper (text / figures)', 'Digitised data', 'Model (fit)'],
                    ['P3: positive pressure appears (h)', '\u2248 13', '15.7', '20.3'],
                    ['P2: onset (h)', '\u2248 17', '24.3', 'none'],
                    ['Landslide initiation (h); FS from Eq. 7', '23.1; \u2248 1.22 (Fig. 15)', '1.22', '1.23']]
        self.assertEqual(self._table_rows(document), expected)

    def test_no_separate_closing_paragraph_is_written(self):
        """Per a1_report_lib.Rep.table's own note= kwarg: the note is a
        table-note paragraph (8.5pt, confirmed against the original
        .docx), not a second rep.p() body paragraph -- so this section
        must add no extra paragraph beyond the heading/caption/note."""
        document = _build_paper_comparison_document(self.rows)
        note_runs = next(p.runs for p in document.paragraphs if p.text.startswith('Onset = time at which'))
        self.assertEqual(note_runs[0].font.size.pt, 8.5)

    def test_matches_the_delivered_reports_own_note_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        expected = next(l.strip() for l in lines if l.startswith('Onset = time at which'))
        document = _build_paper_comparison_document(self.rows)
        self.assertEqual(self._note(document), expected)

    def test_table_cross_references_are_correct_once_composed_after_earlier_sections(self):
        rep = Rep(TITLE, SUBTITLE, '30 December 2026')
        write_reference_data_section(rep)
        write_numerical_model_section(rep, self.rows)
        with TemporaryDirectory() as tmp:
            write_results_pressure_fit_section(rep, self.rows, Path(tmp) / 'figs')
            write_characteristic_times_section(rep, self.rows)
            write_factor_of_safety_section(rep, self.rows, Path(tmp) / 'figs')
            write_paper_comparison_section(rep, self.rows)
            path = Path(tmp) / 'composed.docx'
            rep.save(path)
            document = Document(str(path))
        table_caption = next(p.text for p in document.paragraphs if p.text.startswith('Table 8. Test A1'))
        self.assertTrue(table_caption.startswith('Table 8. '))

    def test_a_mutated_onset_or_fs_value_changes_the_table(self):
        """Non-tautological: perturbing one already-computed value (not
        re-deriving it) in either by_sensor or fs_protocol must change
        the rendered table, confirming both are read live rather than
        copied from a second hardcoded source."""
        mutated_by_sensor = copy.deepcopy(sensor_period_statistics(self.rows))
        mutated_by_sensor['P3']['onset_peak_u26']['onset_meas_h'] = 77.0
        mutated_rows = self._table_rows(_build_paper_comparison_document(self.rows,
                                                                            by_sensor=mutated_by_sensor))
        self.assertIn('77.0', mutated_rows[1])

        mutated_fs_protocol = copy.deepcopy(source_fs_protocol(self.rows))
        mutated_fs_protocol['fs_at_failure']['fit'] = 3.21
        mutated_rows = self._table_rows(_build_paper_comparison_document(self.rows,
                                                                            fs_protocol=mutated_fs_protocol))
        self.assertIn('3.21', mutated_rows[3])

    def test_cross_checks_against_independently_called_statistics(self):
        """Cross-check against SEPARATE calls to sensor_period_statistics/
        source_fs_protocol (not the ones write_paper_comparison_section
        makes internally), confirming the two can never silently
        diverge."""
        by_sensor = sensor_period_statistics(self.rows)
        fs_protocol = source_fs_protocol(self.rows)
        rows = self._table_rows(_build_paper_comparison_document(self.rows))
        self.assertEqual(rows[1][2], f(by_sensor['P3']['onset_peak_u26']['onset_meas_h'], 1))
        self.assertEqual(rows[1][3], f(by_sensor['P3']['onset_peak_u26']['onset_model_h'], 1))
        self.assertEqual(rows[2][2], f(by_sensor['P2']['onset_peak_u26']['onset_meas_h'], 1))
        self.assertEqual(rows[3][2], f(fs_protocol['fs_at_failure']['paper'], 2))
        self.assertEqual(rows[3][3], f(fs_protocol['fs_at_failure']['fit'], 2))


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class DiscussionSectionTests(unittest.TestCase):
    """write_discussion_section (Section 6) -- the three paragraphs
    (what the results support / do not support / limitations), checked
    against the delivered report's own text. Adds no table or figure."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _paragraphs(self, document):
        support = next(p for p in document.paragraphs if p.text.startswith('What the results support'))
        against = next(p for p in document.paragraphs if p.text.startswith('What the results do not'))
        limits = next(p for p in document.paragraphs if p.text.startswith('Limitations and assumptions'))
        return support, against, limits

    def test_heading_present(self):
        document = _build_discussion_document(self.rows)
        text = _all_text(document)
        self.assertIn('6. Discussion', text)

    def test_adds_no_table_or_figure(self):
        document = _build_discussion_document(self.rows)
        self.assertEqual(len(document.tables), 0)
        self.assertEqual(len(document.inline_shapes), 0)

    def test_bold_lead_ins_are_applied(self):
        document = _build_discussion_document(self.rows)
        for paragraph in self._paragraphs(document):
            self.assertTrue(paragraph.runs[0].bold)

    def test_matches_the_delivered_reports_own_three_paragraphs_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        expected_support = next(l.strip() for l in lines if l.startswith('What the results support'))
        expected_against = next(l.strip() for l in lines if l.startswith('What the results do not'))
        expected_limits = next(l.strip() for l in lines if l.startswith('Limitations and assumptions'))
        document = _build_discussion_document(self.rows)
        support, against, limits = self._paragraphs(document)
        self.assertEqual(support.text, expected_support)
        self.assertEqual(against.text, expected_against)
        self.assertEqual(limits.text, expected_limits)

    def test_a_mutated_pooled_or_fs_value_changes_the_prose(self):
        """Non-tautological: perturbing one already-computed value (not
        re-deriving it) in either pooled or fs_protocol must change the
        first/second paragraph, confirming both are read live rather
        than copied from a second hardcoded copy (unlike make_report.
        py's own literal '(1.23 against 1.22)', deliberately not
        reproduced that way here -- see the function's own docstring)."""
        mutated_pooled = copy.deepcopy(pooled_rmse_statistics(self.rows))
        mutated_pooled['fit']['rmse'] = 9.87
        support, _, _ = self._paragraphs(_build_discussion_document(self.rows, pooled=mutated_pooled))
        self.assertIn('9.87', support.text)

        mutated_fs_protocol = copy.deepcopy(source_fs_protocol(self.rows))
        mutated_fs_protocol['fs_at_failure']['fit'] = 3.21
        support, _, _ = self._paragraphs(_build_discussion_document(self.rows,
                                                                       fs_protocol=mutated_fs_protocol))
        self.assertIn('3.21', support.text)

    def test_cross_checks_against_independently_called_statistics(self):
        """Cross-check against SEPARATE calls to pooled_rmse_statistics/
        source_fs_protocol (not the ones write_discussion_section makes
        internally), confirming the two can never silently diverge."""
        pooled = pooled_rmse_statistics(self.rows)
        fs_protocol = source_fs_protocol(self.rows)
        support, _, _ = self._paragraphs(_build_discussion_document(self.rows))
        self.assertIn(f(pooled['fit']['rmse']), support.text)
        self.assertIn(f(fs_protocol['fs_at_failure']['fit'], 2), support.text)
        self.assertIn(f(fs_protocol['fs_at_failure']['paper'], 2), support.text)

    def test_free_parameter_and_sensor_counts_are_derived_not_hardcoded(self):
        """Non-tautological: changing CALIBRATED_PARAMETERS[FIT_VARIANT]'s
        own shape must change the stated free-parameter count, confirming
        it is computed from that dict (len(dict) - 1 scalars + len(layers))
        rather than a bare literal '8' copied from make_report.py."""
        with mock.patch.dict(CALIBRATED_PARAMETERS[FIT_VARIANT], {'layers': (0.1, 0.2)}):
            _, against, _ = self._paragraphs(_build_discussion_document(self.rows))
        self.assertIn('7 free parameters', against.text)


class ConclusionsSectionTests(unittest.TestCase):
    """write_conclusions_section (Section 7) -- the four bullets
    (goodness of fit, hold-out, factor of safety, closing statement),
    checked against the delivered report's own text."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def _bullets(self, document):
        return [p for p in document.paragraphs if p.style.name == 'List Bullet']

    def test_heading_present(self):
        document = _build_conclusions_document(self.rows)
        text = _all_text(document)
        self.assertIn('7. Conclusions', text)

    def test_adds_no_table_or_figure(self):
        document = _build_conclusions_document(self.rows)
        self.assertEqual(len(document.tables), 0)
        self.assertEqual(len(document.inline_shapes), 0)

    def test_matches_the_delivered_reports_own_four_bullets_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        expected = [
            next(l.strip() for l in lines if l.startswith('Goodness of fit')),
            next(l.strip() for l in lines if l.startswith('Hold-out prediction')),
            next(l.strip() for l in lines if l.startswith('Factor of safety:')),
            next(l.strip() for l in lines if l.startswith('The model is a calibrated')),
        ]
        bullets = [p.text for p in self._bullets(_build_conclusions_document(self.rows))]
        self.assertEqual(bullets, expected)

    def test_cross_checks_against_independently_called_statistics(self):
        """Cross-check against SEPARATE calls to the three protocol
        functions (not the ones write_conclusions_section makes
        internally), confirming the two can never silently diverge."""
        by_sensor = sensor_period_statistics(self.rows)
        pooled = pooled_rmse_statistics(self.rows)
        fs_protocol = source_fs_protocol(self.rows)
        bullets = [p.text for p in self._bullets(_build_conclusions_document(self.rows))]
        self.assertIn(f(pooled['fit']['rmse']), bullets[0])
        self.assertIn(f(pooled['held_out']['rmse']), bullets[1])
        fsf = fs_protocol['by_period']['fit_0_26']
        fsb = fs_protocol['by_period']['blind_20_26']
        self.assertIn(f(fsf['max_rel_pct'], 1), bullets[2])
        self.assertIn(f(fsb['max_rel_pct'], 1), bullets[2])
        self.assertIn(f(fsf['rmse'], 3), bullets[2])
        self.assertIn(f(fsb['rmse'], 3), bullets[2])
        min_nse = f(min(by_sensor[s]['periods']['fit']['nse'] for s in SENSORS))
        max_nse = f(max(by_sensor[s]['periods']['fit']['nse'] for s in SENSORS))
        self.assertIn(min_nse, bullets[0])
        self.assertIn(max_nse, bullets[0])

    def test_a_mutated_rmse_changes_the_matching_bullet(self):
        """Non-tautological: perturbing one already-computed pooled RMSE
        (not re-deriving it) must change only its own bullet, confirming
        both are read live rather than copied."""
        mutated_pooled = copy.deepcopy(pooled_rmse_statistics(self.rows))
        mutated_pooled['fit']['rmse'] = 9.87
        bullets = [p.text for p in self._bullets(_build_conclusions_document(self.rows,
                                                                               pooled=mutated_pooled))]
        self.assertIn('9.87', bullets[0])
        self.assertNotIn('9.87', bullets[1])

    def test_sensor_pass_fail_lists_are_derived_not_hardcoded(self):
        """Non-tautological: mutating one sensor's NRMSE in by_sensor
        across the 15 % threshold must change which sensor is named as
        failing/passing, confirming nfail_fit/npass_blind are genuinely
        thresholded from by_sensor rather than copied from
        make_report.py's own R['crit'][k]['pass_fit']/['pass_blind'],
        which has no equivalent field in this project's own data."""
        by_sensor = copy.deepcopy(sensor_period_statistics(self.rows))
        by_sensor['P3']['periods']['fit']['nrmse_pct'] = 99.0
        bullets = [p.text for p in self._bullets(_build_conclusions_document(self.rows,
                                                                               by_sensor=by_sensor))]
        self.assertIn('P2, P3 do not', bullets[0])

        by_sensor = copy.deepcopy(sensor_period_statistics(self.rows))
        by_sensor['P2']['periods']['held_out']['nrmse_pct'] = 1.0
        bullets = [p.text for p in self._bullets(_build_conclusions_document(self.rows,
                                                                               by_sensor=by_sensor))]
        self.assertIn('2 of 4 sensors meet the criterion (P2, P5)', bullets[1])


class DataAvailabilitySectionTests(unittest.TestCase):
    """write_data_availability_section -- no computed value, so this
    needs no protocol argument; checks the rewritten (not copied)
    software/workbook description is internally accurate."""

    def test_heading_and_paragraph_present(self):
        document = _build_data_availability_document()
        self.assertEqual(len(document.tables), 0)
        self.assertEqual(len(document.inline_shapes), 0)
        text = _all_text(document)
        self.assertIn('Data and code availability', text)
        self.assertIn('validation_data.xlsx', text)

    def test_names_this_projects_own_modules_not_the_delivered_packages(self):
        """Deliberately diverges from make_report.py's own literal
        ('A1_validated_code'/'validate.py'/'run_A1.py'/
        'A1_validation_data.xlsx'), the same way write_introduction's
        own closing paragraph already does -- those scripts did not
        produce this report."""
        document = _build_data_availability_document()
        text = _all_text(document)
        self.assertIn('a1_narrative_report.py', text)
        self.assertNotIn('A1_validated_code', text)
        self.assertNotIn('validate.py', text)

    def test_workbook_contents_claim_matches_a1_workbook_pys_own_sheets(self):
        from validation.a1_workbook import SHEETS
        document = _build_data_availability_document()
        text = _all_text(document)
        for claim, sheet in (('parameter sets', 'Parameters'), ('onset/peak table', 'Onset_peak_final'),
                              ('native Excel charts', 'Charts')):
            self.assertIn(claim, text)
            self.assertIn(sheet, SHEETS)

    def test_distinguishes_recomputed_statistics_from_reference_metadata(self):
        """Per Codex's 17:15 review: the original wording claimed ALL
        numbers were "generated by" this package, but calibrated
        parameters and source-paper geometry are reference metadata of
        the archived case, reproduced rather than newly derived."""
        text = _all_text(_build_data_availability_document())
        self.assertIn('reference metadata', text)
        self.assertNotIn('All numbers, tables and figures in this report were generated', text)

    def test_workbook_is_described_as_optional_not_unconditional(self):
        """Per Codex's 17:15 review: a1_archived_workflow's own xlsx
        flag is independent of docx (docx=true/xlsx=false exports have
        no workbook at all), so this must not assert the workbook is
        present in THIS report -- only that the package can produce one
        when requested."""
        text = _all_text(_build_data_availability_document())
        self.assertIn('can optionally also export a workbook', text)
        self.assertIn('when requested alongside this report', text)
        self.assertNotIn('The workbook validation_data.xlsx contains', text)


class ReferencesSectionTests(unittest.TestCase):
    """write_references_section -- make_report.py's own 9-entry
    bibliography, reproduced verbatim (static citations, nothing to
    compute)."""

    def test_heading_present_once(self):
        document = _build_references_document()
        headings = [p.text for p in document.paragraphs if p.text == 'References']
        self.assertEqual(len(headings), 1)

    def test_all_nine_references_present_in_order(self):
        document = _build_references_document()
        heading_index = next(i for i, p in enumerate(document.paragraphs) if p.text == 'References')
        body = [p.text for p in document.paragraphs[heading_index + 1:]]
        self.assertEqual(body, list(REFERENCES))

    def test_matches_the_delivered_reports_own_references_exactly(self):
        if not DELIVERED_REPORT_TEXT.is_file():
            raise unittest.SkipTest('Delivered report text extraction is not available.')
        lines = DELIVERED_REPORT_TEXT.read_text(encoding='utf-8').splitlines()
        start = lines.index('References') + 1
        expected = [l.strip() for l in lines[start:start + len(REFERENCES)]]
        self.assertEqual(list(REFERENCES), expected)


class ScientificSummaryFrontmatterTests(unittest.TestCase):
    """write_scientific_summary_frontmatter -- Codex's own "root FAIL
    frontmatter" item. Has no delivered-report text to match (this
    notice has no precedent in the source paper), so these tests check
    every PASS/FAIL/INCOMPLETE/gap/supplement combination is worded
    correctly from a synthetic scientific_summary instead."""

    def _text(self, scientific_summary):
        document = _build_frontmatter_document(scientific_summary)
        return next(p for p in document.paragraphs if p.text.startswith('Acceptance status'))

    def test_renders_no_heading_and_no_table_or_figure(self):
        document = _build_frontmatter_document(_synthetic_scientific_summary(True))
        self.assertFalse(any(p.style.name.startswith('Heading') for p in document.paragraphs))
        self.assertEqual(len(document.tables), 0)
        self.assertEqual(len(document.inline_shapes), 0)

    def test_bold_lead_in_only(self):
        paragraph = self._text(_synthetic_scientific_summary(True))
        self.assertTrue(paragraph.runs[0].bold)
        self.assertTrue(paragraph.runs[0].text.startswith('Acceptance status: PASS.'))
        self.assertFalse(any(r.bold for r in paragraph.runs[1:]))

    def test_pass_label(self):
        text = self._text(_synthetic_scientific_summary(True)).text
        self.assertIn('Acceptance status: PASS.', text)

    def test_fail_label(self):
        text = self._text(_synthetic_scientific_summary(False)).text
        self.assertIn('Acceptance status: FAIL.', text)

    def test_incomplete_label_when_overall_pass_is_none(self):
        text = self._text(_synthetic_scientific_summary(None)).text
        self.assertIn('Acceptance status: INCOMPLETE.', text)

    def test_evaluated_and_expected_counts_are_stated(self):
        text = self._text(_synthetic_scientific_summary(True, evaluated=9, expected=12)).text
        self.assertIn('9 of 12 source criteria evaluated', text)

    def test_no_failing_criteria_says_so(self):
        text = self._text(_synthetic_scientific_summary(True, failing=())).text
        self.assertIn('none failing', text)

    def test_failing_criteria_are_named_verbatim(self):
        text = self._text(_synthetic_scientific_summary(False, failing=['hydrology_protocol.P2.fit',
                                                                          'fs_protocol.blind_20_26.passed'])).text
        self.assertIn('2 failing (hydrology_protocol.P2.fit, fs_protocol.blind_20_26.passed)', text)

    def test_coverage_gaps_are_named_when_present(self):
        text = self._text(_synthetic_scientific_summary(None, gaps=['hydrology_protocol: stage did not '
                                                                      'complete'])).text
        self.assertIn('1 coverage gap(s) (hydrology_protocol: stage did not complete)', text)

    def test_no_coverage_gaps_mentioned_when_absent(self):
        text = self._text(_synthetic_scientific_summary(True, gaps=())).text
        self.assertNotIn('coverage gap', text)

    def test_supplement_not_mentioned_when_disabled(self):
        text = self._text(_synthetic_scientific_summary(True, pa_enabled=False)).text
        self.assertNotIn('supplemental', text)

    def test_supplement_also_fails_wording(self):
        text = self._text(_synthetic_scientific_summary(False, pa_enabled=True, pa_passed=False)).text
        self.assertIn('is enabled and also fails', text)

    def test_supplement_passes_wording(self):
        text = self._text(_synthetic_scientific_summary(True, pa_enabled=True, pa_passed=True)).text
        self.assertIn('is enabled and passes', text)

    def test_supplement_incomplete_wording(self):
        text = self._text(_synthetic_scientific_summary(None, pa_enabled=True, pa_passed=None)).text
        self.assertIn('is enabled and is incomplete', text)

    def test_provenance_sentence_is_always_present_regardless_of_verdict(self):
        """Per Codex's 17:15 review: the verdict alone did not establish
        that this export replays an archived case rather than a new
        native solve -- this sentence is fixed, not derived from
        scientific_summary, so it must appear under every combination."""
        for summary in (_synthetic_scientific_summary(True), _synthetic_scientific_summary(False, failing=['x']),
                         _synthetic_scientific_summary(None, gaps=['g'])):
            text = self._text(summary).text
            self.assertIn('supplied archived reference case', text)
            self.assertIn('no new native OHQ solve or independent physical validation', text)

    def test_provenance_sentence_does_not_claim_new_native_2d_physics(self):
        """Exact wording check (not just substring presence): must say
        this export performs NO new solve, never something that could
        be misread as claiming freshly-qualified native 2D physics."""
        text = self._text(_synthetic_scientific_summary(True)).text
        self.assertIn('this export replays and reports that already-completed run', text)
        self.assertNotIn('newly qualified', text)


@unittest.skipUnless(REAL_RUN.is_dir(), 'real Dropbox archive not available')
class BuildReportTests(unittest.TestCase):
    """build_report -- the one assembler composing every section of the
    delivered report into a single saved .docx, per Codex's review
    asking for one shared entry point rather than per-section test-only
    compositions."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_history(REAL_RUN / 'history.csv')

    def test_assembles_every_section_heading_in_order(self):
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026')
            self.assertTrue(path.is_file())
            document = Document(str(path))
        headings = [p.text for p in document.paragraphs
                    if p.text.strip().startswith(('1.', '2.', '3.', '4.', '5.', '6.', '7.'))]
        self.assertEqual(headings, [
            '1. Introduction and objective', '2. Reference experiment and data', '2.1 Test configuration',
            '2.2 Digitised data', '3. Numerical model and calibration',
            '3.1 Governing equations and discretisation', '3.2 Factor of safety and seismic module',
            '3.3 Calibrated parameters', '4. Statistical framework', '5. Results',
            '5.1 Pore-water pressure: time histories', '5.2 Characteristic times and values',
            '5.3 Statistical diagnostics', '5.4 Factor of safety',
            '5.5 Comparison with quantities reported by Xu et al. (2022)', '6. Discussion',
            '7. Conclusions'])
        # Unnumbered closing headings, checked separately since the
        # digit-prefix filter above does not capture them.
        all_headings = [p.text for p in document.paragraphs
                         if p.style.name.startswith('Heading') or p.text == 'References']
        self.assertIn('Data and code availability', all_headings)
        self.assertIn('References', all_headings)
        self.assertEqual(len(document.tables), 8)
        self.assertEqual(len(document.inline_shapes), 6)

    def test_scientific_summary_frontmatter_is_omitted_by_default(self):
        """Every existing caller that does not pass scientific_summary
        (including this very test class, until now) must keep building
        the exact same report as before -- no frontmatter paragraph at
        all, not even an empty one."""
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026')
            document = Document(str(path))
        self.assertFalse(any(p.text.startswith('Acceptance status') for p in document.paragraphs))

    def test_scientific_summary_frontmatter_is_included_and_positioned_before_the_abstract(self):
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026',
                                 scientific_summary=_synthetic_scientific_summary(False, failing=['x']))
            document = Document(str(path))
        texts = [p.text for p in document.paragraphs if p.text.strip()]
        frontmatter_idx = next(i for i, t in enumerate(texts) if t.startswith('Acceptance status'))
        abstract_idx = next(i for i, t in enumerate(texts) if t.startswith('Abstract.'))
        self.assertLess(frontmatter_idx, abstract_idx)
        self.assertIn('Acceptance status: FAIL.', texts[frontmatter_idx])

    def test_parameters_argument_threads_through_to_section_3(self):
        """Non-tautological: build_report's own new parameters=
        argument (Codex's 17:15 review -- previously write_numerical_
        model_section always fell back to its own CALIBRATED_PARAMETERS
        constant here) must reach Table 2/the CMA-ES paragraph, exactly
        as write_numerical_model_section's own already-established
        test_a_different_fit_parameter_set_changes_the_table_and_prose
        confirms for that function directly."""
        mutated_parameters = copy.deepcopy(CALIBRATED_PARAMETERS)
        mutated_parameters[FIT_VARIANT]['Ks'] = 0.08
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026',
                                 parameters=mutated_parameters)
            document = Document(str(path))
        table2 = document.tables[1]  # tables[0] is Section 2's sensor-position table
        self.assertEqual(table2.rows[1].cells[1].text, '80.0')

    def test_parameters_omitted_keeps_using_the_constant(self):
        """Every existing caller that omits parameters= must keep
        building the exact same Table 2 as before."""
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026')
            document = Document(str(path))
        expected = f(CALIBRATED_PARAMETERS[FIT_VARIANT]['Ks'] * 1000, 1)
        self.assertEqual(document.tables[1].rows[1].cells[1].text, expected)

    def test_missing_python_docx_is_refused_clearly_before_any_output_is_created(self):
        """python-docx is optional: importing a1_report_lib (and every
        module that imports it, transitively up to backend.server) must
        never require it -- it is probed once at that import, cached in
        _DOCX_IMPORT_ERROR (mirroring case_report._load_openpyxl's own
        per-call probe, but cached rather than re-probed since a process
        does not gain or lose an installed package mid-run). Patching
        that cached sentinel directly simulates "docx was missing when
        this process started" without reloading modules (which would
        desync the require_docx name a1_narrative_report already
        imported). build_report must refuse clearly, before output_dir
        is even resolved, not a bare AttributeError/NameError partway
        through writing."""
        with mock.patch('validation.a1_report_lib._DOCX_IMPORT_ERROR', ImportError('no module named docx')):
            with TemporaryDirectory() as tmp:
                missing = Path(tmp) / 'out'
                with self.assertRaisesRegex(ValueError, 'python-docx'):
                    build_report(self.rows, missing, date='30 December 2026')
                self.assertFalse(missing.exists())

    def test_output_dir_is_created_if_missing(self):
        with TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'nested' / 'out'
            self.assertFalse(missing.exists())
            path = build_report(self.rows, missing, date='30 December 2026')
            self.assertEqual(path, missing / 'a1_narrative_report.docx')
            self.assertTrue(path.is_file())

    def test_date_defaults_to_today_when_not_given(self):
        from datetime import date as real_date
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out')
            document = Document(str(path))
        text = _all_text(document)
        self.assertIn(real_date.today().strftime('%-d %B %Y'), text)

    def test_a_shared_precomputed_protocol_is_never_recomputed(self):
        """Non-tautological: mutating one by_sensor field in a protocol
        passed in must change every section that uses it (pressure-fit
        table, characteristic-times table, diagnostics prose), proving
        they all read the SAME object build_report hands them rather
        than each silently recomputing its own."""
        mutated = copy.deepcopy(source_hydrology_protocol(self.rows))
        mutated['by_sensor']['P3']['periods']['fit']['rmse'] = 9.87
        mutated['by_sensor']['P3']['onset_peak_u26']['onset_model_h'] = 42.0
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026', protocol=mutated)
            document = Document(str(path))
        table_text = '\n'.join(cell.text for table in document.tables for row in table.rows
                                for cell in row.cells)
        self.assertIn('9.87', table_text)  # Table 3 (fit), P3 row
        self.assertIn('42.0', table_text)  # Table 6 (characteristic times), P3 onset-model column
        closing = next(p.text for p in document.paragraphs if p.text.startswith('The model rises later'))
        self.assertIn('26.3', closing)  # delta = 42.0 - 15.656... (P3's real onset_meas_h)

    def test_default_protocol_matches_an_independently_called_one(self):
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026')
            document = Document(str(path))
        independent = source_hydrology_protocol(self.rows)
        p3_fit = independent['by_sensor']['P3']['periods']['fit']
        table_text = '\n'.join(cell.text for table in document.tables for row in table.rows
                                for cell in row.cells)
        self.assertIn(f(p3_fit['rmse']), table_text)

    def test_propagates_the_reference_run_identity_error_for_a_foreign_run(self):
        """Per Codex's review: a rejected build must leave NO output
        directory behind -- the identity check now runs before
        new_output, not partway through writing."""
        foreign_rows = copy.deepcopy(self.rows)
        foreign_rows[0]['value'] += 1.0  # one value changed: same shape/grouping, different identity hash
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            with self.assertRaises(ValueError):
                build_report(foreign_rows, out, date='30 December 2026')
            self.assertFalse(out.exists())

    def test_propagates_scipy_unavailable_error(self):
        """Per Codex's review: scipy availability is now a preflight
        check too, so a rejected build leaves no output directory."""
        with mock.patch.dict(sys.modules, {'scipy': None}):
            with TemporaryDirectory() as tmp:
                out = Path(tmp) / 'out'
                with self.assertRaises(RuntimeError):
                    build_report(self.rows, out, date='30 December 2026')
                self.assertFalse(out.exists())

    def test_existing_output_directory_is_refused_and_left_untouched(self):
        """Per Codex's review: build_report must refuse to write into an
        already-existing target rather than silently overwriting it --
        a pre-existing sentinel file must survive byte-identical."""
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            out.mkdir()
            sentinel = out / 'a1_narrative_report.docx'
            sentinel.write_bytes(b'not a real docx, must survive untouched')
            with self.assertRaises(FileExistsError):
                build_report(self.rows, out, date='30 December 2026')
            self.assertEqual(sentinel.read_bytes(), b'not a real docx, must survive untouched')
            self.assertEqual(list(out.iterdir()), [sentinel])

    def test_source_overlap_is_rejected(self):
        """Per Codex's review: an output directory inside/overlapping a
        given source tree must be rejected before anything is written."""
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'archive'
            source.mkdir()
            inside = source / 'narrative_report'
            with self.assertRaises(ValueError):
                build_report(self.rows, inside, source=source, date='30 December 2026')
            self.assertFalse(inside.exists())

    def test_source_overlap_is_rejected_for_a_relative_source_path(self):
        """Per Codex's own 2026-12-30 13:30 UTC review: new_output itself
        only resolves `output`, not `source`, so an unresolved relative
        source path previously bypassed the disjointness check entirely
        (reproduced directly against new_output before this fix:
        new_output('archive/x', source=Path('archive')) created the
        output with no ValueError). build_report must resolve `source`
        itself before delegating to new_output."""
        with TemporaryDirectory() as tmp:
            real_tmp = Path(tmp).resolve()
            source_abs = real_tmp / 'archive'
            source_abs.mkdir()
            inside = source_abs / 'narrative_report'
            cwd = Path.cwd()
            try:
                os.chdir(real_tmp)
                with self.assertRaises(ValueError):
                    build_report(self.rows, inside, source=Path('archive'), date='30 December 2026')
            finally:
                os.chdir(cwd)
            self.assertFalse(inside.exists())

    def test_source_overlap_is_rejected_for_a_bare_string_source(self):
        """Per Codex's review: a bare string source previously raised an
        unrelated AttributeError ('str' object has no attribute
        'parents') instead of the intended ValueError; build_report's
        own Path(source).resolve() now accepts a string just as readily
        as a Path."""
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'archive'
            source.mkdir()
            inside = source / 'narrative_report'
            with self.assertRaises(ValueError):
                build_report(self.rows, inside, source=str(source), date='30 December 2026')
            self.assertFalse(inside.exists())

    def test_source_overlap_is_rejected_for_a_symlinked_source_alias(self):
        """Per Codex's review: a symlink alias of the real source tree
        must resolve to the same identity and still be rejected, rather
        than being compared by its own unresolved path."""
        with TemporaryDirectory() as tmp:
            real_tmp = Path(tmp).resolve()
            source_abs = real_tmp / 'archive'
            source_abs.mkdir()
            alias = real_tmp / 'archive_alias'
            alias.symlink_to(source_abs, target_is_directory=True)
            inside = alias / 'narrative_report'
            with self.assertRaises(ValueError):
                build_report(self.rows, inside, source=alias, date='30 December 2026')
            self.assertFalse((source_abs / 'narrative_report').exists())

    def test_provided_stats_are_reused_without_calling_the_scorer_again(self):
        """Non-tautological: with protocol/pooled/fs_protocol/fs0/
        fs_periods all supplied, build_report must never call source_
        hydrology_protocol/pooled_rmse_statistics/source_fs_protocol/
        fs_period_statistics again -- proving the sharing is real, not
        merely output that happens to match. Per Codex's own concern
        about a seeded statistic silently diverging from a caller-
        supplied one: fs_protocol is included here too, now that
        build_report would otherwise call source_fs_protocol itself
        whenever fs_protocol is not given, even if fs0/fs_periods are."""
        protocol = source_hydrology_protocol(self.rows)
        pooled = pooled_rmse_statistics(self.rows)
        fs_protocol = source_fs_protocol(self.rows)
        fs0, fs_periods = fs_protocol['fs0'], fs_protocol['by_period']
        with mock.patch('validation.a1_narrative_report.source_hydrology_protocol') as mock_protocol, \
             mock.patch('validation.a1_narrative_report.pooled_rmse_statistics') as mock_pooled, \
             mock.patch('validation.a1_narrative_report.source_fs_protocol') as mock_fs_protocol, \
             mock.patch('validation.a1_narrative_report.fs_period_statistics') as mock_fs:
            with TemporaryDirectory() as tmp:
                build_report(self.rows, Path(tmp) / 'out', date='30 December 2026', protocol=protocol,
                             pooled=pooled, fs_protocol=fs_protocol, fs0=fs0, fs_periods=fs_periods)
        mock_protocol.assert_not_called()
        mock_pooled.assert_not_called()
        mock_fs_protocol.assert_not_called()
        mock_fs.assert_not_called()

    def test_analytical_csv_is_passed_through_to_section_five_four(self):
        """build_report's own analytical_csv/analytical_csv_expected_
        sha256 parameters must reach source_fs_protocol -- proving the
        passthrough is real, not merely accepted and ignored. The mock
        returns a real, independently-computed fs_protocol so build_
        report completes normally without touching the sentinel path."""
        canned = source_fs_protocol(self.rows)
        with mock.patch('validation.a1_narrative_report.source_fs_protocol',
                         return_value=canned) as mock_fs_protocol:
            with TemporaryDirectory() as tmp:
                build_report(self.rows, Path(tmp) / 'out', date='30 December 2026',
                             analytical_csv='/sentinel/path.csv',
                             analytical_csv_expected_sha256='sentinelhash')
        mock_fs_protocol.assert_called_once_with(self.rows, analytical_csv='/sentinel/path.csv',
                                                   analytical_csv_expected_sha256='sentinelhash')

    def test_known_scientific_failures_are_prominent_in_the_saved_report(self):
        """The existing hold-out criterion failure must stay visible in
        the Abstract, not only in the portal -- per Codex's review."""
        with TemporaryDirectory() as tmp:
            path = build_report(self.rows, Path(tmp) / 'out', date='30 December 2026')
            document = Document(str(path))
        abstract = next(p.text for p in document.paragraphs if p.text.startswith('Abstract.'))
        self.assertIn('exceeding the 15 % criterion', abstract)
        self.assertIn('predictive capability is not demonstrated', abstract)


class FullDocumentAssemblyTests(unittest.TestCase):
    """The no-data sections together, saved and reopened -- see
    AbstractSectionTests above for the (real-archive-gated) abstract
    check, and BuildReportTests above for the real entry point that
    composes every section (write_abstract included) together."""

    def test_both_sections_save_and_reopen_cleanly(self):
        rep = Rep(TITLE, SUBTITLE, '30 December 2026')
        write_introduction(rep)
        write_reference_data_section(rep)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'partial_report.docx'
            rep.save(path)
            reopened = Document(str(path))
        text = _all_text(reopened)
        for expected in ('1. Introduction and objective', '2.1 Test configuration',
                          'Masado soil', 'P1\u2013P5', '23.1 h'):
            self.assertIn(expected, text)
        self.assertEqual(len(reopened.tables), 1)

    def test_case_constant_is_a1(self):
        self.assertEqual(CASE, 'A1')


if __name__ == '__main__':
    unittest.main()
