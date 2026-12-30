"""Tests for a1_report_lib.Rep (the docx formatting helper) and the
narrative-report sections built on it so far (a1_narrative_report's
write_abstract / write_introduction / write_reference_data_section).
See validation/a1_narrative_report.py's own module docstring for what
is and is not in scope this tick.
"""
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from validation.a1_fs_protocol import FS_FAILURE_TIME_H
from validation.a1_hydrology_protocol import SENSORS
from validation.a1_narrative_report import (CASE, KEYWORDS, SENSOR_COORDINATES_M, SENSOR_POSITION_NOTES,
                                             SUBTITLE, TITLE, write_abstract, write_introduction,
                                             write_reference_data_section)
from validation.a1_report_lib import Rep, f
from validation.reference_history import read_history

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
DELIVERED_REPORT_TEXT = DROPBOX_ROOT / 'Milad_delivery_2026-12-20/review_text/Final_Report_1_Verification_Test_A1.txt'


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


class FullDocumentAssemblyTests(unittest.TestCase):
    """The no-data sections together, saved and reopened -- see
    AbstractSectionTests above for the (real-archive-gated) abstract
    check; no results sections, figures or final Rep(...).save(...)
    entry point exist yet (see the module docstring)."""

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
