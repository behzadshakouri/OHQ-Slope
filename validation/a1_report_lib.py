"""Minimal python-docx formatting helper for the A1 narrative report.

Adapted from the delivered Milad_delivery_2026-12-20/code_packages/
A1_validated_code/A1_validated_code/report/rep_lib.py (the original
author's own small docx wrapper used to build Report_Test_A1.docx):
same page setup (A4-ish 21x29.7 cm, 2.2-2.4 cm margins), same Times New
Roman styling, same inline markup convention (**bold**, //italic//,
~sub~, ^sup^), same numbered-table/figure-caption and page-footer
behaviour. Rewritten rather than copied so this project's own narrative
module (a1_narrative_report.py) has a module it owns and can test, but
the formatting choices themselves -- not a scientific finding, purely
docx plumbing -- are deliberately kept the same as the source so the
rendered report matches the original's look.

Needs the `docx` (python-docx) package; installed user-locally
(`pip install --user python-docx`), same precedent as this project's
own scipy/openpyxl user-local installs. Lazily guarded (require_docx,
below) for the same reason as case_report.py's own `_load_openpyxl`:
once `a1_report_writer.write_public_report` is reachable from
`a1_archived_workflow.py` (which `backend.server` does import), this
module sits on that same import chain, so an eager `import docx` here
would make the whole server fail to start without python-docx
installed, for every request, not only a requested Word export.

Unlike `_load_openpyxl`/`a1_hydrology_protocol._scipy_stats` (which
re-probe their own optional import on every call, since an ABI
mismatch is cheap to re-detect and scipy's own availability doesn't
change mid-process either), this module probes once, at its own
import, and caches the result in `_DOCX_IMPORT_ERROR`: every name
below (`Document`, `_ALIGN`, ...) is a genuine module-level name
the rest of this file already uses directly, so re-probing per call
would mean re-importing and re-binding all of them inside every
method that needs one, not just at one call site.
"""
import re

try:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    _ALIGN = {'justify': WD_ALIGN_PARAGRAPH.JUSTIFY, 'left': WD_ALIGN_PARAGRAPH.LEFT,
              'center': WD_ALIGN_PARAGRAPH.CENTER, 'right': WD_ALIGN_PARAGRAPH.RIGHT}
    _DOCX_IMPORT_ERROR = None
except ImportError as exc:
    _DOCX_IMPORT_ERROR = exc

_MARKUP = re.compile(r'(\*\*.+?\*\*|~.+?~|\^.+?\^|//.+?//)')


def require_docx():
    """python-docx is optional: only a caller that actually builds a Rep
    (a narrative Word report) needs it, so importing this module, and
    everything that imports it, must keep working with it uninstalled
    (case_report._load_openpyxl's own pattern for openpyxl/xlsx). Call
    this before any output is created -- Rep.__init__ already does, but
    a caller that creates output BEFORE constructing a Rep (build_report's
    own new_output call happens first) must call this itself, first."""
    if _DOCX_IMPORT_ERROR is not None:
        raise ValueError('Building a narrative Word report requires the optional python-docx package, '
                          'which is not installed.') from _DOCX_IMPORT_ERROR


class Rep:
    """Builds one docx report: title block, then h1/h2/h3/p/eq/table/fig/
    bullets/abstract/refs, each a thin add_* call on an internal
    `docx.Document`. Table/figure numbers auto-increment and are returned
    so caller prose can cite "Table {n}"/"Figure {n}" without tracking
    its own counter -- matching the source's own `tfit = rep.table(...)`
    pattern.
    """

    def __init__(self, title, subtitle, date):
        require_docx()
        self.d = Document()
        self.n_tables = 0
        self.n_figures = 0
        section = self.d.sections[0]
        section.page_width, section.page_height = Cm(21.0), Cm(29.7)
        section.left_margin = section.right_margin = Cm(2.4)
        section.top_margin = Cm(2.3)
        section.bottom_margin = Cm(2.2)
        self._style_fonts()
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(title)
        r.bold = True
        r.font.size = Pt(16)
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(subtitle)
        r.italic = True
        r.font.size = Pt(11)
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(date)
        r.font.size = Pt(10)
        self._add_page_number_footer()

    def _style_fonts(self):
        normal = self.d.styles['Normal']
        normal.font.name = 'Times New Roman'
        normal.font.size = Pt(11)
        normal.element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.12
        for name, size in (('Heading 1', 13), ('Heading 2', 11.5), ('Heading 3', 11)):
            style = self.d.styles[name]
            style.font.name = 'Times New Roman'
            style.font.size = Pt(size)
            style.font.bold = True
            style.font.italic = (name == 'Heading 3')
            style.font.color.rgb = RGBColor(0, 0, 0)
            rfonts = style.element.rPr.rFonts
            for theme_attr in ('w:asciiTheme', 'w:hAnsiTheme', 'w:eastAsiaTheme', 'w:cstheme'):
                if rfonts.get(qn(theme_attr)) is not None:
                    del rfonts.attrib[qn(theme_attr)]
            rfonts.set(qn('w:eastAsia'), 'Times New Roman')
            rfonts.set(qn('w:ascii'), 'Times New Roman')
            rfonts.set(qn('w:hAnsi'), 'Times New Roman')
            style.paragraph_format.space_before = Pt(12 if name == 'Heading 1' else 8)
            style.paragraph_format.space_after = Pt(4)
            style.paragraph_format.keep_with_next = True

    def _add_page_number_footer(self):
        p = self.d.sections[0].footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run()
        run.font.size = Pt(9)
        for field_type, instr_text in (('begin', None), (None, 'PAGE'), ('end', None)):
            if field_type:
                element = OxmlElement('w:fldChar')
                element.set(qn('w:fldCharType'), field_type)
            else:
                element = OxmlElement('w:instrText')
                element.set(qn('xml:space'), 'preserve')
                element.text = instr_text
            run._r.append(element)

    def _add_runs(self, paragraph, text, size=None, italic=False):
        for token in _MARKUP.split(text):
            if not token:
                continue
            if token.startswith('**'):
                run = paragraph.add_run(token[2:-2])
                run.bold = True
            elif token.startswith('~'):
                run = paragraph.add_run(token[1:-1])
                run.font.subscript = True
            elif token.startswith('^'):
                run = paragraph.add_run(token[1:-1])
                run.font.superscript = True
            elif token.startswith('//'):
                run = paragraph.add_run(token[2:-2])
                run.italic = True
            else:
                run = paragraph.add_run(token)
            if size:
                run.font.size = Pt(size)
            if italic:
                run.italic = True

    def h1(self, text):
        self.d.add_heading(text, 1)

    def h2(self, text):
        self.d.add_heading(text, 2)

    def h3(self, text):
        self.d.add_heading(text, 3)

    def p(self, text, align='justify', space_after=None, size=None):
        paragraph = self.d.add_paragraph()
        paragraph.alignment = _ALIGN[align]
        if space_after is not None:
            paragraph.paragraph_format.space_after = Pt(space_after)
        self._add_runs(paragraph, text, size)
        return paragraph

    def eq(self, text, number=None):
        paragraph = self.d.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_after = Pt(5)
        self._add_runs(paragraph, text)
        if number:
            paragraph.add_run(f'\t({number})')
        return paragraph

    def bullets(self, items):
        for item in items:
            paragraph = self.d.add_paragraph(style='List Bullet')
            paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            paragraph.paragraph_format.space_after = Pt(3)
            self._add_runs(paragraph, item)

    def abstract(self, text, keywords):
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        run = p.add_run('Abstract. ')
        run.bold = True
        self._add_runs(p, text)
        p2 = self.d.add_paragraph()
        run = p2.add_run('Keywords: ')
        run.bold = True
        p2.add_run(keywords)

    def fig(self, path, caption, width_cm=16.0):
        p = self.d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(2)
        p.add_run().add_picture(str(path), width=Cm(width_cm))
        self.n_figures += 1
        caption_p = self.d.add_paragraph()
        caption_p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        caption_p.paragraph_format.space_after = Pt(9)
        run = caption_p.add_run(f'Figure {self.n_figures}. ')
        run.bold = True
        run.font.size = Pt(9.5)
        self._add_runs(caption_p, caption, 9.5)
        return self.n_figures

    def table(self, header, rows, caption, widths=None, size=8.5, align=None, note=None):
        self.n_tables += 1
        caption_p = self.d.add_paragraph()
        caption_p.paragraph_format.keep_with_next = True
        caption_p.paragraph_format.space_after = Pt(3)
        caption_p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        run = caption_p.add_run(f'Table {self.n_tables}. ')
        run.bold = True
        run.font.size = Pt(9.5)
        self._add_runs(caption_p, caption, 9.5)
        table = self.d.add_table(rows=1 + len(rows), cols=len(header))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        for col, heading in enumerate(header):
            self._set_cell(table.cell(0, col), heading, size, bold=True, align='center' if col else 'left')
        for row_i, row in enumerate(rows):
            for col, value in enumerate(row):
                default_align = 'left' if col == 0 else 'center'
                self._set_cell(table.cell(row_i + 1, col), str(value), size,
                                align=(align[col] if align else default_align))
        if widths:
            for col, width in enumerate(widths):
                table.columns[col].width = Cm(width)
            for row in table.rows:
                for col, width in enumerate(widths):
                    row.cells[col].width = Cm(width)
            layout = OxmlElement('w:tblLayout')
            layout.set(qn('w:type'), 'fixed')
            table._tbl.tblPr.append(layout)
        for row in table.rows[:-1]:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = True
        self._add_outer_horizontal_rules(table)
        for cell in table.rows[0].cells:
            self._set_cell_border(cell, 'bottom', 6)
        for row in table.rows:
            self._prevent_row_split(row)
        if note:
            note_p = self.d.add_paragraph()
            note_p.paragraph_format.space_after = Pt(9)
            self._add_runs(note_p, note, 8.5)
        else:
            self.d.add_paragraph().paragraph_format.space_after = Pt(2)
        return self.n_tables

    def _prevent_row_split(self, row):
        tr_pr = row._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement('w:cantSplit'))

    def _set_cell(self, cell, text, size, bold=False, align='center'):
        cell.text = ''
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(1)
        paragraph.paragraph_format.space_before = Pt(1)
        paragraph.paragraph_format.line_spacing = 1.0
        paragraph.alignment = _ALIGN[align]
        self._add_runs(paragraph, text, size)
        if bold:
            for run in paragraph.runs:
                run.bold = True

    def _set_cell_border(self, cell, edge, size):
        tc_pr = cell._tc.get_or_add_tcPr()
        borders = tc_pr.find(qn('w:tcBorders'))
        if borders is None:
            borders = OxmlElement('w:tcBorders')
            tc_pr.append(borders)
        edge_el = OxmlElement(f'w:{edge}')
        edge_el.set(qn('w:val'), 'single')
        edge_el.set(qn('w:sz'), str(size))
        edge_el.set(qn('w:color'), '000000')
        borders.append(edge_el)

    def _add_outer_horizontal_rules(self, table):
        for cell in table.rows[0].cells:
            self._set_cell_border(cell, 'top', 10)
        for cell in table.rows[-1].cells:
            self._set_cell_border(cell, 'bottom', 10)

    def page_break(self):
        self.d.add_page_break()

    def refs(self, items):
        self.h1('References')
        for item in items:
            paragraph = self.d.add_paragraph()
            paragraph.paragraph_format.left_indent = Cm(.8)
            paragraph.paragraph_format.first_line_indent = Cm(-.8)
            paragraph.paragraph_format.space_after = Pt(3)
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            self._add_runs(paragraph, item, 10)

    def save(self, path):
        self.d.save(str(path))


def f(value, decimals=2, sign=False):
    """Source's own `f(x, d=2, sign=False)` number formatter: '-' -> the
    minus sign (U+2212), None/NaN -> '-' (en dash), so prose written with
    this never has to special-case an undefined statistic itself."""
    if value is None or (isinstance(value, float) and value != value):
        return '\u2013'
    text = f'{value:+.{decimals}f}' if sign else f'{value:.{decimals}f}'
    return text.replace('-', '\u2212')
