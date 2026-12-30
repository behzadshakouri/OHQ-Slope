"""Strict source-hash-bound loader/normalizer for the supplied archived
calibration-trial trace logs (Milad's GeoStudio two-zone 12-monitoring-
point calibration package: ``cal12_log.json``/``calfs_log.json``/
``calfs2_log.json``/``calfs3_log.json``/``calfs4_log.json``, 43 recorded
trials total), exposed through this project's shared config/CLI/report
conventions.

Bounded v1, per Codex's 428 review: this reports the 43 ALREADY-RECORDED
optimizer trials byte-for-byte -- same ordered records, same fields,
including each file's own already-computed ``J``/``Jfs`` where the
source script itself recorded it. It never re-runs cal12.py/calfs*.py,
never starts a new forward solve or optimizer search, and never invents
a value the source never recorded: a file that does not carry ``Jfs``
(``cal12_log.json``, ``calfs3_log.json``, ``calfs4_log.json``) reports
it as ``None`` with an explicit reason, never a fabricated number. Each
file's own in-file minimum ("lowest recorded <metric>") is reported only
within that file -- never ranked or normalized across files, since
``Jfs`` itself is computed by each source script relative to that run's
own in-file minima (see ``calfs.py``'s own ``Jf()``), so mixing files
would silently change its meaning.

This is a distinct GeoStudio two-zone 12-point calibration package, a
different case identity from the A1 flume/Xu et al. (2022) reference
case this project's other validation modules audit -- never conflated
by sensor-name or coordinate inference alone. Native OHQ parity and the
forward/optimizer capability itself remain explicitly open regardless of
this module; it only reports already-stored records.
"""
import argparse
import csv
import json
import math
from pathlib import Path

from validation.reference_history import sha256, write_json
from validation.external_cases import new_output
from validation.a1_report_lib import require_docx

SCHEMA = 'ohq-slope.calibration-trace-report.v1'
CASE_ID = 'geostudio_12pt_calibration_package'

# Fixed, ordered file set this package always expects -- recorded trial
# order within each file, never reordered or merged across files.
REQUIRED_FILES = (
    'cal12_log.json',
    'calfs_log.json',
    'calfs2_log.json',
    'calfs3_log.json',
    'calfs4_log.json',
)

# Fields every row in every file carries; validated present and finite.
_REQUIRED_ROW_FIELDS = ('THS', 'MW', 'KS', 'cpu', 'steps', 'J') + tuple(
    f'{metric}_{window}'
    for metric in ('rmse', 'bias', 'maxabs')
    for window in ('0-48', '48-216', '0-216'))
_FS_FIELDS = ('fs_rmse_0-48', 'fs_rmse_48-216', 'fs_rmse_0-216',
              'fs_bias_0-216', 'fs_max_0-216', 'fs_min', 'fs_min_gs',
              'fs_min_err', 't_fsmin', 't_fsmin_gs')
_FS_LATER_FIELDS = ('fs_max_all', 'fs_max_all_gs', 'fs_max_post',
                    'fs_max_post_gs', 'fs_end', 'fs_end_gs')
# This schema describes the delivered records, without changing their values
# or inferring physical meanings/units. Jfs is required only where recorded.
REQUIRED_METRICS_BY_FILE = {
    'cal12_log.json': _REQUIRED_ROW_FIELDS,
    'calfs_log.json': _REQUIRED_ROW_FIELDS + _FS_FIELDS + ('Jfs',),
    'calfs2_log.json': _REQUIRED_ROW_FIELDS + _FS_FIELDS + _FS_LATER_FIELDS
        + ('Jfs', 'fs_max_post_err'),
    'calfs3_log.json': _REQUIRED_ROW_FIELDS + _FS_FIELDS + _FS_LATER_FIELDS,
    'calfs4_log.json': _REQUIRED_ROW_FIELDS + _FS_FIELDS + _FS_LATER_FIELDS,
}
_KNOWN_NUMERIC_FIELDS = set().union(*REQUIRED_METRICS_BY_FILE.values())


class TraceError(ValueError):
    """Raised for a changed/missing file, a wrong case_id, a malformed
    or non-finite record, or an output path that would overwrite
    existing evidence or overlap the source tree."""


def _finite_without_overflow(value):
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _is_finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and _finite_without_overflow(value)


def _check_finite(file_name, row_index, field, value):
    if not _is_finite_number(value):
        raise TraceError(
            f'{file_name}: row {row_index} field {field!r} is not a finite number ({value!r}).')


def load_trace_file(path, expected_sha256):
    """Load one trace log, refusing it outright if its content has
    changed from the pinned ``expected_sha256`` or it is malformed.
    Returns (rows, digest) with rows exactly as stored, in file order."""
    path = Path(path)
    if not path.is_file():
        raise TraceError(f'Missing trace file: {path}')
    digest = sha256(path)
    if digest != expected_sha256:
        raise TraceError(
            f'{path.name}: sha256 mismatch (expected {expected_sha256}, got {digest}) -- '
            'refusing to load a changed or wrongly-pinned file.')
    try:
        rows = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise TraceError(f'{path.name}: not valid JSON ({exc}).') from exc
    if not isinstance(rows, list) or not rows:
        raise TraceError(f'{path.name}: expected a nonempty JSON array of trial records.')
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise TraceError(f'{path.name}: row {i} is not a JSON object.')
        required = REQUIRED_METRICS_BY_FILE.get(path.name, _REQUIRED_ROW_FIELDS)
        for field in required:
            if field not in row:
                raise TraceError(f'{path.name}: row {i} missing required field {field!r}.')
        for field in _KNOWN_NUMERIC_FIELDS.intersection(row):
            _check_finite(path.name, i, field, row[field])
        vector = row.get('rmse_pt')
        if not isinstance(vector, list) or len(vector) != 12:
            raise TraceError(
                f'{path.name}: row {i} field "rmse_pt" must contain exactly 12 finite numbers.')
        for j, value in enumerate(vector):
            _check_finite(path.name, i, f'rmse_pt[{j}]', value)
        for field, value in row.items():
            if field != 'rmse_pt' and isinstance(value, float):
                _check_finite(path.name, i, field, value)
    return rows, digest


def check_J_formula(row):
    """Re-derive cal12.py's own J = 0.5 * (rmse_0-48 + rmse_48-216) and
    return the absolute difference from the row's own stored J (0.0 for
    every real record at the time this module was built)."""
    expected = 0.5 * (row['rmse_0-48'] + row['rmse_48-216'])
    return abs(expected - row['J'])


def normalize_trace_file(file_name, rows, source_sha256):
    """Attach trial_index/provenance to each row, unchanged otherwise,
    and make a missing Jfs explicit (never fabricated)."""
    normalized = []
    for i, row in enumerate(rows):
        record = dict(row)
        record['trial_index'] = i
        record['source_file'] = file_name
        record['source_sha256'] = source_sha256
        record['J_formula_difference'] = check_J_formula(row)
        if 'Jfs' not in row:
            record['Jfs'] = None
            record['Jfs_reason'] = (
                f'{file_name} does not record Jfs for its trials '
                '(this stage\'s own source script never computed a joint FS objective).')
        normalized.append(record)
    return normalized


def lowest_recorded(normalized_rows, metric):
    """The single trial with the lowest recorded value of `metric`
    within these rows (expected to be one file's own rows) -- an
    explicitly per-file minimum, never a cross-file joint optimum."""
    files = {r['source_file'] for r in normalized_rows}
    if len(files) > 1:
        raise TraceError('lowest_recorded requires records from one source file only.')
    candidates = [r for r in normalized_rows
                  if r.get(metric) is not None and _is_finite_number(r.get(metric))]
    if not candidates:
        return None
    best = min(candidates, key=lambda r: r[metric])
    scope = next(iter(files))
    return dict(
        trial_index=best['trial_index'], source_file=best['source_file'], metric=metric,
        value=best[metric],
        label=f'lowest recorded {metric} within {scope} only (not a cross-file joint optimum)')


def validate_report_settings(docx, include_reportfinal):
    """Shared strict-bool + cross-field validation for the two optional
    report-settings flags -- used by both this module's own
    load_calibration_trace_package (the CLI/library config) and
    backend.calibration_trace_catalog (the operator catalog's per-entry
    settings), so the two surfaces share one validation contract instead
    of two independently-maintained copies that can drift (Codex's 448
    review: the catalog already rejected include_reportfinal=True without
    docx=True, but this shared loader still silently accepted it).

    Same bool-strictness convention as a1_archived_workflow.py's own
    xlsx/docx keys (Codex's 386 review): a bare `if docx` on an
    unvalidated value would accept a non-empty string/list/dict as
    truthy. Raises TraceError; a caller needing a different exception
    type (e.g. the catalog's own CalibrationTraceCatalogError) should
    catch and re-raise with its own wording -- this function's own
    contract is the rule, not the exception type."""
    if type(docx) is not bool:
        raise TraceError(f'docx must be a plain boolean (true/false), not {docx!r}.')
    if type(include_reportfinal) is not bool:
        raise TraceError(f'include_reportfinal must be a plain boolean (true/false), not {include_reportfinal!r}.')
    if include_reportfinal and not docx:
        raise TraceError('include_reportfinal is true but docx is not -- include_reportfinal only '
                          'applies when docx is also true.')


def load_calibration_trace_package(config):
    """config: {'case_id': ..., 'directory': str, 'expected_sha256': {filename: hex, ...}}.
    Loads and normalizes all five required files; refuses a wrong
    case_id, a missing/extra file declaration, or any file that fails
    load_trace_file's own checks."""
    if config.get('case_id') != CASE_ID:
        raise TraceError(
            f'Wrong case_id {config.get("case_id")!r}; this package is {CASE_ID!r} '
            '(a GeoStudio 12-point calibration package, distinct from the A1 flume case).')
    directory = Path(config['directory'])
    expected = config.get('expected_sha256', {})
    missing = set(REQUIRED_FILES) - set(expected)
    if missing:
        raise TraceError(f'Config missing expected_sha256 for: {sorted(missing)}')
    extra = set(expected) - set(REQUIRED_FILES)
    if extra:
        raise TraceError(f'Config declares unexpected files not part of this package: {sorted(extra)}')
    validate_report_settings(config.get('docx', False), config.get('include_reportfinal', False))

    files = {}
    all_rows = []
    max_j_diff = 0.0
    for name in REQUIRED_FILES:
        rows, digest = load_trace_file(directory / name, expected[name])
        normalized = normalize_trace_file(name, rows, digest)
        files[name] = normalized
        all_rows.extend(normalized)
        max_j_diff = max(max_j_diff, max(r['J_formula_difference'] for r in normalized))

    lowest_J_by_file = {name: lowest_recorded(rows, 'J') for name, rows in files.items()}
    lowest_Jfs_by_file = {name: lowest_recorded(rows, 'Jfs') for name, rows in files.items()
                          if any(r['Jfs'] is not None for r in rows)}

    return dict(
        schema=SCHEMA,
        case_id=CASE_ID,
        directory=str(directory),
        total_trials=len(all_rows),
        files_in_order=list(REQUIRED_FILES),
        max_J_formula_difference=max_j_diff,
        lowest_recorded_J_by_file=lowest_J_by_file,
        lowest_recorded_Jfs_by_file=lowest_Jfs_by_file,
        files=files,
        units_note=(
            'Parameter and metric units (THS/MW/KS/rmse*/bias*/maxabs*/fs_*/Jfs/etc.) are recorded '
            'exactly as the source scripts stored them; this project has not independently established '
            'or converted any of them. "cpu" is a source-recorded field, not a benchmark performed by '
            'this project. "J"/"Jfs" are each a single source-defined scalar objective, not a physical '
            'quantity with known units.'
        ),
    )


_CSV_SKIP_FIELDS = {'rmse_pt'}  # vector field; written to JSON only, not flattened into the CSV


def _write_csv(path, rows, skip_fields=_CSV_SKIP_FIELDS):
    fieldnames = [k for k in rows[0].keys() if k not in skip_fields]
    with open(path, 'w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in fieldnames})


def build_trace_overview_figure(package):
    """One row per source file, with independent J/Jfs axes.

    Plot stored values in recorded order. Never renormalize objectives or
    share objective scales across files; J and Jfs have different meanings.
    The caller owns the returned figure and must close it.
    """
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    names = package['files_in_order']
    fig, axes = plt.subplots(len(names), 2, figsize=(11, 2.6 * len(names)),
                             squeeze=False)
    try:
        for index, name in enumerate(names):
            rows = package['files'][name]
            j_ax, jfs_ax = axes[index]
            j_ax.plot([r['trial_index'] for r in rows], [r['J'] for r in rows],
                      marker='o', markersize=4)
            j_ax.set_title(f'{name} — stored J', fontsize=10)
            j_ax.set_ylabel('J (source units unverified)')
            jfs_rows = [r for r in rows if r['Jfs'] is not None]
            jfs_ax.set_title(f'{name} — stored Jfs', fontsize=10)
            if jfs_rows:
                jfs_ax.plot([r['trial_index'] for r in jfs_rows],
                            [r['Jfs'] for r in jfs_rows], marker='s', markersize=4,
                            color='tab:orange')
                jfs_ax.set_ylabel('Jfs (source normalization)')
            else:
                jfs_ax.text(.5, .5, 'Jfs not recorded in this file',
                            ha='center', va='center', transform=jfs_ax.transAxes)
                jfs_ax.set_yticks([])
            for ax in (j_ax, jfs_ax):
                ax.set_xlabel('Recorded trial index (within this file)')
                ax.grid(alpha=.2)
        fig.suptitle('Archived calibration trials — stored values; no new solve', fontsize=13)
        fig.text(.5, .012,
                 'Independent axes: do not compare J with Jfs or rank across files.\n'
                 'Jfs normalization is source-defined and may change through the recorded trial history.',
                 ha='center', fontsize=9)
        fig.tight_layout(rect=(0, .045, 1, .965))
        return fig
    except Exception:
        plt.close(fig)
        raise


def _write_overview_plot(path, package):
    fig = build_trace_overview_figure(package)
    import matplotlib.pyplot as plt

    try:
        fig.savefig(path, dpi=120)
    finally:
        plt.close(fig)


def build_and_save_trace_report(config, output):
    """Load+normalize the package, then write trace_report.json, one
    CSV per source file, and one overview PNG into a fresh `output`
    directory (refuses an existing target or one overlapping the
    source directory, via the same new_output guard every other
    archived workflow in this project already uses). When config's
    strictly-boolean `docx` is true, also writes trial_tables.docx
    (validation.calibration_trace_report): the recorded-trial table for
    cal12_log.json/calfs_log.json/calfs2_log.json, plus (when the
    separate strictly-boolean `include_reportfinal` is also true)
    reportfinal.py's own hand-curated cross-file KS sweep -- see that
    module's own docstring for exactly what each table reproduces. The
    same `docx` request also writes score_companion.json/.csv (Codex's
    448 review): one inspectable row per trial -- (source_file,
    trial_index), which view/formula scored it, the score itself, and
    its own normalization denominators where applicable -- built from
    the identical build_score_companion_rows the docx tables themselves
    call, so this export and the Word tables cannot drift apart. Neither
    the raw J/Jfs fields above nor the 43 recorded trial histories are
    touched by this: the companion is a read-only derived view.

    Per Codex's 442 review: a requested `docx` is checked for readiness
    (`require_docx`) BEFORE `new_output` creates anything on disk --
    same readiness-before-output discipline as
    `a1_archived_workflow.build_and_save_report`'s own xlsx/docx checks
    -- so a missing optional python-docx dependency fails cleanly here,
    before trace_report.json/the five CSVs/the overview PNG are
    written, rather than partway through, after they already exist. Per
    Codex's follow-up 448 review: the companion's own pure validation
    (build_score_companion_rows -- unsupported file names, zero/non-
    finite denominators or scores) runs here too, BEFORE `new_output`,
    for the same reason -- not after trace_report.json/the CSVs/the PNG
    already exist, which would leave a partial, inconsistent output on
    a failure that has nothing to do with those three files at all."""
    package = load_calibration_trace_package(config)
    docx = config.get('docx', False)
    include_reportfinal = config.get('include_reportfinal', False)
    if docx:
        require_docx()
        from validation.calibration_trace_report import build_score_companion_rows, build_trial_tables_report
        companion_rows = build_score_companion_rows(package, include_reportfinal=include_reportfinal)
    output = new_output(output, source=Path(config['directory']))
    write_json(output / 'trace_report.json', package)
    for name, rows in package['files'].items():
        _write_csv(output / name.replace('.json', '.csv'), rows)
    _write_overview_plot(output / 'trace_overview.png', package)
    if docx:
        build_trial_tables_report(package, output / 'trial_tables.docx',
                                  include_reportfinal=include_reportfinal)
        write_json(output / 'score_companion.json', companion_rows)
        if companion_rows:
            _write_csv(output / 'score_companion.csv', companion_rows, skip_fields={'denominators'})
    return package, output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True,
                        help='JSON config: {"case_id", "directory", "expected_sha256": {...}}.')
    parser.add_argument('--output', required=True,
                        help='Output directory; must not already exist, and must not overlap '
                             'the source directory.')
    args = parser.parse_args(argv)
    config = json.loads(Path(args.config).read_text())
    package, output = build_and_save_trace_report(config, args.output)
    print(json.dumps(dict(
        output=str(output),
        case_id=package['case_id'],
        total_trials=package['total_trials'],
        max_J_formula_difference=package['max_J_formula_difference'],
    ), indent=2))


if __name__ == '__main__':
    main()
