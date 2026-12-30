"""Source-report pressure figure, supplied validate.py lines 105-118.

P2-P5 measured/full/split histories, held-out shading and the accepted
per-sensor RMSE titles. This adds the report-specific figure without
changing the existing pressure_period_view diagnostic. No scoring,
bootstrap, observation transformation or forward solver is run here.
The caller supplies a protocol from the same verified run/config; the
public report-context writer must establish that provenance binding.
"""
from pathlib import Path
import math

from validation.a1_hydrology_protocol import (
    SENSORS, OBSERVATION_VARIANT, FIT_VARIANT, CAL_HELD_OUT_VARIANT,
    _assert_registered_grid, _series,
)

FILENAME = 'pressure_report_figure.png'


def _metric(value):
    if value is None:
        return 'undefined'
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError('RMSE title requires a finite number or explicit null.')
    return f'{float(value):.2f}'


def write_pressure_report_figure(output, history_rows, protocol):
    """Write one new PNG from already-registered A1 histories and protocol.

    The source figure's four panels retain all 105 times for all three
    series, including the split model's calibration segment. Only the
    (20,26] hold-out interval is shaded. Titles use the supplied protocol's
    fit/held-out RMSE, including explicit undefined values. No other
    statistic is computed. A pre-existing PNG is refused unchanged.
    """
    output = Path(output).resolve()
    path = output / FILENAME
    if path.exists():
        raise FileExistsError(f'Refusing to replace existing report figure: {path}')
    selected = [r for r in history_rows if r['quantity'] == 'pore_pressure'
                and r['location_id'] in SENSORS
                and r['variant'] in (OBSERVATION_VARIANT, FIT_VARIANT, CAL_HELD_OUT_VARIANT)]
    if any(r['unit'] != 'kPa' or not math.isfinite(float(r['value'])) for r in selected):
        raise ValueError('Pressure report figure requires finite pressure values in kPa.')
    panels = []
    for sensor in SENSORS:
        series = []
        for variant in (OBSERVATION_VARIANT, FIT_VARIANT, CAL_HELD_OUT_VARIANT):
            _assert_registered_grid(history_rows, variant, sensor)
            series.append(tuple(zip(*_series(history_rows, variant, sensor))))
        periods = protocol['by_sensor'][sensor]['periods']
        title = (f'{sensor}   RMSE fit {_metric(periods["fit"]["rmse"])} kPa | '
                 f'hold-out {_metric(periods["held_out"]["rmse"])} kPa')
        panels.append((series, title))

    # All data/title/output checks precede directory creation or plotting.
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    output.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 2, figsize=(7.4, 5.9), sharex=True)
    try:
        for ax, (series, title) in zip(axes.ravel(), panels):
            ax.axvspan(20.0, 26.0, color='#999999', alpha=.15, lw=0)
            for (times, values), color, style, label in zip(
                series, ('black', '#d55e00', '#0072b2'), ('-', '--', '-.'),
                ('Measured (Xu et al., Fig. 8)', 'Model, calibrated 0-26 h',
                 'Model, calibrated 0-20 h (20-26 h hold-out)')):
                ax.plot(times, values, color=color, ls=style, lw=1.5, label=label)
            ax.set_title(title, fontsize=8.5, loc='left')
            ax.set_xlabel('Time (h)')
            ax.set_ylabel('u (kPa)')
            ax.tick_params(labelbottom=True)
        handles, labels = axes.ravel()[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc='lower center', ncol=3, fontsize=6.5, frameon=False)
        fig.suptitle('Source-report archive replay (not physical validation)', fontsize=8.5)
        fig.tight_layout(rect=(0, .05, 1, .95))
        fig.savefig(path, dpi=200)
    finally:
        plt.close(fig)
    return path
