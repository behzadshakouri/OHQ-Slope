"""Array/contract checks for the distinct source-report pressure figure."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import copy

import numpy as np
from matplotlib.figure import Figure
from validation.reference_history import row
from validation.a1_pressure_report_figure import FILENAME, write_pressure_report_figure


def fixture():
    rows, by_sensor = [], {}
    for index, sensor in enumerate(('P2', 'P3', 'P4', 'P5')):
        for tick in range(105):
            time = tick / 4
            measured = index + tick / 100
            for variant, delta in [('observations', 0.), ('full', .1), ('split', .2 if time<=20 else 1.)]:
                rows.append(row(time, 'pore_pressure', sensor, variant, measured+delta))
        by_sensor[sensor] = {'periods': {'fit': {'rmse': .1}, 'held_out': {'rmse': 1.}}}
    return rows, {'by_sensor': by_sensor}


class PressureReportFigureTests(TestCase):
    def capture(self, output, rows, protocol):
        captured = []
        original = Figure.savefig
        def save(fig, *args, **kwargs):
            captured.append(fig)
            return original(fig, *args, **kwargs)
        with mock.patch.object(Figure, 'savefig', new=save):
            path = write_pressure_report_figure(output, rows, protocol)
        self.assertTrue(path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(len(captured), 1)
        return captured[0]

    def test_every_panel_plots_all_registered_values_and_holdout_interval(self):
        rows, protocol = fixture()
        with TemporaryDirectory() as tmp:
            figure = self.capture(tmp, rows, protocol)
        self.assertEqual(len(figure.axes), 4)
        for index, ax in enumerate(figure.axes):
            self.assertEqual(len(ax.lines), 3)
            for line, variant in zip(ax.lines, ('observations', 'full', 'split')):
                selected = [r for r in rows if r['location_id']==f'P{index+2}' and r['variant']==variant]
                np.testing.assert_array_equal(line.get_xdata(), [r['time_h'] for r in selected])
                np.testing.assert_array_equal(line.get_ydata(), [r['value'] for r in selected])
                self.assertEqual(len(line.get_xdata()), 105)
            patch = ax.patches[0]
            if hasattr(patch, 'get_x'):
                bounds = (patch.get_x(), patch.get_x()+patch.get_width())
            else:
                x = np.asarray(patch.get_xy())[:,0]; bounds = (x.min(),x.max())
            self.assertEqual(bounds, (20.,26.))
            self.assertEqual(ax.get_ylabel(), 'u (kPa)')

    def test_supplied_titles_are_used_without_any_rescoring(self):
        rows, protocol = fixture()
        protocol['by_sensor']['P3']['periods']['fit']['rmse']=2.345
        protocol['by_sensor']['P3']['periods']['held_out']['rmse']=None
        with mock.patch('validation.a1_hydrology_protocol.source_hydrology_protocol', side_effect=AssertionError('No rescore')):
            with TemporaryDirectory() as tmp:
                figure=self.capture(tmp,rows,protocol)
        self.assertIn('RMSE fit 2.35 kPa | hold-out undefined kPa', figure.axes[1].get_title(loc='left'))

    def test_bad_grid_or_units_fail_before_creating_output(self):
        rows, protocol=fixture()
        for kind in ('grid','unit','nonfinite'):
            bad=copy.deepcopy(rows)
            if kind=='grid':bad[0]['time_h']=.01
            elif kind=='unit':bad[0]['unit']='Pa'
            else:bad[0]['value']=float('nan')
            with self.subTest(kind=kind), TemporaryDirectory() as tmp:
                out=Path(tmp)/'new'
                with self.assertRaises(ValueError):write_pressure_report_figure(out,bad,protocol)
                self.assertFalse(out.exists())

    def test_existing_report_figure_is_preserved(self):
        rows,protocol=fixture()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/FILENAME;path.write_bytes(b'preserve prior artifact')
            with self.assertRaises(FileExistsError):write_pressure_report_figure(tmp,rows,protocol)
            self.assertEqual(path.read_bytes(),b'preserve prior artifact')
