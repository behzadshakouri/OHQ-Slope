"""Recorded-trial-table excerpts for the archived GeoStudio calibration logs.

Reproduces the per-trial table ("Table 1") that each of the four delivered
calibration-package report scripts prints from already-recorded fields --
``report12.py`` (``cal12_log.json``), ``reportfs.py`` (``calfs_log.json``),
``reportfs2.py`` (``calfs2_log.json``) and ``reportfinal.py`` (a hand-
curated subset spanning ``calfs4_log.json`` whole plus specific rows of
``calfs3_log.json``/``calfs2_log.json``) -- using fields
``validation/calibration_trace.py`` already loads, normalizes and verifies
(hash-pinned, schema-checked, J re-derived to exact agreement).

``report12.py``/``reportfs.py`` read ``J``/``Jfs`` straight from the log,
no recomputation. ``reportfs2.py``/``reportfinal.py`` each compute their
own bespoke, report-specific "best trial" score from the raw fields
instead -- re-derived here from their own source code, then verified
byte-exact against the REAL originally-delivered reports found in the
Dropbox package (``Calibration_FS_min_max_report.docx``,
``Final_Calibration_Report_THS1.docx``; see
``tests/test_calibration_trace_report.py``'s delivered-docx parity tests).
An earlier tick had wrongly logged these reports as not delivered, due to
a search bug (see Project/Remaining_work.md, 30 Dec 2026) -- corrected
once the real files were found.

This is deliberately NOT a reproduction of any script's full report.
Every one's abstract, figures and Bishop/SLOPE-W factor-of-safety
cross-check all need the ``*_best.npz`` re-run field-history outputs,
which this project does not have and does not fabricate (the
``*_best.json`` scalar snapshots do exist, but only duplicate values
already in the logs, and are not used here to avoid a second, parallel
source of the same numbers).
"""
import math
from pathlib import Path

from validation.a1_report_lib import Rep, f
from validation.calibration_trace import TraceError

TABLE_SUPPORTED_FILES = ('cal12_log.json', 'calfs_log.json', 'calfs2_log.json')


def _check_denominators(denominators, formula_name):
    """Raises TraceError if any of this formula's own normalization
    denominators is zero or non-finite -- rejects undefined
    normalization outright rather than inventing a replacement epsilon,
    or letting a bare ZeroDivisionError/inf/nan surface later (Codex's
    448 review). The 1e-3 floor terms inside reportfs2.py/reportfinal.py's
    own formulas below are original script terms already folded into
    these denominators by the caller; this function only checks the
    result, never adjusts a term's value."""
    for name, value in denominators.items():
        if not math.isfinite(value) or value == 0.0:
            raise TraceError(
                f"{formula_name}'s own score formula: denominator {name!r} is {value!r} (zero or "
                'non-finite) for this package -- refusing to divide by it rather than inventing a '
                'replacement tolerance.')


def _check_finite_scores(scores, formula_name):
    """Raises TraceError if any of this formula's own computed scores is
    non-finite. Finite, nonzero denominators (_check_denominators above)
    do not by themselves guarantee a finite result -- a large finite
    numerator over a small finite denominator can still overflow to inf
    -- so the computed result is checked too, rather than returning an
    unusable inf/nan score (Codex's 448 review)."""
    for i, value in enumerate(scores):
        if not math.isfinite(value):
            raise TraceError(
                f"{formula_name}'s own score formula: computed score at row index {i} is {value!r} "
                '(non-finite) for this package -- refusing to return it.')


def _stored_scores(metric):
    return lambda rows: dict(scores=[row[metric] for row in rows], denominators=None)


def _reportfs2_scores(rows):
    """reportfs2.py's own 5-term score (pressure RMSE 0-48h/48-216h, FS
    RMSE, |FSmin error|, |FSmax,post error|, each divided by its own
    smallest value among these rows, FS-extreme terms floored at 1e-3) --
    re-derived from reportfs2.py's own source, verified byte-exact
    (every row, to 2 displayed decimals) against the real delivered
    Calibration_FS_min_max_report.docx.

    Returns {'scores': [...], 'denominators': {...}} -- denominators is
    every value this formula's own terms divide by, exposed so a caller
    (build_score_companion_rows) can report them without recomputing,
    and validated (finite, nonzero) before any row is scored."""
    keys = ('rmse_0-48', 'rmse_48-216', 'fs_rmse_0-216')
    mn = {k: min(row[k] for row in rows) for k in keys}
    m1 = min(abs(row['fs_min_err']) for row in rows) + 1e-3
    m2 = min(abs(row['fs_max_post_err']) for row in rows) + 1e-3
    denominators = dict(mn, fs_min_err_floor=m1, fs_max_post_err_floor=m2)
    _check_denominators(denominators, 'reportfs2.py')
    scores = [
        sum([row[k] / mn[k] for k in keys]
            + [(abs(row['fs_min_err']) + 1e-3) / m1,
               (abs(row['fs_max_post_err']) + 1e-3) / m2]) / 5.0
        for row in rows
    ]
    _check_finite_scores(scores, 'reportfs2.py')
    return dict(scores=scores, denominators=denominators)


_TRIAL_TABLE_SPECS = {
    'cal12_log.json': dict(
        original_script='report12.py',
        score_fn=_stored_scores('J'),
        score_label='J',
        header=['THS', 'mw,min (kPa-1)', 'KS', 'RMSE 0-48 h', 'RMSE 48-216 h',
                'RMSE 0-216 h', 'Bias 0-216 h', 'J'],
        row=lambda l, s: [f"{l['THS']:.3f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
                          f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['rmse_0-216']),
                          f(l['bias_0-216'], 2, True), f(s)],
        widths=[1.6, 2.6, 1.4, 2.0, 2.2, 2.2, 2.0, 1.4],
        caption='Calibration trials (pressure error over the 12 points, kPa). '
                'Bias = solver minus GeoStudio.',
    ),
    'calfs_log.json': dict(
        original_script='reportfs.py',
        score_fn=_stored_scores('Jfs'),
        score_label='Jfs',
        header=['THS', 'mw,min (kPa-1)', 'KS', 'p RMSE 0-48 h', 'p RMSE 48-216 h',
                'FS RMSE 0-216 h', 'min FS', 'min FS - GS', 'JFS'],
        row=lambda l, s: [f"{l['THS']:.2f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
                          f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['fs_rmse_0-216'], 4),
                          f(l['fs_min'], 4), f(l['fs_min_err'], 4, True), f(s, 3)],
        widths=[1.3, 2.3, 1.2, 1.9, 2.2, 2.2, 1.6, 1.9, 1.4],
        caption='Trials. Pressure errors in kPa over the 12 points. '
                'FS errors = code minus GeoStudio.',
    ),
    'calfs2_log.json': dict(
        original_script='reportfs2.py',
        score_fn=_reportfs2_scores,
        score_label="reportfs2.py's own J, not the log's stored J",
        header=['THS', 'mw,min', 'KS', 'p 0-48 h', 'p 48-216 h',
                'FS RMSE', 'FSmin', 'err', 'FSmax,post', 'err', 'J'],
        row=lambda l, s: [f"{l['THS']:.2f}", f"{l['MW']:.1e}", f"{l['KS']:.2f}",
                          f(l['rmse_0-48']), f(l['rmse_48-216']), f(l['fs_rmse_0-216'], 4),
                          f(l['fs_min'], 4), f(l['fs_min_err'], 4, True),
                          f(l['fs_max_post'], 4), f(l['fs_max_post_err'], 4, True), f(s, 2)],
        widths=[1.1, 1.7, 1.0, 1.4, 1.7, 1.5, 1.5, 1.4, 1.9, 1.4, 1.0],
        caption='Trials (pressure RMSE in kPa over 12 points; errors = code minus GeoStudio). '
                "J is reportfs2.py's own score (5-term normalized mean), not the log's stored J.",
    ),
}

# reportfinal.py's own hand-curated cross-file subset: calfs4 whole, plus
# specific THS/KS rows filtered out of calfs3 and calfs2 -- re-derived
# from reportfinal.py's own source, verified byte-exact (every row, to 2
# displayed decimals) against the real delivered
# Final_Calibration_Report_THS1.docx.
_REPORTFINAL_HEADER = ['KS', 'p RMSE 0-48 h', 'p RMSE 48-216 h', 'FS RMSE',
                       'FSmin', 'err', 'FSmax,post', 'err', 'J']
_REPORTFINAL_WIDTHS = [1.2, 2.0, 2.3, 1.7, 1.7, 1.6, 2.1, 1.6, 1.1]
_REPORTFINAL_CAPTION = ('Calibration of KS (THS = 1, m_w,min = 1.0e-03 kPa^-1). Pressure in kPa '
                        'over the 12 points; errors = code minus GeoStudio. J is reportfinal.py\'s '
                        'own score over this curated KS sweep, not the log\'s stored J.')


def _reportfinal_rows(package):
    """calfs4_log.json whole + calfs3_log.json rows with THS==1 and
    KS in (1.4, 1.8) + calfs2_log.json rows with THS==1, KS==1.6,
    MW==1e-3 -- exactly reportfinal.py's own selection, sorted by KS."""
    for name in ('calfs2_log.json', 'calfs3_log.json', 'calfs4_log.json'):
        if name not in package['files']:
            raise TraceError(f'{name}: required by reportfinal.py\'s own curated subset, '
                              f'but not present in this package.')
    l4 = package['files']['calfs4_log.json']
    l3 = package['files']['calfs3_log.json']
    l2 = package['files']['calfs2_log.json']
    rows = (list(l4)
            + [r for r in l3 if abs(r['THS'] - 1) < 1e-9 and r['KS'] in (1.4, 1.8)]
            + [r for r in l2 if abs(r['THS'] - 1) < 1e-9 and abs(r['KS'] - 1.6) < 1e-9
               and abs(r['MW'] - 1e-3) < 1e-12])
    return sorted(rows, key=lambda r: r['KS'])


def _reportfinal_scores(rows):
    """Same 5-term shape as reportfs2.py's own score, but over
    reportfinal.py's own curated subset and its own per-row
    fs_max_post_err (recomputed here exactly as reportfinal.py recomputes
    it: fs_max_post - fs_max_post_gs, since calfs3/calfs4 rows do not
    already carry a stored fs_max_post_err the way calfs2 rows do).

    fs_max_post_err is kept as a plain list aligned by position in
    `rows`, not a dict keyed by `trial_index`: that index is only unique
    within one source file, and calfs4's and calfs3's own rows collide
    on it once combined (caught by the delivered-docx parity test).

    Returns {'scores': [...], 'denominators': {...}, 'fs_max_post_err':
    [...]} -- same denominators shape/validation as _reportfs2_scores,
    plus the per-row fs_max_post_err list the caller also displays."""
    keys = ('rmse_0-48', 'rmse_48-216', 'fs_rmse_0-216')
    fs_max_post_err = [row['fs_max_post'] - row['fs_max_post_gs'] for row in rows]
    mn = {k: min(row[k] for row in rows) for k in keys}
    m1 = min(abs(row['fs_min_err']) for row in rows) + 1e-3
    m2 = min(abs(e) for e in fs_max_post_err) + 1e-3
    denominators = dict(mn, fs_min_err_floor=m1, fs_max_post_err_floor=m2)
    _check_denominators(denominators, 'reportfinal.py')
    scores = [
        sum([row[k] / mn[k] for k in keys]
            + [(abs(row['fs_min_err']) + 1e-3) / m1,
               (abs(fs_max_post_err[i]) + 1e-3) / m2]) / 5.0
        for i, row in enumerate(rows)
    ]
    _check_finite_scores(scores, 'reportfinal.py')
    return dict(scores=scores, denominators=denominators, fs_max_post_err=fs_max_post_err)


def add_reportfinal_table_section(rep, package):
    """Append reportfinal.py's own curated cross-file Table 1. Raises
    TraceError if calfs2_log.json/calfs3_log.json/calfs4_log.json are
    not all present (reportfinal.py's own subset needs all three)."""
    rows = _reportfinal_rows(package)
    result = _reportfinal_scores(rows)
    scores, fs_max_post_err = result['scores'], result['fs_max_post_err']
    best_i = min(range(len(rows)), key=lambda i: scores[i])
    best_row, best_score = rows[best_i], scores[best_i]

    rep.h1('Archived recorded trials -- reportfinal.py\'s curated KS sweep '
           '(calfs4_log.json + selected calfs3_log.json/calfs2_log.json rows)')
    rep.p('reportfinal.py\'s own trial set: every trial this package has on record for '
          'calfs4_log.json, plus the specific THS=1 rows reportfinal.py itself selects out of '
          'calfs3_log.json (KS in 1.4, 1.8) and calfs2_log.json (KS=1.6) -- the same hand-curated '
          'KS sweep (THS=1, m_w,min=1.0e-03 kPa^-1) reportfinal.py\'s own report studies. Not that '
          'script\'s abstract, figures or factor-of-safety cross-check, which need re-run outputs '
          'this project does not have.')
    table_rows = []
    for row, err, score in zip(rows, fs_max_post_err, scores):
        table_rows.append([
            f"{row['KS']:.1f}", f(row['rmse_0-48']), f(row['rmse_48-216']),
            f(row['fs_rmse_0-216'], 4), f(row['fs_min'], 4), f(row['fs_min_err'], 4, True),
            f(row['fs_max_post'], 4), f(err, 4, True), f(score, 2),
        ])
    note = (f'Selected (lowest reportfinal.py-own J): KS = {best_row["KS"]:.1f}, J = {best_score:.2f}.')
    rep.table(_REPORTFINAL_HEADER, table_rows, _REPORTFINAL_CAPTION,
              widths=_REPORTFINAL_WIDTHS, note=note)


def _unsupported_file_message(source_file):
    return (
        f'{source_file}: not one of this module\'s supported files '
        f'({", ".join(TABLE_SUPPORTED_FILES)}, or use add_reportfinal_table_section for the '
        'curated cross-file sweep).')


def add_trial_table_section(rep, package, source_file):
    """Append one heading + table (this file's recorded trials only) to
    an already-created `rep`. Raises TraceError for an unsupported
    source_file."""
    spec = _TRIAL_TABLE_SPECS.get(source_file)
    if spec is None:
        raise TraceError(_unsupported_file_message(source_file))
    if source_file not in package['files']:
        raise TraceError(f'{source_file}: not present in this package (files_in_order='
                          f'{package["files_in_order"]!r}).')
    rows = package['files'][source_file]
    scores = spec['score_fn'](rows)['scores']
    best_i = min(range(len(rows)), key=lambda i: scores[i])
    best_row, best_score = rows[best_i], scores[best_i]

    rep.h1(f'Archived recorded trials -- {source_file}')
    rep.p(f'Every trial this package has on record for {source_file}, read directly from the '
          f'hash-verified log. Reproduces the per-trial table that {spec["original_script"]} '
          f'itself prints from this same file ({spec["score_label"]}); not that script\'s '
          'abstract, figures or factor-of-safety cross-check, which need re-run outputs this '
          'project does not have.')
    table_rows = [spec['row'](row, score) for row, score in zip(rows, scores)]
    note = (f'Selected set (lowest {spec["score_label"]}): THS = {best_row["THS"]:.3f}, '
            f'm_w,min = {best_row["MW"]:.1e} kPa^-1, KS = {best_row["KS"]:.2f}.')
    rep.table(spec['header'], table_rows, spec['caption'], widths=spec['widths'], note=note)


def build_score_companion_rows(package, source_files=TABLE_SUPPORTED_FILES, include_reportfinal=False):
    """Pure (no output) helper returning one list of per-trial dicts --
    the single shared source of score/identity data for BOTH the docx
    table sections above (add_trial_table_section/add_reportfinal_
    table_section) and build_and_save_trace_report's own JSON/CSV
    companion export, so API and Word cannot drift (Codex's 448 review:
    "use this same helper for DOCX and JSON/CSV").

    Raises TraceError, before returning anything, for an unsupported
    name in source_files, a requested-but-absent source file, or (via
    the same score_fn/_reportfinal_scores calls the docx tables
    themselves use) a zero/non-finite normalization denominator -- never
    inventing a replacement epsilon.

    Each returned dict: {'view', 'source_file', 'trial_index', 'score',
    'score_formula', 'selected', 'denominators'}.
      - `view` names which table/section this score belongs to: one of
        `source_files`, or 'reportfinal' for the curated cross-file
        subset.
      - `source_file`/`trial_index` are that row's own true identity as
        already stamped by validation.calibration_trace.normalize_trace_
        file -- reusing the existing composite-ID fix from commit
        0e9e55e (never a dict keyed by trial_index alone, which collides
        once rows from different source files are combined).
      - For the 'reportfinal' view, `source_file` can be a calfs2/calfs3/
        calfs4 row that ALSO appears, with a DIFFERENT score, under its
        own direct view in the same returned list: that is the two
        reports' own genuine difference in method (reportfs2.py's score
        over its own file vs. reportfinal.py's score over its own
        curated cross-file subset), not an identity collision -- which
        is exactly why `view` is itself part of this function's own row
        identity, alongside (source_file, trial_index).
      - `denominators` is the exact dict _reportfs2_scores/_reportfinal_
        scores validated and divided by for this view, or None for a
        view with no normalization at all (cal12_log.json/calfs_log.json
        read J/Jfs straight from the log).
      - This function only reads package['files']; the raw J/Jfs values
        and the 43 recorded trial histories themselves are never
        altered, copied-with-changes, or re-scored in place."""
    unsupported = [name for name in source_files if name not in _TRIAL_TABLE_SPECS]
    if unsupported:
        raise TraceError('; '.join(_unsupported_file_message(name) for name in unsupported))
    companion_rows = []
    for source_file in source_files:
        if source_file not in package['files']:
            raise TraceError(f'{source_file}: not present in this package (files_in_order='
                              f'{package["files_in_order"]!r}).')
        spec = _TRIAL_TABLE_SPECS[source_file]
        rows = package['files'][source_file]
        result = spec['score_fn'](rows)
        scores = result['scores']
        best_i = min(range(len(rows)), key=lambda i: scores[i])
        for i, (row, score) in enumerate(zip(rows, scores)):
            companion_rows.append(dict(
                view=source_file, source_file=row['source_file'], trial_index=row['trial_index'],
                score=score, score_formula=spec['score_label'], selected=(i == best_i),
                denominators=result['denominators']))
    if include_reportfinal:
        rows = _reportfinal_rows(package)
        result = _reportfinal_scores(rows)
        scores = result['scores']
        best_i = min(range(len(rows)), key=lambda i: scores[i])
        for i, (row, score) in enumerate(zip(rows, scores)):
            companion_rows.append(dict(
                view='reportfinal', source_file=row['source_file'], trial_index=row['trial_index'],
                score=score, score_formula="reportfinal.py's own curated cross-file J",
                selected=(i == best_i), denominators=result['denominators']))
    return companion_rows


def build_trial_tables_report(package, output_path, source_files=TABLE_SUPPORTED_FILES,
                               include_reportfinal=False):
    """Save one docx with one recorded-trial table per name in
    `source_files` (default: all three single-file-supported logs), plus
    reportfinal.py's own curated cross-file table when
    `include_reportfinal` is true. Raises TraceError, before writing
    anything, if any requested file is unsupported.

    Per Codex's 442 review: this is a public function, callable on its
    own (not only via build_and_save_trace_report's already-guarded
    fresh output directory) -- so it needs its own existing-target/
    source-overlap refusal, the same discipline new_output (external_
    cases.py) gives every other writer in this project, adapted for a
    single file target rather than a fresh directory (there is no
    directory here to mkdir(exist_ok=False); the file itself must not
    already exist). `package['directory']` is this package's own
    already-verified source tree."""
    output_path = Path(output_path).resolve()
    source_dir = Path(package['directory']).resolve()
    if output_path == source_dir or source_dir in output_path.parents or output_path in source_dir.parents:
        raise TraceError(f'Output path {output_path} and source directory {source_dir} must be disjoint.')
    if output_path.exists():
        raise TraceError(f'Refusing to overwrite an existing file at {output_path}.')
    unsupported = [name for name in source_files if name not in _TRIAL_TABLE_SPECS]
    if unsupported:
        raise TraceError('; '.join(_unsupported_file_message(name) for name in unsupported))
    rep = Rep('Archived calibration-trial tables (recorded data only)',
              f'GeoStudio 12-point calibration package -- {package["case_id"]}',
              'Recorded-trial excerpt, not an original-script report reproduction')
    rep.p('This document lists, for each named file, exactly the recorded trials already '
          'exposed by validation.calibration_trace -- nothing simulated, nothing invented. Some '
          'tables use the log\'s own stored J/Jfs; others (named explicitly) re-derive the '
          'original report script\'s own bespoke score, verified against the real delivered '
          'report. None of this is a reproduction of any source script\'s own abstract, figures '
          'or factor-of-safety cross-check: those need re-run outputs this project does not have.')
    for name in source_files:
        add_trial_table_section(rep, package, name)
    if include_reportfinal:
        add_reportfinal_table_section(rep, package)
    rep.save(output_path)
    return output_path
