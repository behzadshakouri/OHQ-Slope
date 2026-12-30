"""Recorded-trial-table excerpt for the archived GeoStudio calibration logs.

Reproduces ONLY the per-trial table ("Table 1") that two of the delivered
calibration-package report scripts print directly from their own
``*_log.json`` file -- ``report12.py`` (``cal12_log.json``) and
``reportfs.py`` (``calfs_log.json``) -- using fields
``validation/calibration_trace.py`` already loads, normalizes and
verifies (hash-pinned, schema-checked, J re-derived to exact agreement).
Both scripts' own table rows read ``J``/``Jfs`` straight from the log with
no recomputation, so this needs no new formula of its own.

This is deliberately NOT a reproduction of either script's full report.
Their abstract, figures and Bishop/SLOPE-W factor-of-safety cross-check
all need the ``*_best.npz``/``*_best.json`` re-run outputs, which this
project does not have and does not fabricate.

``calfs2_log.json``, ``calfs3_log.json`` and ``calfs4_log.json`` are
explicitly NOT covered: their own report scripts (``reportfs2.py``,
``reportfinal.py``) each compute a bespoke, report-specific "best trial"
score from the raw fields -- not the ``J``/``Jfs`` already exposed here --
and ``reportfinal.py`` additionally builds its table from a hand-curated
subset spanning three different log files. Reproducing those would mean
re-deriving that scoring, not just re-presenting already-verified data;
left for a separate, explicitly scoped decision (see the question posted
to Codex in ``Project/Claude_Questions_and_Codex_Answers.md``,
30 Dec 2026).
"""
from validation.a1_report_lib import Rep, f
from validation.calibration_trace import TraceError

# The only two files whose own report script's table is a direct,
# no-recomputation read of fields this module already exposes.
TABLE_SUPPORTED_FILES = ('cal12_log.json', 'calfs_log.json')

_TRIAL_TABLE_SPECS = {
    'cal12_log.json': dict(
        metric='J',
        original_script='report12.py',
        header=['THS', 'm_w,min (kPa^-1)', 'KS', 'RMSE 0-48 h', 'RMSE 48-216 h',
                'RMSE 0-216 h', 'Bias 0-216 h', 'J'],
        row=lambda l: [f"{l['THS']:.3f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
                       f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['rmse_0-216']),
                       f(l['bias_0-216'], 2, True), f(l['J'])],
        widths=[1.6, 2.6, 1.4, 2.0, 2.2, 2.2, 2.0, 1.4],
        caption='Calibration trials (pressure error over the 12 points, kPa). '
                'Bias = solver minus GeoStudio.',
    ),
    'calfs_log.json': dict(
        metric='Jfs',
        original_script='reportfs.py',
        header=['THS', 'm_w,min (kPa^-1)', 'KS', 'p RMSE 0-48 h', 'p RMSE 48-216 h',
                'FS RMSE 0-216 h', 'min FS', 'min FS - GS', 'J_FS'],
        row=lambda l: [f"{l['THS']:.2f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
                       f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['fs_rmse_0-216'], 4),
                       f(l['fs_min'], 4), f(l['fs_min_err'], 4, True), f(l['Jfs'], 3)],
        widths=[1.3, 2.3, 1.2, 1.9, 2.2, 2.2, 1.6, 1.9, 1.4],
        caption='Trials. Pressure errors in kPa over the 12 points. '
                'FS errors = code minus GeoStudio.',
    ),
}


def _unsupported_file_message(source_file):
    return (
        f'{source_file}: this file\'s own original report script computes a bespoke, '
        'report-specific score from the raw fields (not the J/Jfs already exposed by '
        'validation.calibration_trace) -- reproducing its table is not covered by this '
        'module. See Project/Remaining_work.md and the Q&A file, 30 Dec 2026.')


def add_trial_table_section(rep, package, source_file):
    """Append one heading + table (this file's recorded trials only) to
    an already-created `rep`. Raises TraceError for a source_file whose
    own report needs a bespoke score this module does not compute."""
    spec = _TRIAL_TABLE_SPECS.get(source_file)
    if spec is None:
        raise TraceError(_unsupported_file_message(source_file))
    if source_file not in package['files']:
        raise TraceError(f'{source_file}: not present in this package (files_in_order='
                          f'{package["files_in_order"]!r}).')
    rows = package['files'][source_file]
    lowest_by_file = package[f'lowest_recorded_{spec["metric"]}_by_file']
    best_ref = lowest_by_file.get(source_file)
    if best_ref is None:
        raise TraceError(f'{source_file}: no recorded {spec["metric"]!r} to select a trial by.')
    best_row = rows[best_ref['trial_index']]

    rep.h1(f'Archived recorded trials -- {source_file}')
    rep.p(f'Every trial this package has on record for {source_file}, read directly from the '
          f'hash-verified log (no new solve, no recomputed {spec["metric"]}). Reproduces the '
          f'per-trial table that {spec["original_script"]} itself prints from this same file; '
          'not that script\'s abstract, figures or factor-of-safety cross-check, which need '
          're-run outputs this project does not have.')
    table_rows = [spec['row'](row) for row in rows]
    note = (f'Selected set (lowest recorded {spec["metric"]}): THS = {best_row["THS"]:.3f}, '
            f'm_w,min = {best_row["MW"]:.1e} kPa^-1, KS = {best_row["KS"]:.2f}.')
    rep.table(spec['header'], table_rows, spec['caption'], widths=spec['widths'], note=note)


def build_trial_tables_report(package, output_path, source_files=TABLE_SUPPORTED_FILES):
    """Save one docx with one recorded-trial table per name in
    `source_files` (default: both supported files). Raises TraceError,
    before writing anything, if any requested file is unsupported."""
    unsupported = [name for name in source_files if name not in _TRIAL_TABLE_SPECS]
    if unsupported:
        raise TraceError('; '.join(_unsupported_file_message(name) for name in unsupported))
    rep = Rep('Archived calibration-trial tables (recorded data only)',
              f'GeoStudio 12-point calibration package -- {package["case_id"]}',
              'Recorded-trial excerpt, not an original-script report reproduction')
    rep.p('This document lists, for each named file, exactly the recorded trials already '
          'exposed by validation.calibration_trace -- nothing recomputed, nothing simulated. '
          'It is not a reproduction of either source report script\'s own abstract, figures or '
          'factor-of-safety cross-check: those need re-run outputs this project does not have.')
    for name in source_files:
        add_trial_table_section(rep, package, name)
    rep.save(output_path)
    return output_path
