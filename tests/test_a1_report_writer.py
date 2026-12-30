import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from docx import Document

from validation.a1_archived_workflow import run_workflow
from validation.a1_report_writer import write_public_report
from validation.external_cases import A1_CASE

DROPBOX_ROOT = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ')
REAL_RUN = DROPBOX_ROOT / 'Progress/06_Reference_Integration_2026-12-20/a1_wrapped'
CALIBRATION_CONFIG_DIR = DROPBOX_ROOT / 'Progress/300_Worker_297_298_Mesh_Guards_and_A1_Calibration_Adapter_2026-12-29'
ANALYTICAL_CSV_PATH = (DROPBOX_ROOT / 'Milad_delivery_2026-12-20/code_packages/A1_validated_code/'
                        'A1_validated_code/Fig15_A1_analytical.csv')


def _real_workflow_config(**extra):
    """Mirrors test_a1_archived_workflow.py's own _real_workflow_config
    exactly (same two calibration-config files), as a free function
    since this is a module-level fixture here, not a TestCase method."""
    full_cfg = json.loads((CALIBRATION_CONFIG_DIR / 'full_26h_audit_config.json').read_text())
    split_cfg = json.loads((CALIBRATION_CONFIG_DIR / 'split_20h_audit_config.json').read_text())
    return dict(case_id=A1_CASE, run=full_cfg['run'],
                calibration_stages=dict(
                    full_26h=dict(model_variant=full_cfg['model_variant'],
                                  through_h_inclusive=full_cfg['through_h_inclusive'],
                                  candidate_u=full_cfg['candidate_u']),
                    split_20h=dict(model_variant=split_cfg['model_variant'],
                                   through_h_inclusive=split_cfg['through_h_inclusive'],
                                   candidate_u=split_cfg['candidate_u'])), **extra)


def _real_report(**extra):
    return run_workflow(_real_workflow_config(**extra))


@unittest.skipUnless(REAL_RUN.is_dir() and (CALIBRATION_CONFIG_DIR / 'full_26h_audit_config.json').is_file(),
                      'Real archived A1 run or its calibration-objective configs are not available.')
class WritePublicReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = _real_report(
            bootstrap_seed=7,
            supplemental_reference=dict(
                schema='ohq-slope.a1-supplemental-reference.v1', purpose='paper_analytical_0_26', case_id=A1_CASE,
                source_path=str(ANALYTICAL_CSV_PATH), units={'time': 'hours', 'value': 'dimensionless_fs'},
                label='Published analytical reference; not independent observations',
                expected_sha256='e4b0520a2beee7c0a026a3bf90ac21d30019b5cebeb4716cd2f2d9452d61fc8c'))

    def test_builds_a_real_docx_from_a_verified_workflow_report(self):
        with TemporaryDirectory() as tmp:
            path = write_public_report(self.report, Path(tmp) / 'out', date='30 December 2026')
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
        all_headings = [p.text for p in document.paragraphs
                         if p.style.name.startswith('Heading') or p.text == 'References']
        self.assertIn('Data and code availability', all_headings)
        self.assertIn('References', all_headings)
        self.assertEqual(len(document.tables), 8)
        self.assertEqual(len(document.inline_shapes), 6)
        # The configured analytical comparison must reach the FS table (Table 7, second-to-last --
        # Table 8/Section 5.5 is now the last one) as its optional 5th row.
        fs_table_text = '\n'.join(cell.text for row in document.tables[-2].rows for cell in row.cells)
        self.assertIn("Authors\u2019 analytical solution", fs_table_text)

    def test_renders_the_scientific_summary_frontmatter_from_the_real_report(self):
        """write_public_report now threads context['scientific_summary']
        through to build_report (previously captured by load_report_
        context but never read by any writer) -- Codex's own "root FAIL
        frontmatter" item. This real archived run genuinely fails (5 of
        12 source criteria, confirmed directly against scientific_
        summary itself, independent of bootstrap_seed since NRMSE
        pass/fail is never bootstrap-dependent), so FAIL is the correct,
        not merely plausible, expected label here."""
        with TemporaryDirectory() as tmp:
            path = write_public_report(self.report, Path(tmp) / 'out', date='30 December 2026')
            document = Document(str(path))
        texts = [p.text for p in document.paragraphs if p.text.strip()]
        frontmatter_idx = next(i for i, t in enumerate(texts) if t.startswith('Acceptance status'))
        abstract_idx = next(i for i, t in enumerate(texts) if t.startswith('Abstract.'))
        self.assertLess(frontmatter_idx, abstract_idx)
        summary = self.report['scientific_summary']
        expected_label = {True: 'PASS', False: 'FAIL'}.get(
            summary['overall_pass_including_enabled_supplement'], 'INCOMPLETE')
        self.assertIn(f'Acceptance status: {expected_label}.', texts[frontmatter_idx])
        for criterion in summary['known_failing_source_criteria']:
            self.assertIn(criterion, texts[frontmatter_idx])

    def test_uses_the_verified_context_parameters_not_the_hardcoded_constant(self):
        """Non-tautological: write_public_report now threads
        context['parameters'] (load_report_context's own independently
        -verified snapshot: hash, candidate_u, parameters_match) through
        to build_report, rather than letting Table 2/Section 3.1 fall
        back to a1_narrative_report's own CALIBRATED_PARAMETERS constant
        -- Codex's 17:15 review. Corrupting that constant and confirming
        the rendered table is unaffected proves it is no longer even
        read on this path."""
        from validation.a1_narrative_report import CALIBRATED_PARAMETERS, FIT_VARIANT
        from validation.a1_report_context import load_report_context
        from validation.a1_report_lib import f
        expected_ks = f(load_report_context(self.report)['parameters'][FIT_VARIANT]['Ks'] * 1000, 1)
        corrupted = {k: dict(v) for k, v in CALIBRATED_PARAMETERS.items()}
        corrupted[FIT_VARIANT] = dict(corrupted[FIT_VARIANT], Ks=999.0)
        with mock.patch.dict('validation.a1_narrative_report.CALIBRATED_PARAMETERS', corrupted):
            with TemporaryDirectory() as tmp:
                path = write_public_report(self.report, Path(tmp) / 'out', date='30 December 2026')
                document = Document(str(path))
        self.assertEqual(document.tables[1].rows[1].cells[1].text, expected_ks)
        self.assertNotEqual(document.tables[1].rows[1].cells[1].text, '999000.0')

    def test_never_calls_the_seeded_scorers_again(self):
        """context['hydrology_protocol']/['fs_protocol'] (already verified
        by load_report_context) must be passed straight through to
        build_report; source_hydrology_protocol/source_fs_protocol (the
        seed/config-dependent scorers) must never run a second time."""
        with mock.patch('validation.a1_narrative_report.source_hydrology_protocol',
                         side_effect=AssertionError('No rescore (hydrology)')), \
             mock.patch('validation.a1_narrative_report.source_fs_protocol',
                         side_effect=AssertionError('No rescore (fs)')):
            with TemporaryDirectory() as tmp:
                path = write_public_report(self.report, Path(tmp) / 'out')
                self.assertTrue(path.is_file())

    def test_rejects_a_report_with_the_wrong_schema(self):
        broken = dict(self.report, schema='not-the-expected-schema')
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'workflow schema'):
                write_public_report(broken, Path(tmp) / 'out')
            self.assertFalse((Path(tmp) / 'out').exists())

    def test_output_is_refused_inside_the_verified_run_directory(self):
        """source=context['run'] must actually reach build_report/
        new_output, not be silently dropped -- an output inside the
        run directory itself must be refused, not silently nested
        inside the data being replayed."""
        with self.assertRaises(ValueError):
            write_public_report(self.report, Path(self.report['run']) / 'nested_report')


if __name__ == '__main__':
    unittest.main()
