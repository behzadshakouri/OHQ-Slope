"""One A1 source-comparison workbook from completed shared reports; no solver."""
import json
import math
from pathlib import Path

from validation.a1_fs_protocol import fs_from_pressure
from validation.analytical_reference import read_analytical_curve
from validation.case_report import _load_openpyxl, _safe_text, load_run
from validation.external_cases import A1_CASE

SCHEMA = 'ohq-slope.a1-source-workbook.v1'
FILENAME = 'validation_data.xlsx'
SHEETS = ('Info', 'Parameters', 'Pressure_timeseries', 'Pressure_statistics', 'Criterion_15pct',
          'Onset_peak_final', 'FS_timeseries', 'FS_statistics', 'Charts')
TIMES = tuple(i/4 for i in range(105))
SENSORS = ('P2', 'P3', 'P4', 'P5')
VARIANTS = ('observations', 'full', 'split')
PARAMETER_UNITS = {'Ks': 'm/h', 'Ka': '1', 'por': '1', 'psi0': 'kPa', 'hp': 'm'}


def _append(sheet, values):
    cells = []
    for value in values:
        if isinstance(value, (dict, list, tuple)):
            value = json.dumps(value, allow_nan=False, sort_keys=True)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError('Workbook numeric cells must be finite; use None with an explicit reason.')
        cells.append(_safe_text(value) if isinstance(value, str) else value)
    sheet.append(cells)


def _series(rows, quantity, location, variant):
    values = {r['time_h']: r['value'] for r in rows if
              (r['quantity'], r['location_id'], r['variant']) == (quantity, location, variant)}
    if tuple(sorted(values)) != TIMES:
        raise ValueError(f'{quantity}/{location}/{variant}: expected the exact 105-point A1 quarter-hour grid.')
    return [values[t] for t in TIMES]


def _flatten(value, prefix=''):
    if isinstance(value, dict):
        return {key: item for name, child in value.items()
                for key, item in _flatten(child, f'{prefix}.{name}' if prefix else name).items()}
    if isinstance(value, list):
        return {key: item for index, child in enumerate(value)
                for key, item in _flatten(child, f'{prefix}[{index}]').items()}
    return {prefix: value}


def write_validation_workbook(output, report):
    """Write the nine-sheet, five-native-chart A1 workbook, refusing overwrite.

    The caller must opt in before invoking this optional-openpyxl service.
    Statistics and parameters are copied from accepted report objects, not fit
    again. Registered series are independently bound to report history identity.
    """
    if report.get('case_id') != A1_CASE:
        raise ValueError('This source-comparison workbook supports only the registered A1 scientific case.')
    statuses = report.get('software_stage_status', {})
    required = ('calibration_objective_full_26h', 'calibration_objective_split_20h',
                'hydrology_protocol', 'fs_protocol')
    if any(statuses.get(name, {}).get('status') != 'ok' for name in required):
        raise ValueError('Workbook requires all four software stages to have completed, regardless of scientific pass/fail.')
    source = Path(report['run']).resolve()
    folder = Path(output).resolve()
    if folder == source or source in folder.parents or folder in source.parents:
        raise ValueError('Workbook output and registered source run must be disjoint.')
    destination = folder/FILENAME
    if destination.exists() or destination.is_symlink():
        raise ValueError('Workbook already exists; refusing overwrite.')
    manifest, rows = load_run(source)
    if manifest['case_id'] != report['case_id'] or manifest['history_sha256'] != report['history_sha256']:
        raise ValueError('Workbook report and current registered history identities differ.')
    openpyxl = _load_openpyxl()  # optional, never imported just to start the server
    from openpyxl.chart import Reference, ScatterChart, Series
    from openpyxl.styles import Alignment, Font, PatternFill
    stages = report['stage_reports']
    hydro = stages['hydrology_protocol']['protocol']
    fs = stages['fs_protocol']['protocol']
    wb = openpyxl.Workbook()
    wb.active.title = 'Info'
    for name in SHEETS[1:]:
        wb.create_sheet(name)
    info = wb['Info']
    _append(info, ('Item', 'Description'))
    for key, value in dict(schema=SCHEMA, case_id=report['case_id'], backend=report['run_backend'],
                           history_sha256=report['history_sha256'], mode=report['mode'],
                           stage_configs=report.get('stage_configs', {}),
                           scientific_summary=report['scientific_summary'],
                           bootstrap_seed=hydro['bootstrap_seed'],
                           bootstrap_interval='Block-bootstrap RMSE confidence interval, not a conformal/prediction interval.',
                           pressure_operator='Observed/digitized reference and registered full/split clipped source-pressure variants; raw signed diagnostics remain separate.',
                           reference_status='Archived source comparison; not independent physical validation or qualified FS/UQ.',
                           parameter_units='Supplied richards2d.py solve docstring/equations: Ks=m/h; Ka, por and layer multipliers dimensionless; psi0=kPa; hp=head in m. No unit conversion or fine parameter set is inferred.',
                           fs_constants=dict(fs0=fs['fs0'], gamma_kN_m3=fs['gamma_kN_m3'], hs4_m=fs['geometry_hs4_m']),
                           limits=dict(hydrology=hydro['limits'], fs=fs['limits'])).items():
        _append(info, (key, value))

    full = stages['calibration_objective_full_26h']
    split = stages['calibration_objective_split_20h']
    _append(info, ('parameter_snapshots', dict(full=full['parameter_snapshot'], split=split['parameter_snapshot'])))
    parameters = wb['Parameters']
    _append(parameters, ('parameter', 'full_fit', 'split_calibration', 'unit'))
    full_values, split_values = _flatten(full['parameters']), _flatten(split['parameters'])
    for name in sorted(set(full_values) | set(split_values)):
        unit = '1' if name.startswith('layers[') else PARAMETER_UNITS.get(name, 'Not declared')
        _append(parameters, (name, full_values.get(name), split_values.get(name), unit))

    pressure = wb['Pressure_timeseries']
    header = ['time_h']
    pressure_values = {}
    for sensor in SENSORS:
        pressure_values[sensor] = [_series(rows, 'pore_pressure', sensor, variant) for variant in VARIANTS]
        header += [f'{sensor}_{name}_kPa' for name in
                   ('measured', 'model_fit_0_26h', 'model_cal_0_20h', 'resid_fit', 'resid_cal020')]
    _append(pressure, header)
    for i, time_h in enumerate(TIMES):
        values = [time_h]
        for sensor in SENSORS:
            obs, fit, cal = (series[i] for series in pressure_values[sensor])
            values += [obs, fit, cal, fit-obs, cal-obs]
        _append(pressure, values)

    stat_fields = ('n', 'bias', 'mae', 'rmse', 'rmse_ci95_lo', 'rmse_ci95_hi', 'max_abs', 'nrmse_pct',
                   'r2', 'slope', 'intercept', 'nse', 'kge')
    reason_fields = ('nrmse_undefined_reason', 'r2_undefined_reason', 'slope_intercept_undefined_reason',
                     'nse_undefined_reason', 'kge_undefined_reason', 'rmse_ci95_undefined_reason')
    stat_headers = ('n', 'bias_kPa', 'MAE_kPa', 'RMSE_kPa', 'RMSE_CI95_low_kPa', 'RMSE_CI95_high_kPa',
                    'max_abs_error_kPa', 'NRMSE_pct', 'R2', 'slope', 'intercept_kPa', 'NSE', 'KGE')
    statistics = wb['Pressure_statistics']
    _append(statistics, ('sensor', 'period', 'after_h_exclusive', 'through_h_inclusive',
                         *stat_headers, *reason_fields, 'raw_signed_diagnostic'))
    criterion = wb['Criterion_15pct']
    _append(criterion, ('sensor', 'NRMSE_fit_pct', 'NRMSE_fine_pct', 'fit_passed',
                        'NRMSE_held_out_pct', 'held_out_passed', 'fine_undefined_reason'))
    onset = wb['Onset_peak_final']
    onset_keys = tuple(hydro['by_sensor'][SENSORS[0]]['onset_peak_u26'])
    _append(onset, ('sensor', *onset_keys))
    for sensor in SENSORS:
        entry = hydro['by_sensor'][sensor]
        for period, window in hydro['periods'].items():
            stats = entry['periods'][period]
            _append(statistics, (sensor, period, window['after_h_exclusive'], window['through_h_inclusive'],
                                 *(stats.get(key) for key in stat_fields), *(stats.get(key) for key in reason_fields),
                                 stats.get('raw_signed_diagnostic')))
        _append(criterion, (sensor, entry['periods']['fit']['nrmse_pct'], entry['fine_nrmse_pct'],
                            entry['source_pass_fit'], entry['periods']['held_out']['nrmse_pct'],
                            entry['source_pass_held_out'], entry.get('fine_nrmse_undefined_reason')))
        _append(onset, (sensor, *(entry['onset_peak_u26'].get(key) for key in onset_keys)))
    # Source XLSX placed these kPa values in percentage columns. Preserve the
    # values here with explicit units instead of repeating that unit ambiguity.
    for period in hydro['periods']:
        stats = [hydro['by_sensor'][sensor]['periods'][period] for sensor in SENSORS]
        pooled = math.sqrt(sum(s['n']*s['rmse']**2 for s in stats)/sum(s['n'] for s in stats))
        _append(info, (f'pooled_pressure_RMSE_{period}_kPa', pooled))

    observed_fs, fit_fs, split_fs = [_series(rows, 'factor_of_safety', 'slope', variant) for variant in VARIANTS]
    reconstruction = fs_from_pressure(pressure_values['P4'][0], fs['fs0'])
    fs_sheet = wb['FS_timeseries']
    fs_headers = ['time_h', 'FS_paper_experimental_reference', 'FS_eq7_measured_pressure',
                  'FS_model_fit_0_26h', 'FS_model_cal_0_20h', 'resid_fit', 'resid_cal020']
    analytical = fs.get('paper_analytical_0_26')
    analytical_values = None
    if analytical is not None:
        import numpy as np
        curve = read_analytical_curve(analytical['source_path'], analytical['source_sha256'])
        analytical_values = np.interp(TIMES, curve.times_h, curve.fs)
        fs_headers.append('FS_paper_analytical_reference')
        _append(info, ('analytical_reference', {key: analytical[key] for key in
                    ('source_path', 'source_sha256', 'source_time_range_h', 'max_source_gap_h',
                     'interpolation_operator', 'after_h_inclusive', 'through_h_inclusive')}))
        _append(info, ('analytical_display_window', 'Original source interpolation on the full time grid, with constant endpoint holding. The scored window remains 3.4 <= t <= 26 h.'))
    _append(fs_sheet, fs_headers)
    for i, time_h in enumerate(TIMES):
        values = [time_h, observed_fs[i], float(reconstruction[i]), fit_fs[i], split_fs[i],
                  fit_fs[i]-observed_fs[i], split_fs[i]-observed_fs[i]]
        if analytical_values is not None:
            values.append(float(analytical_values[i]))
        _append(fs_sheet, values)
    fs_statistics = wb['FS_statistics']
    fs_fields = ('n', 'rmse', 'bias', 'mae', 'max_abs', 'max_rel_pct', 'r2', 'passed',
                 'max_rel_undefined_reason', 'r2_undefined_reason')
    _append(fs_statistics, ('comparison', *fs_fields))
    for period, stats in fs['by_period'].items():
        _append(fs_statistics, (period, *(stats.get(key) for key in fs_fields)))
    if analytical is not None:
        _append(fs_statistics, ('paper_analytical_0_26', *(analytical.get(key) for key in fs_fields)))

    charts = wb['Charts']
    chart_inputs = [(pressure, sensor+': source pressure', 'u (kPa)',
                     [f'{sensor}_{name}_kPa' for name in ('measured', 'model_fit_0_26h', 'model_cal_0_20h')])
                    for sensor in SENSORS]
    chart_inputs.append((fs_sheet, 'A1: source-comparison factor of safety', 'FS (dimensionless)',
                         ['FS_paper_experimental_reference', 'FS_model_fit_0_26h', 'FS_model_cal_0_20h']))
    for index, (sheet, title, units, columns) in enumerate(chart_inputs):
        chart = ScatterChart()
        chart.title, chart.x_axis.title, chart.y_axis.title = title, 'Time (h)', units
        chart.height, chart.width = 7.5, 14
        headers = [cell.value for cell in sheet[1]]
        x = Reference(sheet, min_col=1, min_row=2, max_row=len(TIMES)+1)
        for label, column in zip(('Measured/digitized reference', 'Model fit 0-26 h', 'Model cal 0-20 h; evaluated through 26 h'), columns):
            y = Reference(sheet, min_col=headers.index(column)+1, min_row=2, max_row=len(TIMES)+1)
            series = Series(y, x, title=label)
            series.marker.symbol = 'none'
            chart.series.append(series)
        chart.x_axis.delete, chart.y_axis.delete = False, False
        charts.add_chart(chart, f'A{1+index*16}')
    for sheet in wb.worksheets:
        sheet.freeze_panes = 'A2'
        for cell in sheet[1]:
            cell.font, cell.fill = Font(bold=True), PatternFill('solid', fgColor='DDE6F2')
            cell.alignment = Alignment(wrap_text=True, vertical='top')
        for column in sheet.columns:
            width = max(len(str(cell.value)) if cell.value is not None else 0 for cell in column[:60])
            sheet.column_dimensions[column[0].column_letter].width = min(60, max(10, width+2))
    wb.save(destination)
    return destination
