"""Bind trusted A1 workflow reports to current registered inputs, without scoring.

This is a provenance-consistency boundary for reports produced by the
controlled archived workflow. It does not authenticate arbitrary external
statistics merely because they declare matching hashes. No Word/Excel output, figure rendering, solver, objective, or bootstrap
is invoked here. Existing loaders may import their normal plotting stack.
"""
from copy import deepcopy
from pathlib import Path

from validation.a1_calibration_objective import (
    ArchivedHistoryBackend, check_candidate_u_matches_bound_parameters,
    parameters_match,
)
from validation.case_report import load_run
from validation.external_cases import A1_CASE

WORKFLOW_SCHEMA = 'ohq-slope.a1-archived-workflow.v1'
WORKFLOW_MODE = 'archived_history_workflow_audit_not_candidate_simulation'
_BINDINGS = {'calibration_objective_full_26h': ('full_raw', 26),
             'calibration_objective_split_20h': ('split_raw', 20)}
_STAGES = (*_BINDINGS, 'hydrology_protocol', 'fs_protocol')


def _same(value, expected, label):
    if value != expected:
        raise ValueError(f'Report context mismatch for {label}.')


def _load(report):
    report = deepcopy(report)  # detach before inspecting any producer-owned values
    _same(report['schema'], WORKFLOW_SCHEMA, 'workflow schema')
    _same(report['mode'], WORKFLOW_MODE, 'workflow mode')
    _same(report['case_id'], A1_CASE, 'case_id')
    run = Path(report['run']).resolve()
    manifest, rows = load_run(run)
    _same(manifest['case_id'], report['case_id'], 'manifest case')
    _same(manifest['history_sha256'], report['history_sha256'], 'root history hash')
    _same(manifest['backend'], report['run_backend'], 'root backend')
    stages, configs = report['stage_reports'], report['stage_configs']
    parameters, snapshots = {}, {}
    for name in _STAGES:
        _same(report['software_stage_status'][name]['status'], 'ok', name+' status')
        stage, config = stages[name], configs[name]
        for item, label in ((stage, 'stage'), (config, 'config')):
            _same(item['case_id'], report['case_id'], name+' '+label+' case')
            _same(Path(item['run']).resolve(), run, name+' '+label+' run')
        _same(stage['history_sha256'], report['history_sha256'], name+' history hash')
        if name not in _BINDINGS:
            _same(stage['run_backend'], report['run_backend'], name+' backend')
            continue
        variant, through = _BINDINGS[name]
        _same(config['model_variant'], variant, name+' variant')
        _same(stage['model_variant'], variant, name+' reported variant')
        _same(config['through_h_inclusive'], through, name+' window')
        _same(stage['through_h_inclusive'], through, name+' reported window')
        # Constructor only reads verified history/snapshot; evaluate is NEVER called.
        backend = ArchivedHistoryBackend(run, variant, case_id=report['case_id'])
        decoded = check_candidate_u_matches_bound_parameters(config['candidate_u'], backend)
        _same(stage['candidate_u'], config['candidate_u'], name+' candidate')
        if not parameters_match(stage['parameters'], decoded):
            raise ValueError(f'Report context mismatch for {name} decoded parameters.')
        snapshot = stage['parameter_snapshot']
        _same(Path(snapshot['path']).resolve(), backend.snapshot_path, name+' snapshot path')
        _same(snapshot['sha256'], backend.snapshot_hash, name+' snapshot hash')
        _same(snapshot['variant'], backend.snapshot_key, name+' snapshot variant')
        _same(snapshot['source_file'], 'params_A1.json', name+' snapshot file')
        parameters[backend.snapshot_key] = deepcopy(stage['parameters'])
        snapshots[backend.snapshot_key] = deepcopy(snapshot)

    hydro, fs = stages['hydrology_protocol']['protocol'], stages['fs_protocol']['protocol']
    seed = configs['hydrology_protocol']['bootstrap_seed']
    if type(seed) is not int or type(hydro['bootstrap_seed']) is not int:
        raise ValueError('Report context bootstrap seed must be a plain integer.')
    _same(hydro['bootstrap_seed'], seed, 'bootstrap seed')
    fs_config = configs['fs_protocol']
    descriptor = fs_config.get('supplemental_reference')
    requested = fs_config.get('analytical_csv') is not None or descriptor is not None
    pin = fs_config.get('analytical_csv_expected_sha256')
    if descriptor is not None:
        descriptor_pin = descriptor['expected_sha256']
        if pin is not None:
            _same(pin, descriptor_pin, 'analytical descriptor/pin')
        pin = descriptor_pin
    analytical = fs.get('paper_analytical_0_26')
    if requested and analytical is None:
        raise ValueError('Requested analytical comparison is missing from the completed FS stage.')
    if not requested and analytical is not None:
        raise ValueError('FS stage contains an analytical comparison not requested by its config.')
    if pin is not None:
        _same(analytical['source_sha256'], pin, 'analytical source hash')
    return dict(run=run, manifest=deepcopy(manifest), history_rows=rows,
                history_sha256=report['history_sha256'], stage_configs=deepcopy(configs),
                parameters=parameters, parameter_snapshots=snapshots,
                hydrology_protocol=deepcopy(hydro), fs_protocol=deepcopy(fs),
                scientific_summary=deepcopy(report['scientific_summary']),
                bootstrap_seed=seed, analytical_requested=requested)


def load_report_context(report):
    """Return detached inputs after verifying root/stage/config/snapshot bindings.

    The caller supplies a trusted report from the existing controlled
    workflow, not loose client statistics. The run and parameter snapshots
    are re-read/hash-checked; accepted scoring outputs/flags are retained
    exactly and never recalculated. No output directory is created. The
    Word writer must still check dependencies, original-reference metadata
    eligibility, and output/source containment before emitting artifacts.
    """
    try:
        return _load(report)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f'Malformed A1 report context: {exc}') from exc
