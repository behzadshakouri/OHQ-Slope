"""Shared archived-analysis workflow: composes the already-accepted A1
audits (calibration objective, hydrology protocol, FS protocol) over ONE
trusted completed run into one workflow report and CLI.

Bounded v1, per the end-to-end completion contract
(docs/plans/end_to_end_delivery_map.md): audits ONLY already-completed
reference histories. Never calls backend.workflow's live execution
branches, never starts a new solve/optimizer/native run, and never
invents a new statistic -- it only calls each accepted module's own
run_task/writers and reports their own fields back unchanged. A stage
succeeding in software (its Python call returning without raising) is
tracked separately from that stage's own scientific pass/fail criteria
(hydrology's source_pass_fit/source_pass_held_out, FS's by-period
passed); a software success never turns a retained source-criterion
failure into a pass, and a stage failure is recorded, never hidden or
reported as completion. Per Codex's 310 review: execution completeness
is itself tracked explicitly (all_stages_completed/criteria_evaluated_
count) so that EVERY stage failing cannot read as "all known source
criteria pass" merely because nothing was actually evaluated; the
config rejects any unsupported key (seismic included) before any stage
runs or output is created; each named calibration stage's model_variant/
through_h_inclusive binding is enforced, not merely trusted; and each
stage's own exported subfolder artifacts are verified identical to the
already-computed consolidated report (same resolved config), never an
independent, possibly-differently-configured rerun.
"""
import argparse
import json
from pathlib import Path

from validation import a1_calibration_objective as calib
from validation import a1_fs_protocol as fsprot
from validation import a1_hydrology_protocol as hydro
from validation.case_report import load_run
from validation.external_cases import A1_CASE, new_output
from validation.reference_history import write_json

SCHEMA = 'ohq-slope.a1-archived-workflow.v1'
CALIBRATION_STAGE_NAMES = ('full_26h', 'split_20h')
_CALIBRATION_STAGE_BINDING = {'full_26h': ('full_raw', 26), 'split_20h': ('split_raw', 20)}
_TOP_LEVEL_CONFIG_KEYS = {'case_id', 'run', 'calibration_stages', 'bootstrap_seed'}
_CALIBRATION_ENTRY_KEYS = {'model_variant', 'through_h_inclusive', 'candidate_u',
                           'parameter_provenance', 'candidate_parameters'}


def _reject_unsupported_keys(mapping, allowed, label):
    unsupported = sorted(set(mapping) - allowed)
    if unsupported:
        raise ValueError(f'{label} declares unsupported key(s) {unsupported}; only {sorted(allowed)} '
                          f'are supported. This bounded v1 has no seismic, solver, or backend-override option '
                          f'of any kind -- an unrecognised key is rejected, never silently ignored.')


def _validate_config(config):
    """Rejects, before any stage runs or output is created, anything this
    bounded v1 does not implement -- a seismic_load key included, since
    the end-to-end contract forbids a silently-ignored unsupported
    request. Also enforces the fixed full_26h->(full_raw,26) and
    split_20h->(split_raw,20) name bindings exactly, so a config cannot
    mislabel one spec under the other's name."""
    _reject_unsupported_keys(config, _TOP_LEVEL_CONFIG_KEYS, 'Workflow config')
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
    """A stage failure (the same domain-validation errors each module's own
    CLI already catches) is recorded as stage_failed, never raised past
    this point and never silently treated as success. Anything else (a
    genuine bug) is not caught here and must crash the workflow loudly."""
    try:
        return dict(stage=name, status='ok', report=fn(config), error=None)
    except (OSError, ValueError, KeyError) as exc:
        return dict(stage=name, status='stage_failed', report=None,
                     error=f'{type(exc).__name__}: {exc}')


def run_workflow(config):
    """config: case_id (optional, defaults to A1_CASE), run (one completed
    normalized-history folder shared by every stage), calibration_stages
    (a dict with EXACTLY CALIBRATION_STAGE_NAMES as keys, each
    {model_variant, through_h_inclusive, candidate_u, and optionally
    parameter_provenance/candidate_parameters} bound to that name's fixed
    spec -- see _CALIBRATION_STAGE_BINDING), and optionally bootstrap_seed
    (passed through to the hydrology stage). No other key is accepted
    (see _validate_config): a seismic or any other unsupported request is
    rejected here, before any stage runs.

    Independently hash-verifies `run` up front (load_run, the same check
    every stage module repeats internally) so a provenance mismatch
    between that and what a stage reports is caught as an internal
    consistency bug, not silently accepted. Returns `stage_configs`: the
    exact, resolved config each stage ran with, reused unchanged by
    build_and_save_report so a stage's own exported artifacts can never
    silently use a different seed/config than this consolidated report."""
    _validate_config(config)
    case_id = config.get('case_id', A1_CASE)
    run_dir = str(Path(config['run']).resolve())
    manifest, _ = load_run(run_dir)
    if manifest['case_id'] != case_id:
        raise ValueError(f"Case id mismatch: workflow expects {case_id!r}, run has {manifest['case_id']!r}.")
    expected_hash = manifest['history_sha256']

    stage_configs = {f'calibration_objective_{name}': dict(config['calibration_stages'][name],
                                                             case_id=case_id, run=run_dir)
                      for name in CALIBRATION_STAGE_NAMES}
    hydro_config = dict(case_id=case_id, run=run_dir)
    if config.get('bootstrap_seed') is not None:
        hydro_config['bootstrap_seed'] = config['bootstrap_seed']
    stage_configs['hydrology_protocol'] = hydro_config
    stage_configs['fs_protocol'] = dict(case_id=case_id, run=run_dir)

    stage_functions = {**{f'calibration_objective_{name}': calib.run_task for name in CALIBRATION_STAGE_NAMES},
                        'hydrology_protocol': hydro.run_task, 'fs_protocol': fsprot.run_task}
    stages = [_run_stage(name, fn, stage_configs[name]) for name, fn in stage_functions.items()]

    mismatches = [s['stage'] for s in stages if s['status'] == 'ok' and
                  (s['report']['case_id'] != case_id or s['report']['history_sha256'] != expected_hash)]
    if mismatches:
        raise ValueError(f'Internal consistency failure: stage(s) {mismatches} reported a case_id/history_sha256 '
                          f'that does not match the independently loaded run {run_dir!r}.')

    return dict(schema=SCHEMA, mode='archived_history_workflow_audit_not_candidate_simulation',
                case_id=case_id, run=run_dir, run_backend=manifest['backend'], history_sha256=expected_hash,
                stage_configs=stage_configs,
                software_stage_status={s['stage']: dict(status=s['status'], error=s['error']) for s in stages},
                stage_reports={s['stage']: s['report'] for s in stages},
                scientific_summary=_scientific_summary(stages))


def _scientific_summary(stages):
    """Pulls each stage's OWN pass/fail/loss fields through unchanged --
    never a new threshold or recomputed statistic. calibration_objective
    reports a fixed-parameter RMSE/loss audit with no pass/fail criterion
    of its own, so none is invented here. hydrology_protocol and
    fs_protocol each already declare explicit booleans; those are
    collected as-is, including every failure and every undefined (None)
    criterion.

    Per Codex's 310 review: all_known_source_criteria_pass is True ONLY
    when every stage actually completed AND at least one criterion was
    actually evaluated -- never when every stage failed (previously an
    empty failing/undefined pair read as a vacuous pass) and never when a
    criterion-bearing stage returned nothing to check. Otherwise it is
    None (incomplete/unknown), distinct from a genuine evaluated False."""
    by_stage = {s['stage']: s for s in stages}
    summary = dict(calibration_objective={}, hydrology_protocol={}, fs_protocol={})
    failing, undefined = [], []
    criteria_evaluated = 0

    def _track(tag, value):
        nonlocal criteria_evaluated
        criteria_evaluated += 1
        if value is False:
            failing.append(tag)
        elif value is None:
            undefined.append(tag)

    for name in CALIBRATION_STAGE_NAMES:
        stage = by_stage[f'calibration_objective_{name}']
        if stage['status'] == 'ok':
            report = stage['report']
            summary['calibration_objective'][name] = dict(
                status=report['status'], pooled_rmse_kPa=report['pooled_rmse_kPa'], loss=report['loss'])
        else:
            summary['calibration_objective'][name] = dict(status='stage_failed')

    hydrology = by_stage['hydrology_protocol']
    if hydrology['status'] == 'ok':
        for sensor, entry in hydrology['report']['protocol']['by_sensor'].items():
            fit, held_out = entry['source_pass_fit'], entry['source_pass_held_out']
            summary['hydrology_protocol'][sensor] = dict(source_pass_fit=fit, source_pass_held_out=held_out)
            _track(f'hydrology_protocol.{sensor}.fit', fit)
            _track(f'hydrology_protocol.{sensor}.held_out', held_out)

    fs = by_stage['fs_protocol']
    if fs['status'] == 'ok':
        for period, entry in fs['report']['protocol']['by_period'].items():
            passed = entry['passed']
            summary['fs_protocol'][period] = dict(passed=passed)
            _track(f'fs_protocol.{period}.passed', passed)

    all_stages_completed = all(s['status'] == 'ok' for s in stages)
    all_pass = (not failing and not undefined) if (all_stages_completed and criteria_evaluated > 0) else None

    return dict(all_stages_completed=all_stages_completed, criteria_evaluated_count=criteria_evaluated,
                known_failing_source_criteria=sorted(failing), undefined_source_criteria=sorted(undefined),
                all_known_source_criteria_pass=all_pass, **summary)


def _assert_disjoint_from_config(output, config_path, run_dir):
    output, config_path, run_dir = Path(output).resolve(), Path(config_path).resolve(), Path(run_dir).resolve()
    for other, label in ((config_path, '--config file'), (run_dir, 'run folder')):
        if output == other or other in output.parents or output in other.parents:
            raise ValueError(f'Output directory and the {label} must be disjoint.')


def build_and_save_report(config, output):
    """Writes each already-ok stage's OWN full artifact set (CSV/markdown/
    plot) into a disjoint stage subfolder FIRST -- reusing each accepted
    module's own writer, never a new exporter -- then writes the
    consolidated manifest (effective_config.json/workflow_report.json/
    workflow_summary.md) LAST, only once every export has actually
    succeeded. This ordering means a failed export can never leave behind
    a top-level manifest claiming a status it did not actually finish
    producing. hydrology_protocol/fs_protocol's own subfolder writers
    necessarily recompute (they have no "write an already-computed
    report" entrypoint of their own) -- using the IDENTICAL resolved
    stage_configs this function's own run_workflow call already used, and
    the result is verified byte-for-byte identical to the already-
    computed consolidated report before being trusted."""
    report = run_workflow(config)
    run_dir = Path(config['run']).resolve()
    output = new_output(output, source=run_dir)
    stage_configs = report['stage_configs']
    artifact_locations, export_status = {}, {}

    for name in CALIBRATION_STAGE_NAMES:
        stage = f'calibration_objective_{name}'
        stage_report = report['stage_reports'][stage]
        if stage_report is None:
            artifact_locations[stage], export_status[stage] = None, 'not_exported_stage_failed'
            continue
        sub = output/stage
        sub.mkdir()
        write_json(sub/'report.json', stage_report)
        artifact_locations[stage], export_status[stage] = f'{stage}/report.json', 'exported'

    for stage, module in (('hydrology_protocol', hydro), ('fs_protocol', fsprot)):
        stage_report = report['stage_reports'][stage]
        if stage_report is None:
            artifact_locations[stage], export_status[stage] = None, 'not_exported_stage_failed'
            continue
        rerun_report, _ = module.build_and_save_report(stage_configs[stage], output/stage)
        if rerun_report != stage_report:
            raise ValueError(f'Internal consistency failure: the {stage} subfolder export does not match the '
                              f'already-computed consolidated report for the identical resolved config.')
        artifact_locations[stage], export_status[stage] = f'{stage}/', 'exported'

    final_report = dict(report, artifact_locations=artifact_locations, export_status=export_status)
    write_json(output/'effective_config.json', dict(input_config=config, resolved_stage_configs=stage_configs))
    write_json(output/'workflow_report.json', final_report)
    write_markdown_summary(output, final_report)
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
              f"({summary['criteria_evaluated_count']} source criteria evaluated).", '',
              '## Software stage status / export / artifact location', '',
              '| stage | status | error | export | artifact |', '|---|---|---|---|---|']
    for stage, status in report['software_stage_status'].items():
        lines.append(f"| {stage} | {status['status']} | {status['error'] or ''} | "
                      f"{report['export_status'][stage]} | {report['artifact_locations'][stage] or ''} |")
    lines += ['', '## Scientific source criteria (retained as-is; a software pass never implies these; '
              'None means incomplete/not evaluated, never assumed passing)', '',
              f"All known source criteria pass: **{summary['all_known_source_criteria_pass']}**", '']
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
                           all_known_source_criteria_pass=summary['all_known_source_criteria_pass']), indent=2))
    if not summary['all_stages_completed']:
        # A completed diagnostic that found a genuine source-criterion failure exits 0 (it did its
        # job); only an execution failure -- a stage that did not actually run -- exits nonzero.
        parser.exit(1, 'One or more stages failed to execute; see workflow_report.json for details.\n')


if __name__ == '__main__':
    main()
