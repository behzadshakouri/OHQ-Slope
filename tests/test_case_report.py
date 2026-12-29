import csv
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl

from validation.reference_history import SCHEMA, row, sha256, write_history, write_json
from validation.case_report import build_report, load_run, score, _safe_text


def png_height(path):
    return struct.unpack('>I', Path(path).read_bytes()[20:24])[0]


def make_run(folder, case_id, rows, backend='test'):
    folder.mkdir(parents=True)
    write_history(folder/'history.csv', rows)
    write_json(folder/'manifest.json', dict(schema=SCHEMA, case_id=case_id, backend=backend,
               state='completed', history_sha256=sha256(folder/'history.csv')))
    return folder


FIXTURE = [
    row(0, 'pore_pressure', 'P1', 'model', -4), row(1, 'pore_pressure', 'P1', 'model', -2),
    row(0, 'pore_pressure', 'P1', 'observations', -3), row(1, 'pore_pressure', 'P1', 'observations', -3),
    row(0, 'factor_of_safety', 'slope', 'model', 1.2), row(1, 'factor_of_safety', 'slope', 'model', 1.3),
    row(0, 'factor_of_safety', 'slope', 'observations', 1.25), row(1, 'factor_of_safety', 'slope', 'observations', 1.25),
]


class ScoreTests(unittest.TestCase):
    def test_matches_codex_supplied_oracle(self):
        import math
        rows = [row(t, 'pore_pressure', 'P1', 'model', v) for t, v in enumerate([-1, 2, 3])] + \
               [row(t, 'pore_pressure', 'P1', 'observations', v) for t, v in enumerate([-2, 1, 3])] + \
               [row(t, 'factor_of_safety', 'slope', 'model', v) for t, v in enumerate([1.2, 1.0])] + \
               [row(t, 'factor_of_safety', 'slope', 'observations', v) for t, v in enumerate([1.1, .9])]
        result = score(rows, rows, 'model', 'observations')
        p = result['pooled']['pore_pressure']
        self.assertAlmostEqual(p['bias'], 2/3)
        self.assertAlmostEqual(p['rmse'], math.sqrt(2/3))
        self.assertAlmostEqual(p['max_absolute'], 1)
        fs = result['pooled']['factor_of_safety']
        self.assertAlmostEqual(fs['bias'], .1)
        self.assertAlmostEqual(fs['rmse'], .1)

    def test_preserves_sign_across_quantities(self):
        result = score(FIXTURE, FIXTURE, 'model', 'observations')
        self.assertEqual(result['pooled']['pore_pressure']['bias'], 0)
        self.assertAlmostEqual(result['pooled']['pore_pressure']['rmse'], 1)
        self.assertAlmostEqual(result['pooled']['factor_of_safety']['bias'], (-.05+.05)/2)

    def test_per_quantity_variant_names_need_not_match(self):
        rows = FIXTURE + [row(0, 'pore_pressure', 'P1', 'model_raw', -14), row(1, 'pore_pressure', 'P1', 'model_raw', -12)]
        result = score(rows, rows, {'pore_pressure': 'model_raw', 'factor_of_safety': 'model'}, 'observations')
        self.assertEqual(result['by_quantity_variants']['pore_pressure']['model_variant'], 'model_raw')
        self.assertEqual(result['by_quantity_variants']['factor_of_safety']['model_variant'], 'model')
        self.assertAlmostEqual(result['pooled']['pore_pressure']['bias'], ((-14 - -3) + (-12 - -3))/2)

    def test_rejects_missing_variant_and_empty_quantity_overlap(self):
        with self.assertRaisesRegex(ValueError, 'not present'):
            score(FIXTURE, FIXTURE, 'nonexistent', 'observations')
        only_pressure = [r for r in FIXTURE if r['quantity'] == 'pore_pressure']
        only_fs = [r for r in FIXTURE if r['quantity'] == 'factor_of_safety']
        with self.assertRaisesRegex(ValueError, 'not present in the reference'):
            score(only_pressure, only_fs, 'model', 'observations')

    def test_explicitly_requested_quantity_missing_from_reference_is_rejected_not_dropped(self):
        pressure_only = [r for r in FIXTURE if r['quantity'] == 'pore_pressure']
        with self.assertRaisesRegex(ValueError, "factor_of_safety.*not present in the reference"):
            score(FIXTURE, pressure_only, {'pore_pressure': 'model', 'factor_of_safety': 'model'}, 'observations')
        with self.assertRaisesRegex(ValueError, "factor_of_safety.*not present in the reference"):
            score(FIXTURE, pressure_only, 'model', 'observations')


class BuildReportTests(unittest.TestCase):
    def test_reproduces_fixture_scores_table_plot_and_markdown(self):
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            output = Path(temp)/'report'
            report = build_report(run, output, 'model', 'observations', label='reproduction')
            self.assertEqual(report['label'], 'reproduction')
            self.assertEqual(report['case_id'], 'case_a')
            on_disk = json.loads((output/'report.json').read_text())
            self.assertEqual(on_disk['score']['pooled']['pore_pressure']['bias'], 0)
            with (output/'scores_by_location.csv').open() as stream:
                table_rows = list(csv.DictReader(stream))
            self.assertEqual({r['quantity'] for r in table_rows}, {'pore_pressure', 'factor_of_safety'})
            self.assertTrue((output/'plot_pore_pressure.png').exists())
            self.assertTrue((output/'plot_factor_of_safety.png').exists())
            self.assertIn('reproduction', (output/'report.md').read_text())

    def test_refuses_output_overwrite_and_bad_label(self):
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            output = Path(temp)/'report'
            build_report(run, output, 'model', 'observations')
            with self.assertRaises(FileExistsError):
                build_report(run, output, 'model', 'observations')
            with self.assertRaisesRegex(ValueError, 'physical validation'):
                build_report(run, Path(temp)/'other', 'model', 'observations', label='physical_validation')

    def test_rejects_output_overlapping_run_or_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            ref = make_run(Path(temp)/'ref', 'case_a', FIXTURE)
            with self.assertRaisesRegex(ValueError, 'disjoint'):
                build_report(run, run/'nested_output', 'model', 'observations')
            with self.assertRaisesRegex(ValueError, 'disjoint'):
                build_report(run, ref/'nested_output', 'model', 'observations', reference=ref)
            self.assertFalse((ref/'nested_output').exists())

    def test_rejects_case_mismatch_and_tampered_history(self):
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            other = make_run(Path(temp)/'other_case', 'case_b', FIXTURE)
            with self.assertRaisesRegex(ValueError, 'identity'):
                build_report(run, Path(temp)/'out', 'model', 'observations', reference=other)
            (run/'history.csv').write_text((run/'history.csv').read_text().replace('-4.0', '-9.0'))
            with self.assertRaisesRegex(ValueError, 'hash'):
                load_run(run)

    def test_rejects_empty_case_id_or_backend_even_within_run(self):
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            manifest = json.loads((run/'manifest.json').read_text())
            manifest['case_id'] = ''
            write_json(run/'manifest.json', manifest)
            with self.assertRaisesRegex(ValueError, 'case_id'):
                load_run(run)
            with self.assertRaisesRegex(ValueError, 'case_id'):
                build_report(run, Path(temp)/'out', 'model', 'observations')
            manifest['case_id'], manifest['backend'] = 'case_a', ''
            write_json(run/'manifest.json', manifest)
            with self.assertRaisesRegex(ValueError, 'backend'):
                load_run(run)

    def test_locations_filter_limits_plots_without_changing_scores(self):
        with tempfile.TemporaryDirectory() as temp:
            rows = FIXTURE + [row(0, 'pore_pressure', 'P2', 'model', -1), row(1, 'pore_pressure', 'P2', 'model', -1),
                               row(0, 'pore_pressure', 'P2', 'observations', -1), row(1, 'pore_pressure', 'P2', 'observations', -1)]
            run = make_run(Path(temp)/'run', 'case_a', rows)
            both = build_report(run, Path(temp)/'both', 'model', 'observations')
            filtered = build_report(run, Path(temp)/'filtered', 'model', 'observations', locations=['P1'])
            for report in (both, filtered):
                self.assertEqual({e['location_id'] for e in report['score']['by_location'] if e['quantity'] == 'pore_pressure'}, {'P1', 'P2'})
            self.assertLess(png_height(Path(temp)/'filtered'/'plot_pore_pressure.png'),
                            png_height(Path(temp)/'both'/'plot_pore_pressure.png'))


class WorkbookTests(unittest.TestCase):
    def test_neutralizes_formula_trigger_characters_only(self):
        for risky in ('=cmd', '+1', '-1', '@sum', '\tx'):
            self.assertTrue(_safe_text(risky).startswith("'"))
        for safe in ('case_a', '/abs/path', 'pore_pressure', ''):
            self.assertEqual(_safe_text(safe), safe)

    def test_xlsx_is_opt_in_and_does_not_change_default_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            build_report(run, Path(temp)/'without', 'model', 'observations')
            self.assertFalse((Path(temp)/'without'/'report.xlsx').exists())
            build_report(run, Path(temp)/'with', 'model', 'observations', xlsx=True)
            self.assertTrue((Path(temp)/'with'/'report.xlsx').exists())
            for name in ('report.json', 'report.md', 'scores_by_location.csv',
                         'plot_pore_pressure.png', 'plot_factor_of_safety.png'):
                self.assertTrue((Path(temp)/'with'/name).exists())

    def test_workbook_round_trips_exact_values_including_negative_pressure(self):
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            before = sha256(run/'history.csv')
            report = build_report(run, Path(temp)/'out', 'model', 'observations', xlsx=True)
            self.assertEqual(sha256(run/'history.csv'), before)  # input never mutated

            wb = openpyxl.load_workbook(Path(temp)/'out'/'report.xlsx')
            self.assertEqual(set(wb.sheetnames),
                              {'Provenance', 'Histories', 'Scores by location', 'Pooled scores', 'Limits'})

            prov = {r[0].value: r[1].value for r in wb['Provenance'].iter_rows(values_only=False) if r[0].value}
            self.assertEqual(prov['case_id'], 'case_a')
            self.assertEqual(prov['run_history_sha256'], report['run_history_sha256'])
            self.assertEqual(prov['pore_pressure_model_variant'], 'model')

            hist_rows = list(wb['Histories'].iter_rows(values_only=True))
            header, body = hist_rows[0], hist_rows[1:]
            self.assertEqual(header, ('side', 'time_h', 'quantity', 'location_id', 'variant', 'unit', 'value'))
            pressure_values = [r[6] for r in body if r[2] == 'pore_pressure' and r[0] == 'run']
            self.assertEqual(sorted(pressure_values), [-4, -2])  # FIXTURE's negative model pressures, untouched

            pooled_rows = {r[0]: r for r in wb['Pooled scores'].iter_rows(min_row=2, values_only=True)}
            self.assertAlmostEqual(pooled_rows['pore_pressure'][3], report['score']['pooled']['pore_pressure']['bias'])

    def test_explicit_quantity_selection_reflected_in_histories_sheet(self):
        with tempfile.TemporaryDirectory() as temp:
            rows = FIXTURE + [row(0, 'pore_pressure', 'P1', 'model_raw', -14), row(1, 'pore_pressure', 'P1', 'model_raw', -12)]
            run = make_run(Path(temp)/'run', 'case_a', rows)
            build_report(run, Path(temp)/'out', {'pore_pressure': 'model_raw', 'factor_of_safety': 'model'},
                          'observations', xlsx=True)
            wb = openpyxl.load_workbook(Path(temp)/'out'/'report.xlsx')
            variants_used = {r[4] for r in wb['Histories'].iter_rows(min_row=2, values_only=True)
                              if r[2] == 'pore_pressure' and r[0] == 'run'}
            self.assertEqual(variants_used, {'model_raw'})

    def test_workbook_histories_respect_after_through_window_on_both_sides(self):
        # FIXTURE has times 0 and 1; after_h=0 (exclusive) through_h=1 (inclusive)
        # scores only time 1 -- Histories must match, not include time 0 too.
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            report = build_report(run, Path(temp)/'out', 'model', 'observations',
                                   after_h=0, through_h=1, xlsx=True)
            scored_n = report['score']['pooled']['pore_pressure']['n']

            wb = openpyxl.load_workbook(Path(temp)/'out'/'report.xlsx')
            body = list(wb['Histories'].iter_rows(min_row=2, values_only=True))
            times = {r[1] for r in body}
            self.assertEqual(times, {1})  # time 0 excluded on both run and reference sides
            pressure_rows_each_side = [r for r in body if r[2] == 'pore_pressure']
            self.assertEqual(len(pressure_rows_each_side), 2 * scored_n)  # run + reference

    def test_missing_openpyxl_blocks_only_requested_xlsx_before_output_created(self):
        # Simulates openpyxl being absent (sys.modules[name]=None forces
        # ImportError) without touching the real installed package.
        with tempfile.TemporaryDirectory() as temp:
            run = make_run(Path(temp)/'run', 'case_a', FIXTURE)
            with mock.patch.dict(sys.modules, {'openpyxl': None}):
                default_out = Path(temp)/'out_default'
                build_report(run, default_out, 'model', 'observations')  # xlsx=False: unaffected
                self.assertTrue((default_out/'report.json').is_file())
                self.assertFalse((default_out/'report.xlsx').exists())

                xlsx_out = Path(temp)/'out_xlsx'
                with self.assertRaisesRegex(ValueError, 'openpyxl'):
                    build_report(run, xlsx_out, 'model', 'observations', xlsx=True)
                self.assertFalse(xlsx_out.exists())  # nothing created on the readiness failure


if __name__ == '__main__':
    unittest.main()
