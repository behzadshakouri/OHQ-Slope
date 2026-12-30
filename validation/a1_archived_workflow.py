"""Shared archived-analysis workflow: composes the already-accepted A1
audits (calibration objective, hydrology protocol, FS protocol) over ONE
trusted completed run into one workflow report and CLI.

Bounded v1, per the end-to-end completion contract
(docs/plans/end_to_end_delivery_map.md): audits ONLY already-completed
reference histories. Never calls backend.workflow's live execution
branches, never starts a new solve/optimizer/native run, and never
invents a new statistic -- it only calls each accepted module's own
run_task/writers and reports their own fields back unchanged. A stage
succeeding in software (its Python call returning without raising, AND
-- for calibration_objective, the only composed stage with its own
internal status field -- not itself reporting a backend failure) is
tracked separately from that stage's own scientific pass/fail criteria
(hydrology's source_pass_fit/source_pass_held_out, FS's by-period
passed); a software success never turns a retained source-criterion
failure into a pass, and a stage failure is recorded, never hidden or
reported as completion.

Per Codex's 310/312 review: execution completeness is tracked explicitly
(all_stages_completed/criteria_evaluated_count/coverage_gaps) so that
all_known_source_criteria_pass is True ONLY when every stage completed
AND every expected sensor/period slot (hydro.SENSORS x {fit,held_out},
fsprot.PERIOD_ORDER) was actually evaluated with a bool/None value --
never merely because *something* was evaluated. A known failure is
always surfaced as False regardless of coverage elsewhere (never hidden
behind an unrelated gap); otherwise incomplete coverage reads as None
(incomplete/unknown), never as a fabricated pass. The config rejects any
unsupported key (seismic included) before any stage runs or output is
created; each named calibration stage's model_variant/through_h_inclusive
binding is enforced, not merely trusted; each stage's own exported
subfolder artifacts are verified identical to the already-computed
consolidated report (same resolved config, with the default bootstrap
seed itself made explicit, never left implicit); and the top-level
manifest is written only after every export -- subfolder artifacts AND
the root markdown summary -- has actually succeeded.
"""
import argparse
import json
from pathlib import Path

from validation import a1_calibration_objective as calib
from validation import a1_fs_protocol as fsprot
from validation import a1_hydrology_protocol as hydro
from validation.a1_report_lib import require_docx
from validation.a1_report_writer import write_public_report
from validation.a1_workbook import FILENAME as WORKBOOK_FILENAME, write_validation_workbook
from validation.case_report import _load_openpyxl, load_run
from validation.external_cases import A1_CASE, new_output
from validation.reference_history import write_json

SCHEMA = 'ohq-slope.a1-archived-workflow.v1'
CALIBRATION_STAGE_NAMES = ('full_26h', 'split_20h')
_CALIBRATION_STAGE_BINDING = {'full_26h': ('full_raw', 26), 'split_20h': ('split_raw', 20)}
_TOP_LEVEL_CONFIG_KEYS = {'case_id', 'run', 'calibration_stages', 'bootstrap_seed', 'analytical_csv',
                          'analytical_csv_expected_sha256', 'supplemental_reference', 'xlsx', 'docx'}
# The four stages a full narrative Word report needs populated and 'ok' -- identical to
# a1_workbook.write_validation_workbook's own `required` set, and to every stage
# a1_report_context.load_report_context re-verifies; kept as its own named constant here
# (rather than importing a private name from either module) since the two coincide by the
# word report's own actual data dependency, not because one module defers to the other's list.
_DOCX_REQUIRED_STAGES = ('calibration_objective_full_26h', 'calibration_objective_split_20h',
                          'hydrology_protocol', 'fs_protocol')
_CALIBRATION_ENTRY_KEYS = {'model_variant', 'through_h_inclusive', 'candidate_u',
                           'parameter_provenance', 'candidate_parameters'}
# The fixed, named set of source criteria this workflow knows how to check -- read from
# each accepted module's own constant, never duplicated by hand, so a future change to
# either module's own sensor/period set is reflected here automatically.
EXPECTED_HYDROLOGY_SENSORS = tuple(hydro.SENSORS)
EXPECTED_HYDROLOGY_TAGS = ('source_pass_fit', 'source_pass_held_out')
EXPECTED_FS_PERIODS = tuple(fsprot.PERIOD_ORDER)
EXPECTED_CRITERIA_COUNT = len(EXPECTED_HYDROLOGY_SENSORS) * len(EXPECTED_HYDROLOGY_TAGS) + len(EXPECTED_FS_PERIODS)


def _reject_unsupported_keys(mapping, allowed, label):
    unsupported = sorted(set(mapping) - allowed)
    if unsupported:
        raise ValueError(f'{label} declares unsupported key(s) {unsupported}; only {sorted(allowed)} '
                          f'are supported. This bounded v1 has no seismic, solver, or backend-override option '
                          f'of any kind -- an unrecognised key is rejected, never silently ignored.')


def validate_config(config):
    """Rejects, before any stage runs or output is created, anything this
    bounded v1 does not implement -- a seismic_load key included, since
    the end-to-end contract forbids a silently-ignored unsupported
    request. Also enforces the fixed full_26h->(full_raw,26) and
    split_20h->(split_raw,20) name bindings exactly, so a config cannot
    mislabel one spec under the other's name.

    Public (per Codex's 324 review): a pure, side-effect-free shape check
    with no file I/O, no stage execution, and no scoring -- deliberately
    reusable as a catalog/listing PREFLIGHT (backend.archived_catalog),
    so an entry whose workflow_config is structurally broken (missing a
    calibration stage, or carrying an unsupported key such as
    seismic_load) is caught and reported unavailable before a job is ever
    queued, not only when the workflow finally runs."""
    _reject_unsupported_keys(config, _TOP_LEVEL_CONFIG_KEYS, 'Workflow config')
    if type(config.get('xlsx', False)) is not bool:
        # Codex's 386 review: a bare `if xlsx` on an unvalidated value accepts
        # the STRING 'false' (truthy!) as a request to export, and an empty
        # list/dict as a silent no-export -- exact bool, checked here before
        # any stage runs, closes that off for both the CLI (JSON config) and
        # any other caller.
        raise ValueError(f"xlsx must be a plain boolean (true/false), not {config['xlsx']!r}.")
    if type(config.get('docx', False)) is not bool:
        # Same bool-strictness bug class 386 found for xlsx, closed here before docx
        # ever reaches build_and_save_report.
        raise ValueError(f"docx must be a plain boolean (true/false), not {config['docx']!r}.")
    fsprot.check_analytical_identity_shape(config.get('analytical_csv'), config.get('analytical_csv_expected_sha256'),
                                            config.get('supplemental_reference'), 'Workflow config')
    declared = config.get('calibration_stages', {})
    missing, extra = set(CALIBRATION_STAGE_NAMES) - set(declared), set(declared) - set(CALIBRATION_STAGE_NAMES)
    if missing or extra:
        raise ValueError(f'calibration_stages must declare exactly {sorted(CALIBRATION_STAGE_NAMES)}; '
                          f'missing {sorted(missing)}, unexpected {sorted(extra)}.')
    for name, entry in declared.items():
        _reject_unsupported_keys(entry, _CALIBRATION_ENTRY_KEYS, f'calibration_stages[{name!r}]')
        expected_variant, expected_window = _CALIBRATION_STAGE_BINDING[name]
        if entry.get('model_variant') != expected_variant or entry.get('through_h_inclusive') != expected_window:
            raise ValueError(
                f"calibration_stages[{name!r}] must use model_variant={expected_variant!r}, "
                f"through_h_inclusive={expected_window!r} (that name's fixed binding); got "
                f"model_variant={entry.get('model_variant')!r}, "
                f"through_h_inclusive={entry.get('through_h_inclusive')!r}.")


def _run_stage(name, fn, config):
    """A stage failure is recorded as stage_failed, never raised past this
    point and never silently treated as success -- whether it raises one
    of the same domain-validation errors each module's own CLI already
    catches, OR (calibration_objective only) returns normally but with
    its own internal status != 'ok' (a backend/solver failure the module
    itself already detects and scores via a fallback loss, without
    raising). Either way the stage's own report/diagnostic is kept (not
    discarded) for whichever fields are still meaningful. Anything else
    (a genuine bug) is not caught here and must crash the workflow
    loudly."""
    try:
        report = fn(config)
    except (OSError, ValueError, KeyError) as exc:
        return dict(stage=name, status='stage_failed', report=None,
                     error=f'{type(exc).__name__}: {exc}')
    if isinstance(report, dict) and 'status' in report and report['status'] != 'ok':
        return dict(stage=name, status='stage_failed', report=report,
                     error=f"Backend-reported failure (status={report['status']!r}): "
                           f"{report.get('detail', 'no detail')}")
    return dict(stage=name, status='ok', report=report, error=None)


def run_workflow(config):
    """config: case_id (optional, defaults to A1_CASE), run (one completed
    normalized-history folder shared by every stage), calibration_stages
    (a dict with EXACTLY CALIBRATION_STAGE_NAMES as keys, each
    {model_variant, through_h_inclusive, candidate_u, and optionally
    parameter_provenance/candidate_parameters} bound to that name's fixed
    spec -- see _CALIBRATION_STAGE_BINDING), and optionally bootstrap_seed
    (passed through to the hydrology stage; defaults to hydro.BOOTSTRAP_
    SEED, recorded explicitly in stage_configs either way) and optionally
    analytical_csv (passed through to the fs_protocol stage unchanged --
    see fsprot.paper_analytical_statistics; a comparison of two pieces of
    already-published reference data, never this workflow's own
    candidate series, and deliberately kept out of the 12-criterion
    all_known_source_criteria_pass baseline -- see _scientific_summary's
    own separate paper_analytical_0_26 field) and, when analytical_csv is
    configured, optionally analytical_csv_expected_sha256 -- now also
    passed through to the fs_protocol stage itself, which verifies it
    BEFORE scoring (Codex's A37/362 review: previously accepted here but
    never actually read back out of stage_configs, so a wrong pin was
    silently ignored; see a1_fs_protocol.py's module docstring) -- AND
    separately cross-verified below against what fs_protocol actually
    computed, so a file substituted after a caller's own identity
    snapshot was taken (Codex 350 finding 2) fails loudly here too,
    never only relying on that caller's own separate bookkeeping (this
    second check is now redundant in the normal case, since the stage
    itself already refuses a mismatch, but kept as deliberate defense in
    depth). Or, instead of analytical_csv, optionally
    supplemental_reference (the full versioned descriptor; mutually
    exclusive with analytical_csv, see a1_fs_protocol.source_fs_protocol
    and validation.analytical_reference) -- reused by both the standalone
    and shared routes so they bind the same source case/units/purpose/
    hash. Also optionally xlsx (a plain bool, default False; any other
    type is rejected here, not silently truthiness-tested): when True,
    build_and_save_report also writes the one nine-sheet A1 source-
    comparison workbook (validation.a1_workbook.write_validation_
    workbook). openpyxl is an optional dependency (case_report.py's own
    --xlsx pattern): a baseline run (xlsx not requested) must keep
    working with it uninstalled, and a requested-but-unavailable export
    fails loudly before any output is created, never silently finishing
    without the requested file. No other key is accepted
    (see validate_config): a seismic or any other unsupported request is
    rejected here, before any stage runs.

    Independently hash-verifies `run` up front (load_run, the same check
    every stage module repeats internally) so a provenance mismatch
    between that and what a stage reports is caught as an internal
    consistency bug, not silently accepted. Returns `stage_configs`: the
    exact, resolved (defaults made explicit) config each stage ran with,
    reused unchanged by build_and_save_report so a stage's own exported
    artifacts can never silently use a different seed/config than this
    consolidated report."""
    validate_config(config)
    case_id = config.get('case_id', A1_CASE)
    run_dir = str(Path(config['run']).resolve())
    manifest, _ = load_run(run_dir)
    if manifest['case_id'] != case_id:
        raise ValueError(f"Case id mismatch: workflow expects {case_id!r}, run has {manifest['case_id']!r}.")
    expected_hash = manifest['history_sha256']

    stage_configs = {f'calibration_objective_{name}': dict(config['calibration_stages'][name],
                                                             case_id=case_id, run=run_dir)
                      for name in CALIBRATION_STAGE_NAMES}
    stage_configs['hydrology_protocol'] = dict(
        case_id=case_id, run=run_dir, bootstrap_seed=config.get('bootstrap_seed', hydro.BOOTSTRAP_SEED))
    stage_configs['fs_protocol'] = dict(
        case_id=case_id, run=run_dir, analytical_csv=config.get('analytical_csv'),
        analytical_csv_expected_sha256=config.get('analytical_csv_expected_sha256'),
        supplemental_reference=config.get('supplemental_reference'))

    stage_functions = {**{f'calibration_objective_{name}': calib.run_task for name in CALIBRATION_STAGE_NAMES},
                        'hydrology_protocol': hydro.run_task, 'fs_protocol': fsprot.run_task}
    stages = [_run_stage(name, fn, stage_configs[name]) for name, fn in stage_functions.items()]

    mismatches = [s['stage'] for s in stages if s['status'] == 'ok' and
                  (s['report']['case_id'] != case_id or s['report']['history_sha256'] != expected_hash)]
    if mismatches:
        raise ValueError(f'Internal consistency failure: stage(s) {mismatches} reported a case_id/history_sha256 '
                          f'that does not match the independently loaded run {run_dir!r}.')

    expected_analytical_sha256 = config.get('analytical_csv_expected_sha256')
    if expected_analytical_sha256 is not None:
        fs_stage = next(s for s in stages if s['stage'] == 'fs_protocol')
        if fs_stage['status'] == 'ok':
            computed = fs_stage['report']['protocol'].get('paper_analytical_0_26')
            actual_sha256 = computed['source_sha256'] if computed is not None else None
            if actual_sha256 != expected_analytical_sha256:
                raise ValueError(
                    f'Internal consistency failure: fs_protocol computed paper_analytical_0_26 against a '
                    f'source whose sha256 is {actual_sha256!r}, but this config pinned '
                    f'analytical_csv_expected_sha256={expected_analytical_sha256!r}. Refusing to silently '
                    f'score against a file whose content no longer matches what was pinned when this job '
                    f'was queued; re-resolve/re-submit if this change is expected.')

    return dict(schema=SCHEMA, mode='archived_history_workflow_audit_not_candidate_simulation',
                case_id=case_id, run=run_dir, run_backend=manifest['backend'], history_sha256=expected_hash,
                stage_configs=stage_configs,
                software_stage_status={s['stage']: dict(status=s['status'], error=s['error']) for s in stages},
                stage_reports={s['stage']: s['report'] for s in stages},
                scientific_summary=_scientific_summary(
                    stages, analytical_requested=stage_configs['fs_protocol'].get('analytical_csv') is not None
                    or stage_configs['fs_protocol'].get('supplemental_reference') is not None))


def _scientific_summary(stages, analytical_requested=False):
    """Pulls each stage's OWN pass/fail/loss fields through unchanged --
    never a new threshold or recomputed statistic. calibration_objective
    reports a fixed-parameter RMSE/loss audit with no pass/fail criterion
    of its own, so none is invented here (a backend-failed calibration
    stage keeps whatever loss/detail it still reported, per Codex's 312
    review, rather than discarding it). hydrology_protocol and
    fs_protocol each already declare explicit booleans; those are
    collected as-is, including every failure and every undefined (None)
    criterion.

    paper_analytical_0_26 is reported as its own always-visible field,
    `enabled` true/false, deliberately NEVER folded into
    criteria_evaluated_count/EXPECTED_CRITERIA_COUNT/
    all_known_source_criteria_pass: per Codex's 342/346 review, the
    existing 12-criterion baseline must stay completely unchanged
    whether or not a supplement is configured, and an enabled
    supplement's own failure must never be hidden behind, or silently
    merged into, that aggregate pass/fail -- it is always its own
    separate, explicit state. `analytical_requested` (the caller's own
    record of whether analytical_csv was configured, since a failed
    fs_protocol stage has no report to read paper_analytical_0_26 back
    from) keeps `enabled` True even when the stage could not run, with
    every other field None -- a requested-but-unevaluated supplement
    must never silently read the same as "never configured" (Codex's
    358 review). Defaults to False so every pre-existing direct caller
    of this function, across ~20 tests that predate this parameter,
    keeps its exact prior behavior unchanged.

    overall_pass_including_enabled_supplement is a SEPARATE tri-state
    aggregate, also per Codex's 358 review: all_known_source_criteria_
    pass answers only the 12-criterion baseline, by design (see above),
    so a caller reading JUST that field cannot tell an enabled-and-
    failing supplement apart from one that passed or was never
    configured. This field folds both together -- False if either the
    baseline or an enabled supplement is False, True only if the
    baseline is True AND (no supplement is enabled OR it passed), None
    otherwise (incomplete, never a fabricated pass) -- so a caller that
    wants one bottom-line answer has one, without changing what the
    baseline field itself means.

    pooled_fit_residual_normality (None unless hydrology_protocol
    completed) passes through a1_hydrology_protocol's own pooled fit-period
    Shapiro-normality diagnostic (n/mean/sd/available/shapiro_p, plus
    reason when unavailable) unchanged -- like paper_analytical_0_26, a
    read-only diagnostic the source script itself never thresholds into a
    pass/fail, so none is invented here either; never tracked into
    criteria_evaluated/all_known_source_criteria_pass. shapiro_p is None
    and available is False on a host without a working scipy (Codex's 362
    review) -- n/mean/sd need no scipy and are always reported regardless.

    Per Codex's 312 review: all_known_source_criteria_pass is True ONLY
    when every stage completed AND every expected sensor/period slot
    (EXPECTED_HYDROLOGY_SENSORS x EXPECTED_HYDROLOGY_TAGS, EXPECTED_FS_
    PERIODS) was actually present with a bool/None value -- a nonzero
    criteria_evaluated_count is not by itself sufficient; a missing,
    extra, or malformed slot is a coverage_gaps entry. A known failure
    (an explicit False among what WAS evaluated) always makes the result
    False, regardless of a coverage gap elsewhere -- a retained failure
    is never hidden behind an unrelated incompleteness. Otherwise,
    incomplete coverage reads as None (incomplete/unknown), never True."""
    by_stage = {s['stage']: s for s in stages}
    summary = dict(calibration_objective={}, hydrology_protocol={}, fs_protocol={},
                    paper_analytical_0_26=dict(enabled=False), pooled_fit_residual_normality=None)
    failing, undefined, gaps = [], [], []
    criteria_evaluated = 0

    def _track(tag, value):
        nonlocal criteria_evaluated
        criteria_evaluated += 1
        if value is False:
            failing.append(tag)
        elif value is None:
            undefined.append(tag)
        elif value is not True:
            gaps.append(f'{tag}: value {value!r} is not bool/None')

    for name in CALIBRATION_STAGE_NAMES:
        stage = by_stage[f'calibration_objective_{name}']
        if stage['status'] == 'ok':
            report = stage['report']
            summary['calibration_objective'][name] = dict(
                status=report['status'], pooled_rmse_kPa=report['pooled_rmse_kPa'], loss=report['loss'])
        else:
            entry = dict(status='stage_failed')
            if stage['report'] is not None:
                entry['loss'] = stage['report'].get('loss')
                entry['detail'] = stage['report'].get('detail')
            summary['calibration_objective'][name] = entry

    hydrology = by_stage['hydrology_protocol']
    if hydrology['status'] != 'ok':
        gaps.append('hydrology_protocol: stage did not complete')
    else:
        by_sensor = hydrology['report']['protocol']['by_sensor']
        missing = set(EXPECTED_HYDROLOGY_SENSORS) - set(by_sensor)
        extra = set(by_sensor) - set(EXPECTED_HYDROLOGY_SENSORS)
        if missing:
            gaps.append(f'hydrology_protocol: missing sensor(s) {sorted(missing)}')
        if extra:
            gaps.append(f'hydrology_protocol: unexpected sensor(s) {sorted(extra)}')
        for sensor in EXPECTED_HYDROLOGY_SENSORS:
            entry = by_sensor.get(sensor)
            if entry is None:
                continue
            values = {}
            for tag in EXPECTED_HYDROLOGY_TAGS:
                if tag not in entry:
                    gaps.append(f'hydrology_protocol.{sensor}.{tag}: missing')
                else:
                    values[tag] = entry[tag]
            if len(values) == len(EXPECTED_HYDROLOGY_TAGS):
                summary['hydrology_protocol'][sensor] = dict(source_pass_fit=values['source_pass_fit'],
                                                               source_pass_held_out=values['source_pass_held_out'])
                _track(f'hydrology_protocol.{sensor}.fit', values['source_pass_fit'])
                _track(f'hydrology_protocol.{sensor}.held_out', values['source_pass_held_out'])
        # Pooled across sensors, not per-sensor like by_sensor above -- a
        # read-only diagnostic (validate.py never thresholds it into a
        # pass/fail), so never tracked/_track-ed into criteria_evaluated or
        # all_known_source_criteria_pass, same as calibration_objective's own
        # loss/pooled_rmse_kPa fields.
        summary['pooled_fit_residual_normality'] = hydrology['report']['protocol'].get(
            'pooled_fit_residual_normality')

    fs = by_stage['fs_protocol']
    if fs['status'] != 'ok':
        gaps.append('fs_protocol: stage did not complete')
        if analytical_requested:
            # Requested (configured) but the stage that would have scored it
            # never ran -- enabled must survive this, with every other field
            # None (undefined, not a fabricated pass or a silent disable).
            summary['paper_analytical_0_26'] = dict(enabled=True, passed=None, n=None, rmse=None,
                max_rel_pct=None, source_sha256=None, source_path=None)
    else:
        by_period = fs['report']['protocol']['by_period']
        missing = set(EXPECTED_FS_PERIODS) - set(by_period)
        extra = set(by_period) - set(EXPECTED_FS_PERIODS)
        if missing:
            gaps.append(f'fs_protocol: missing period(s) {sorted(missing)}')
        if extra:
            gaps.append(f'fs_protocol: unexpected period(s) {sorted(extra)}')
        for period in EXPECTED_FS_PERIODS:
            entry = by_period.get(period)
            if entry is None:
                continue
            if 'passed' not in entry:
                gaps.append(f'fs_protocol.{period}.passed: missing')
                continue
            summary['fs_protocol'][period] = dict(passed=entry['passed'])
            _track(f'fs_protocol.{period}.passed', entry['passed'])
        # Deliberately separate from by_period/EXPECTED_FS_PERIODS above: a
        # comparison of two pieces of published reference data, never this
        # workflow's own candidate series, so it has no archived-FS-variant
        # cross-check and is never folded into criteria_evaluated/failing/
        # all_known_source_criteria_pass (see this function's own docstring).
        pa = fs['report']['protocol'].get('paper_analytical_0_26')
        if pa is not None:
            summary['paper_analytical_0_26'] = dict(enabled=True, passed=pa['passed'], n=pa['n'],
                rmse=pa['rmse'], max_rel_pct=pa['max_rel_pct'], source_sha256=pa['source_sha256'],
                source_path=pa['source_path'])

    all_stages_completed = all(s['status'] == 'ok' for s in stages)
    full_expected_coverage = not gaps and criteria_evaluated == EXPECTED_CRITERIA_COUNT
    if failing:
        all_pass = False  # a known failure is never hidden behind an unrelated coverage gap
    elif all_stages_completed and full_expected_coverage:
        all_pass = True
    else:
        all_pass = None  # incomplete/unknown -- never a fabricated pass

    pa_enabled = summary['paper_analytical_0_26']['enabled']
    pa_passed = summary['paper_analytical_0_26'].get('passed') if pa_enabled else None
    if all_pass is False or (pa_enabled and pa_passed is False):
        overall_pass = False  # either half failing fails the whole, regardless of the other
    elif all_pass is True and (not pa_enabled or pa_passed is True):
        overall_pass = True
    else:
        overall_pass = None  # incomplete/unknown on at least one half -- never a fabricated pass

    return dict(all_stages_completed=all_stages_completed, criteria_evaluated_count=criteria_evaluated,
                expected_criteria_count=EXPECTED_CRITERIA_COUNT, coverage_gaps=gaps,
                known_failing_source_criteria=sorted(failing), undefined_source_criteria=sorted(undefined),
                all_known_source_criteria_pass=all_pass,
                overall_pass_including_enabled_supplement=overall_pass, **summary)


def _assert_disjoint_from_config(output, config_path, run_dir):
    output, config_path, run_dir = Path(output).resolve(), Path(config_path).resolve(), Path(run_dir).resolve()
    for other, label in ((config_path, '--config file'), (run_dir, 'run folder')):
        if output == other or other in output.parents or output in other.parents:
            raise ValueError(f'Output directory and the {label} must be disjoint.')


def build_and_save_report(config, output):
    """Writes each already-ok stage's OWN full artifact set (CSV/markdown/
    plot) into a disjoint stage subfolder FIRST -- reusing each accepted
    module's own writer, never a new exporter, gated on that stage's own
    software_stage_status (never on "is the report object None", since a
    backend-reported calibration failure still carries a report) -- then
    writes the root exports (effective_config.json, workflow_summary.md)
    and the consolidated workflow_report.json manifest LAST of all,
    strictly after every subfolder export AND the root summary have
    actually succeeded. This ordering means a failure anywhere in export
    can never leave behind a workflow_report.json claiming a status that
    was not actually finished producing. hydrology_protocol/fs_protocol's
    own subfolder writers necessarily recompute (they have no "write an
    already-computed report" entrypoint of their own) -- using the
    IDENTICAL resolved stage_configs this function's own run_workflow
    call already used, and the result is verified byte-for-byte identical
    to the already-computed consolidated report before being trusted.

    config's xlsx (validated strictly boolean by validate_config, via
    run_workflow below) additionally writes the one nine-sheet A1 source-
    comparison workbook (validation.a1_workbook.write_validation_
    workbook) into the root output folder. openpyxl is probed for
    readiness immediately when requested, before new_output creates
    anything, so a missing optional dependency leaves nothing behind
    (case_report.py's own --xlsx pattern); the workbook itself is then
    written before workflow_report.json (the terminal completed
    manifest), so a later failure there can never leave behind a
    manifest claiming a requested export that was not actually
    produced.

    config's docx (same strict-bool validation) mirrors this exactly for
    the narrative Word report: python-docx readiness is probed (require_
    docx) before new_output creates anything, the report is written into
    its own docx/ subfolder (a1_report_writer.write_public_report, which
    re-verifies this same already-computed report's provenance via
    a1_report_context.load_report_context -- never a second scoring
    pass) only once _DOCX_REQUIRED_STAGES are all 'ok' (silently
    not_exported_stage_failed otherwise, same as the workbook), and
    before workflow_report.json."""
    report = run_workflow(config)
    xlsx = config.get('xlsx', False)  # already strictly bool-checked by validate_config, inside run_workflow above
    docx_requested = config.get('docx', False)  # already strictly bool-checked by validate_config, inside run_workflow above
    if xlsx:
        _load_openpyxl()  # readiness before any output exists: fail now, create nothing (case_report.py's own pattern)
    if docx_requested:
        require_docx()  # same readiness-before-output discipline, for the optional python-docx package
    run_dir = Path(config['run']).resolve()
    output = new_output(output, source=run_dir)
    stage_configs = report['stage_configs']
    artifact_locations, export_status = {}, {}

    for name in CALIBRATION_STAGE_NAMES:
        stage = f'calibration_objective_{name}'
        if report['software_stage_status'][stage]['status'] != 'ok':
            artifact_locations[stage], export_status[stage] = None, 'not_exported_stage_failed'
            continue
        sub = output/stage
        sub.mkdir()
        write_json(sub/'report.json', report['stage_reports'][stage])
        artifact_locations[stage], export_status[stage] = f'{stage}/report.json', 'exported'

    for stage, module in (('hydrology_protocol', hydro), ('fs_protocol', fsprot)):
        if report['software_stage_status'][stage]['status'] != 'ok':
            artifact_locations[stage], export_status[stage] = None, 'not_exported_stage_failed'
            continue
        rerun_report, _ = module.build_and_save_report(stage_configs[stage], output/stage)
        if rerun_report != report['stage_reports'][stage]:
            raise ValueError(f'Internal consistency failure: the {stage} subfolder export does not match the '
                              f'already-computed consolidated report for the identical resolved config.')
        artifact_locations[stage], export_status[stage] = f'{stage}/', 'exported'

    if xlsx:
        # Same "skip, never raise, if any required stage did not complete"
        # discipline as the per-stage loops above -- write_validation_workbook
        # itself refuses a report where any of its four required stages isn't
        # 'ok' (regardless of scientific pass/fail), so that check is made
        # here FIRST, before calling it, exactly like every other exporter in
        # this function: a genuine stage/software failure must surface once,
        # as execute()'s own RuntimeError, never twice over, as a second,
        # workbook-shaped exception from build_and_save_report itself.
        workbook_required_stages = ('calibration_objective_full_26h', 'calibration_objective_split_20h',
                                     'hydrology_protocol', 'fs_protocol')  # a1_workbook.write_validation_workbook's own `required`
        if all(report['software_stage_status'][stage]['status'] == 'ok' for stage in workbook_required_stages):
            write_validation_workbook(output, report)
            artifact_locations['workbook'], export_status['workbook'] = WORKBOOK_FILENAME, 'exported'
        else:
            artifact_locations['workbook'], export_status['workbook'] = None, 'not_exported_stage_failed'

    if docx_requested:
        # Identical skip discipline to the workbook block above, over the identical
        # four required stages (_DOCX_REQUIRED_STAGES) -- a1_report_context.
        # load_report_context would itself raise on an incomplete stage, but that
        # check is made here FIRST so a genuine stage/software failure surfaces once,
        # as a not_exported_stage_failed export, never twice over as a second,
        # report-shaped exception from build_and_save_report itself.
        if all(report['software_stage_status'][stage]['status'] == 'ok' for stage in _DOCX_REQUIRED_STAGES):
            docx_path = write_public_report(report, output/'docx')
            artifact_locations['docx'], export_status['docx'] = f'docx/{docx_path.name}', 'exported'
        else:
            artifact_locations['docx'], export_status['docx'] = None, 'not_exported_stage_failed'

    final_report = dict(report, artifact_locations=artifact_locations, export_status=export_status)
    write_json(output/'effective_config.json', dict(input_config=config, resolved_stage_configs=stage_configs))
    write_markdown_summary(output, final_report)
    write_json(output/'workflow_report.json', final_report)  # LAST: the completion manifest
    return final_report, output


def write_markdown_summary(output, report):
    summary = report['scientific_summary']
    lines = [f"# A1 archived workflow: {report['case_id']}", '',
              'Label: **shared workflow audit** over one already-completed reference history -- composes '
              'the accepted calibration-objective, hydrology-protocol and FS-protocol stages. Not a new '
              'solve, not physical/native qualification; those gates remain open regardless of what is '
              'reported below.',
              '', f"Run: `{report['run']}` (backend `{report['run_backend']}`, "
              f"history `{report['history_sha256'][:12]}...`)", '',
              f"**Execution complete: {summary['all_stages_completed']}** "
              f"({summary['criteria_evaluated_count']}/{summary['expected_criteria_count']} "
              f"expected source criteria evaluated).", '',
              '## Software stage status / export / artifact location', '',
              '| stage | status | error | export | artifact |', '|---|---|---|---|---|']
    for stage, status in report['software_stage_status'].items():
        lines.append(f"| {stage} | {status['status']} | {status['error'] or ''} | "
                      f"{report['export_status'][stage]} | {report['artifact_locations'][stage] or ''} |")
    lines += ['', '## Scientific source criteria (retained as-is; a software pass never implies these; '
              'None means incomplete/not evaluated, never assumed passing)', '',
              f"All 12 baseline source criteria pass: **{summary['all_known_source_criteria_pass']}** "
              "(this baseline figure excludes paper_analytical_0_26 by design -- see below)", '',
              "Overall, including the enabled paper-analytical supplement (if any): "
              f"**{summary['overall_pass_including_enabled_supplement']}**", '']
    if summary['coverage_gaps']:
        lines.append(f"Coverage gaps: {'; '.join(summary['coverage_gaps'])}")
    if summary['known_failing_source_criteria']:
        lines.append(f"Known failing: {', '.join(summary['known_failing_source_criteria'])}")
    if summary['undefined_source_criteria']:
        lines.append(f"Undefined (not evaluable on this input): {', '.join(summary['undefined_source_criteria'])}")
    lines += ['', '| calibration stage | status | pooled RMSE (kPa) | loss |', '|---|---|---|---|']
    for name, entry in summary['calibration_objective'].items():
        lines.append(f"| {name} | {entry['status']} | {entry.get('pooled_rmse_kPa', '')} | {entry.get('loss', '')} |")
    lines += ['', '| sensor | source_pass_fit | source_pass_held_out |', '|---|---|---|']
    for sensor, entry in summary['hydrology_protocol'].items():
        lines.append(f"| {sensor} | {entry['source_pass_fit']} | {entry['source_pass_held_out']} |")
    pn = summary['pooled_fit_residual_normality']
    if pn is not None:
        shapiro_text = f"shapiro_p={pn['shapiro_p']:.6g}" if pn['available'] else f"shapiro_p unavailable ({pn['reason']})"
        lines += ['', 'Pooled fit-period residual normality (diagnostic only, not a pass/fail criterion): '
                  f"n={pn['n']}, mean={pn['mean']:.6g} kPa, sd={pn['sd']:.6g} kPa, {shapiro_text}"]
    lines += ['', '| FS period | passed |', '|---|---|']
    for period, entry in summary['fs_protocol'].items():
        lines.append(f"| {period} | {entry['passed']} |")
    (output/'workflow_summary.md').write_text('\n'.join(lines) + '\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--config', required=True, help='JSON workflow config (see run_workflow docstring).')
    parser.add_argument('--output', required=True, help='Output directory; must not already exist, and must '
                         'be disjoint from both the run folder named in --config and the --config file itself.')
    args = parser.parse_args(argv)
    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text())
    try:
        _assert_disjoint_from_config(Path(args.output).resolve(), config_path, config['run'])
        report, output = build_and_save_report(config, args.output)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f'{exc}\n')
    summary = report['scientific_summary']
    print(json.dumps(dict(output=str(output), case_id=report['case_id'],
                           all_stages_completed=summary['all_stages_completed'],
                           all_known_source_criteria_pass=summary['all_known_source_criteria_pass'],
                           overall_pass_including_enabled_supplement=
                               summary['overall_pass_including_enabled_supplement']), indent=2))
    if not summary['all_stages_completed']:
        # A completed diagnostic that found a genuine source-criterion failure exits 0 (it did its
        # job); only an execution failure -- a stage that did not actually run -- exits nonzero.
        parser.exit(1, 'One or more stages failed to execute; see workflow_report.json for details.\n')


if __name__ == '__main__':
    main()
