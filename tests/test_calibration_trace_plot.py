"""Check plotted values and source/metric separation against delivered records."""
import copy
from pathlib import Path
import unittest
from unittest import mock
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from validation.calibration_trace import (CASE_ID, REQUIRED_FILES,
    build_trace_overview_figure, load_calibration_trace_package, _write_overview_plot)
from validation.reference_history import sha256

SOURCE = Path('/home/arash/Dropbox/RSNZ paper (OHQ - Slope)/Slope stability with OHQ/'
              'Milad_delivery_2026-12-20/code_packages/Calibration_package_final')

class TracePlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package = load_calibration_trace_package(dict(case_id=CASE_ID,
            directory=str(SOURCE), expected_sha256={n: sha256(SOURCE/n) for n in REQUIRED_FILES}))

    def test_all_stored_values_on_separate_source_and_metric_axes(self):
        before = copy.deepcopy(self.package)
        fig = build_trace_overview_figure(self.package)
        try:
            self.assertEqual(len(fig.axes), 10)
            for i, name in enumerate(self.package['files_in_order']):
                rows = self.package['files'][name]
                jax, fsax = fig.axes[2*i:2*i+2]
                self.assertIn(name, jax.get_title())
                self.assertIn(name, fsax.get_title())
                self.assertEqual(list(jax.lines[0].get_xdata()), [r['trial_index'] for r in rows])
                self.assertEqual(list(jax.lines[0].get_ydata()), [r['J'] for r in rows])
                present = [r for r in rows if r['Jfs'] is not None]
                if present:
                    self.assertEqual(list(fsax.lines[0].get_xdata()), [r['trial_index'] for r in present])
                    self.assertEqual(list(fsax.lines[0].get_ydata()), [r['Jfs'] for r in present])
                else:
                    self.assertEqual(len(fsax.lines), 0)
                    self.assertTrue(any('not recorded' in t.get_text() for t in fsax.texts))
                self.assertFalse(jax.get_shared_y_axes().joined(jax, fsax))
            caption = ' '.join(t.get_text() for t in fig.texts)
            self.assertIn('do not compare J with Jfs', caption)
            self.assertIn('may change', caption)
            self.assertEqual(self.package, before)
        finally:
            plt.close(fig)

    def test_writer_closes_figure_if_save_fails(self):
        from matplotlib.figure import Figure
        before = set(plt.get_fignums())
        with mock.patch.object(Figure, 'savefig', side_effect=OSError('synthetic save failure')):
            with self.assertRaisesRegex(OSError, 'synthetic save failure'):
                _write_overview_plot('not-written.png', self.package)
        self.assertEqual(set(plt.get_fignums()), before)

    def test_builder_closes_figure_if_a_row_is_malformed(self):
        package = copy.deepcopy(self.package)
        del package['files']['cal12_log.json'][0]['J']
        before = set(plt.get_fignums())
        with self.assertRaises(KeyError):
            build_trace_overview_figure(package)
        self.assertEqual(set(plt.get_fignums()), before)

if __name__ == '__main__':
    unittest.main()
