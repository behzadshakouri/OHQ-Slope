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
reported as completion.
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
_CALIBRATION_CONFIG_KEYS = ('model_variant', 'through_h_inclusive', 'candidate_u',
                            'parameter_provenance', 'candidate_parameters')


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
    (a dict of CALIBRATION_STAGE_NAMES -> {model_variant,
    through_h_inclusive, candidate_u, and optionally
    parameter_provenance/candidate_parameters}), and optionally
    bootstrap_seed (passed through to the hydrology stage).

    Independently hash-verifies `run` up front (load_run, the same check
    every stage module repeats internally) so a provenance mismatch
    between that and what a stage reports is caught as an internal
    consistency bug, not silently accepted."""
    case_id = config.get('case_id', A1_CASE)
    run_dir = str(Path(config['run']).resolve())
    manifest, _ = load_run(run_dir)
    if manifest['case_id'] != case_id:
        raise ValueError(f"Case id mismatch: workflow expects {case_id!r}, run has {manifest['case_id']!r}.")
    expected_hash = manifest['history_sha256']

    stage_configs = {name: dict(config['calibration_stages'][name], case_id=case_id, run=run_dir)
                      for name in CALIBRATION_STAGE_NAMES}
    stages = [_run_stage(f'calibration_objective_{name}', calib.run_task, stage_configs[name])
              for name in CALIBRATION_STAGE_NAMES]
    stages.append(_run_stage('hydrology_protocol', hydro.run_task,
                              dict(case_id=case_id, run=run_dir, bootstrap_seed=config.get('bootstrap_seed'))
                              if config.get('bootstrap_seed') is not None else dict(case_id=case_id, run=run_dir)))
    stages.append(_run_stage('fs_protocol', fsprot.run_task, dict(case_id=case_id, run=run_dir)))

    mismatches = [s['stage'] for s in stages if s['status'] == 'ok' and
                  (s['report']['case_id'] != case_id or s['report']['history_sha256'] != expected_hash)]
    if mismatches:
        raise ValueError(f'Internal consistency failure: stage(s) {mismatches} reported a case_id/history_sha256 '
                          f'that does not match the independently loaded run {run_dir!r}.')

    return dict(schema=SCHEMA, mode='archived_history_workflow_audit_not_candidate_simulation',
                case_id=case_id, run=run_dir, run_backend=manifest['backend'], history_sha256=expected_hash,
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
    criterion, so a retained failure can never read as an overall pass."""
    by_stage = {s['stage']: s for s in stages}
    summary = dict(calibration_objective={}, hydrology_protocol={}, fs_protocol={})
    failing, undefined = [], []

    def _track(tag, value):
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

    return dict(known_failing_source_criteria=sorted(failing), undefined_source_criteria=sorted(undefined),
                all_known_source_criteria_pass=not failing and not undefined, **summary)


def _assert_disjoint_from_config(output, config_path, run_dir):
    output, config_path, run_dir = Path(output).resolve(), Path(config_path).resolve(), Path(run_dir).resolve()
    for other, label in ((config_path, '--config file'), (run_dir, 'run folder')):
        if output == other or other in output.parents or output in other.parents:
            raise ValueError(f'Output directory and the {label} must be disjoint.')


def build_and_save_report(config, output):
    """Writes the consolidated workflow report plus, for each already-ok
    stage, that stage's OWN full artifact set (CSV/markdown/plot) into a
    disjoint stage subfolder -- reusing each accepted module's own writer,
    never a new exporter. Calibration stages have no dedicated writer of
    their own (their CLI only ever wrote report.json); mirrored exactly."""
    report = run_workflow(config)
    run_dir = Path(config['run']).resolve()
    output = new_output(output, source=run_dir)
    write_json(output/'effective_config.json', config)
    write_json(output/'workflow_report.json', report)
    write_markdown_summary(output, report)

    for name in CALIBRATION_STAGE_NAMES:
        stage_report = report['stage_reports'][f'calibration_objective_{name}']
        if stage_report is not None:
            sub = output/f'calibration_objective_{name}'
            sub.mkdir()
            write_json(sub/'report.json', stage_report)
    if report['stage_reports']['hydrology_protocol'] is not None:
        hydro.build_and_save_report(dict(case_id=report['case_id'], run=str(run_dir)), output/'hydrology_protocol')
    if report['stage_reports']['fs_protocol'] is not None:
        fsprot.build_and_save_report(dict(case_id=report['case_id'], run=str(run_dir)), output/'fs_protocol')
    return report, output


def write_markdown_summary(output, report):
    summary = report['scientific_summary']
    lines = [f"# A1 archived workflow: {report['case_id']}", '',
              'Label: **shared workflow audit** over one already-completed reference history -- composes '
              'the accepted calibration-objective, hydrology-protocol and FS-protocol stages. Not a new '
              'solve, not physical/native qualification; those gates remain open regardless of what is '
              'reported below.',
              '', f"Run: `{report['run']}` (backend `{report['run_backend']}`, "
              f"history `{report['history_sha256'][:12]}...`)", '',
              '## Software stage status (did the stage run without error)', '',
              '| stage | status | error |', '|---|---|---|']
    for stage, status in report['software_stage_status'].items():
        lines.append(f"| {stage} | {status['status']} | {status['error'] or ''} |")
    lines += ['', '## Scientific source criteria (retained as-is; a software pass never implies these)', '',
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
    lines += ['', 'Per-stage full reports/artifacts: `calibration_objective_full_26h/report.json`, '
              '`calibration_objective_split_20h/report.json`, `hydrology_protocol/`, `fs_protocol/`.']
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
    print(json.dumps(dict(output=str(output), case_id=report['case_id'],
                           all_known_source_criteria_pass=report['scientific_summary']['all_known_source_criteria_pass']),
                      indent=2))


if __name__ == '__main__':
    main()
