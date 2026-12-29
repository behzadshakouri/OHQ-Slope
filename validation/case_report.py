"""Shared normalized-history case report: score an existing completed run
against an observation variant (its own, or a separate registered reference
run of the same case), then export an inspectable report, a scores table and
per-quantity plots. Reuses validation.reference_history for all loading,
validation and scoring; invents no new comparison math.

Run with python -m validation.case_report --help. Never claims physical
validation: label is reproduction, calibration or numerical_agreement only.

v1's scores are exactly error_metrics' own n/bias/rmse/max_absolute -- the
same three error_metrics already computes, nothing more. It does NOT compute
R2, NSE, KGE, NRMSE-relative-to-peak, moving-block bootstrap, or any
onset/author-specific diagnostic; validate.py's own richer metric family
(Worker284_Source_Semantics_and_Test_Guidance.md) is not reproduced here.
"""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from validation.reference_history import SCHEMA, UNITS, compare, read_history, sha256, write_json
from validation.external_cases import new_output

LABELS = ('reproduction', 'calibration', 'numerical_agreement')
_FORMULA_TRIGGERS = ('=', '+', '-', '@', '\t', '\r')


def _load_openpyxl():
    """openpyxl is optional: only xlsx=True needs it, so default (non-XLSX)
    reporting must keep working with it uninstalled. Call this before any
    output is created, so a missing dependency leaves nothing behind."""
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError('xlsx=True requires the optional openpyxl package, which is not installed.') from exc
    return openpyxl


def _in_window(time_h, after_h, through_h):
    """Mirrors reference_history.compare's own exclusive-after/inclusive-through window exactly."""
    return (after_h is None or time_h > after_h) and (through_h is None or time_h <= through_h)


def load_run(folder):
    folder = Path(folder).resolve()
    manifest = json.loads((folder/'manifest.json').read_text())
    if manifest.get('schema') != SCHEMA or manifest.get('state') != 'completed':
        raise ValueError(f'{folder}: only a completed normalized-history run can be reported.')
    if not manifest.get('case_id') or not manifest.get('backend'):
        raise ValueError(f'{folder}: manifest needs a nonempty case_id and backend.')
    if sha256(folder/'history.csv') != manifest.get('history_sha256'):
        raise ValueError(f'{folder}: history.csv hash differs from manifest; refusing a tampered/stale run.')
    return manifest, read_history(folder/'history.csv')


def _assert_disjoint(output, source):
    """Mirrors external_cases.new_output's own disjointness condition, applied
    to a second source path (the reference run) that new_output itself only
    checks one of."""
    output, source = Path(output).resolve(), Path(source).resolve()
    if output == source or source in output.parents or output in source.parents:
        raise ValueError(f'Output and reference {source} must be disjoint.')


def _variant_for(spec, quantity, default):
    if isinstance(spec, str) or spec is None:
        return spec or default
    if quantity not in spec:
        raise ValueError(f'No model variant given for quantity {quantity!r}.')
    return spec[quantity]


def score(rows, ref_rows, model_variant, observation_variant, *, after_h=None, through_h=None):
    """One compare() call per quantity present, so each quantity may use its
    own model-variant name (pore_pressure's signed *_raw variant need not
    share a name with factor_of_safety's). Merges the per-quantity results;
    never pools or interpolates across quantities itself -- compare() does.

    The quantity set to score is never a silent intersection: a dict variant
    names its quantities explicitly (every one is required on both sides);
    a plain string variant requests every quantity present in `rows` (the
    run/model side), each still required on the reference side. Either way,
    a quantity that is missing from one side raises instead of being dropped.
    """
    if isinstance(model_variant, dict) or isinstance(observation_variant, dict):
        quantities = sorted(set(model_variant if isinstance(model_variant, dict) else ()) |
                             set(observation_variant if isinstance(observation_variant, dict) else ()))
        if not quantities:
            raise ValueError('A per-quantity variant mapping must name at least one quantity.')
    else:
        quantities = sorted({r['quantity'] for r in rows})
        if not quantities:
            raise ValueError('Run has no quantity to score.')
    by_location, pooled, chosen = [], {}, {}
    for quantity in quantities:
        model_v = _variant_for(model_variant, quantity, model_variant if isinstance(model_variant, str) else None)
        obs_v = _variant_for(observation_variant, quantity, observation_variant if isinstance(observation_variant, str) else None)
        left = [r for r in rows if r['quantity'] == quantity]
        right = [r for r in ref_rows if r['quantity'] == quantity]
        if not left:
            raise ValueError(f'Quantity {quantity!r} requested but not present in the run history.')
        if not right:
            raise ValueError(f'Quantity {quantity!r} requested but not present in the reference history.')
        if model_v not in {r['variant'] for r in left}:
            raise ValueError(f'Variant {model_v!r} not present for {quantity} in the run history.')
        if obs_v not in {r['variant'] for r in right}:
            raise ValueError(f'Variant {obs_v!r} not present for {quantity} in the reference history.')
        result = compare(left, right, model_v, obs_v, after_h=after_h, through_h=through_h)
        by_location.extend(result['by_location'])
        pooled.update(result['pooled'])
        chosen[quantity] = dict(model_variant=model_v, observation_variant=obs_v)
    return dict(sign='left_minus_right', after_h_exclusive=after_h, through_h_inclusive=through_h,
                by_quantity_variants=chosen, by_location=sorted(by_location, key=lambda e: (e['quantity'], e['location_id'])),
                pooled=pooled)


def _series(rows, quantity, location, variant, after_h=None, through_h=None):
    points = sorted((r['time_h'], r['value']) for r in rows
                     if r['quantity'] == quantity and r['location_id'] == location and r['variant'] == variant
                     and (after_h is None or r['time_h'] > after_h) and (through_h is None or r['time_h'] <= through_h))
    return [p[0] for p in points], [p[1] for p in points]


def write_plots(output, rows, ref_rows, result, after_h, through_h, locations=None):
    paths = []
    for quantity, variants in result['by_quantity_variants'].items():
        present = sorted({e['location_id'] for e in result['by_location'] if e['quantity'] == quantity})
        selected = [loc for loc in (locations or present) if loc in present]
        if not selected:
            continue
        fig, axes = plt.subplots(len(selected), 1, figsize=(7, 2.4*len(selected)), squeeze=False)
        for ax, location in zip(axes[:, 0], selected):
            t_m, v_m = _series(rows, quantity, location, variants['model_variant'], after_h, through_h)
            t_o, v_o = _series(ref_rows, quantity, location, variants['observation_variant'], after_h, through_h)
            ax.plot(t_m, v_m, label=variants['model_variant'], color='tab:blue')
            ax.plot(t_o, v_o, label=variants['observation_variant'], color='tab:orange', linestyle='--')
            ax.set_title(f'{quantity} @ {location}')
            ax.set_xlabel('Time (h)')
            ax.set_ylabel(f"{quantity} ({UNITS[quantity]})")
            ax.legend(fontsize=8)
        fig.tight_layout()
        path = output/f'plot_{quantity}.png'
        fig.savefig(path, dpi=120)
        plt.close(fig)
        paths.append(path)
    return paths


def write_table(output, result):
    path = output/'scores_by_location.csv'
    fields = ('quantity', 'location_id', 'unit', 'n', 'bias', 'rmse', 'max_absolute')
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: e[k] for k in fields} for e in result['by_location'])
    return path


def _safe_text(value):
    """Neutralize spreadsheet-formula injection: a text cell whose first
    character is one Excel/LibreOffice treats as a formula/DDE trigger gets
    a leading apostrophe, exactly as a person typing it into Excel would to
    force literal text. Never applied to numeric cells (negative pressures
    stay real numbers, never at risk)."""
    text = str(value)
    return "'" + text if text[:1] in _FORMULA_TRIGGERS else text


def write_workbook(output, report, rows, ref_rows):
    """Optional, additive export: the exact already-validated report/rows,
    reorganized into sheets. No refit/interpolation/clipping/pooling beyond
    what score() already did; no metric beyond report['score'] itself."""
    openpyxl = _load_openpyxl()
    after_h = report['score']['after_h_exclusive']
    through_h = report['score']['through_h_inclusive']
    wb = openpyxl.Workbook()
    prov = wb.active
    prov.title = 'Provenance'
    for key in ('schema', 'label', 'case_id', 'backend', 'run', 'run_history_sha256',
                'reference', 'reference_history_sha256'):
        prov.append((key, _safe_text(report[key])))
    prov.append(('after_h_exclusive', report['score']['after_h_exclusive']))
    prov.append(('through_h_inclusive', report['score']['through_h_inclusive']))
    for quantity, variants in report['score']['by_quantity_variants'].items():
        prov.append((f'{quantity}_model_variant', _safe_text(variants['model_variant'])))
        prov.append((f'{quantity}_observation_variant', _safe_text(variants['observation_variant'])))

    histories = wb.create_sheet('Histories')
    histories.append(('side', 'time_h', 'quantity', 'location_id', 'variant', 'unit', 'value'))
    for side, source_rows in (('run', rows), ('reference', ref_rows)):
        for quantity, variants in report['score']['by_quantity_variants'].items():
            chosen = variants['model_variant'] if side == 'run' else variants['observation_variant']
            for r in source_rows:
                if (r['quantity'] == quantity and r['variant'] == chosen
                        and _in_window(r['time_h'], after_h, through_h)):
                    histories.append((_safe_text(side), r['time_h'], _safe_text(quantity),
                                       _safe_text(r['location_id']), _safe_text(chosen), r['unit'], r['value']))

    by_location = wb.create_sheet('Scores by location')
    fields = ('quantity', 'location_id', 'unit', 'n', 'bias', 'rmse', 'max_absolute')
    by_location.append(fields)
    for e in report['score']['by_location']:
        by_location.append(tuple(_safe_text(e[k]) if k in ('quantity', 'location_id', 'unit') else e[k] for k in fields))

    pooled = wb.create_sheet('Pooled scores')
    pooled.append(('quantity', 'unit', 'n', 'bias', 'rmse', 'max_absolute'))
    for quantity, m in report['score']['pooled'].items():
        pooled.append((_safe_text(quantity), _safe_text(m['unit']), m['n'], m['bias'], m['rmse'], m['max_absolute']))

    limits = wb.create_sheet('Limits')
    for line in (f"Label: {report['label']} -- not physical validation.",
                 'Metrics are exactly n/bias/rmse/max_absolute; no R2/NSE/KGE/bootstrap/onset diagnostic.',
                 'sign convention: left (run/model) minus right (reference/observation).',
                 'No refit, interpolation, clipping or cross-quantity pooling beyond what compare() already does.'):
        limits.append((_safe_text(line),))

    path = output/'report.xlsx'
    wb.save(path)
    return path


def write_markdown(output, report):
    lines = [f"# Case report: {report['case_id']}", '',
              f"Label: **{report['label']}** (not physical validation).", '',
              f"Run: `{report['run']}` (backend `{report['backend']}`, history `{report['run_history_sha256'][:12]}...`)",
              f"Reference: `{report['reference']}` (history `{report['reference_history_sha256'][:12]}...`)", '']
    for quantity, variants in report['score']['by_quantity_variants'].items():
        lines.append(f"- {quantity}: `{variants['model_variant']}` vs `{variants['observation_variant']}`")
    window = report['score']
    if window['after_h_exclusive'] is not None or window['through_h_inclusive'] is not None:
        lines.append(f"- Window: after_h>{window['after_h_exclusive']}, through_h<={window['through_h_inclusive']}")
    lines += ['', '## Pooled scores', '', '| quantity | unit | n | bias | rmse | max_absolute |', '|---|---|---|---|---|---|']
    for quantity, m in report['score']['pooled'].items():
        lines.append(f"| {quantity} | {m['unit']} | {m['n']} | {m['bias']:.6g} | {m['rmse']:.6g} | {m['max_absolute']:.6g} |")
    lines += ['', 'Per-location scores: `scores_by_location.csv`. Plots: `plot_<quantity>.png`.', '']
    (output/'report.md').write_text('\n'.join(lines))


def build_report(run, output, model_variant, observation_variant, *, reference=None,
                  after_h=None, through_h=None, label='reproduction', locations=None, xlsx=False):
    if label not in LABELS:
        raise ValueError(f'label must be one of {LABELS}; physical validation is never claimed here.')
    run = Path(run).resolve()  # new_output only resolves `output`; resolve `run`/`reference` ourselves
    manifest, rows = load_run(run)
    if reference is None:
        ref_manifest, ref_rows, ref_source = manifest, rows, run
    else:
        reference = Path(reference).resolve()
        ref_manifest, ref_rows = load_run(reference)
        if ref_manifest['case_id'] != manifest['case_id']:
            raise ValueError('Case identity mismatch; register the same physical case first.')
        ref_source = reference
        _assert_disjoint(output, reference)
    result = score(rows, ref_rows, model_variant, observation_variant, after_h=after_h, through_h=through_h)
    if xlsx:
        _load_openpyxl()  # readiness before any output exists: fail now, create nothing

    output = new_output(output, source=run)
    report = dict(schema='ohq-slope.case-report.v1', label=label, case_id=manifest['case_id'],
                  backend=manifest['backend'], run=str(Path(run).resolve()), run_history_sha256=manifest['history_sha256'],
                  reference=str(Path(ref_source).resolve()), reference_history_sha256=ref_manifest['history_sha256'],
                  score=result)
    write_json(output/'report.json', report)
    write_table(output, result)
    write_plots(output, rows, ref_rows, result, after_h, through_h, locations)
    write_markdown(output, report)
    if xlsx:
        write_workbook(output, report, rows, ref_rows)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--reference', type=Path)
    parser.add_argument('--model-variant', required=True,
                         help="Variant name, or quantity=variant pairs like pore_pressure=full_raw,factor_of_safety=full")
    parser.add_argument('--observation-variant', default='observations')
    parser.add_argument('--after-h', type=float)
    parser.add_argument('--through-h', type=float)
    parser.add_argument('--label', default='reproduction', choices=LABELS)
    parser.add_argument('--locations', help='Comma-separated location ids to plot; default all present.')
    parser.add_argument('--xlsx', action='store_true', help='Also export report.xlsx alongside the default outputs.')
    args = parser.parse_args(argv)

    def parse_variant(text):
        if '=' not in text:
            return text
        return dict(pair.split('=', 1) for pair in text.split(','))

    try:
        result = build_report(args.run, args.output, parse_variant(args.model_variant), args.observation_variant,
                               reference=args.reference, after_h=args.after_h, through_h=args.through_h,
                               label=args.label, locations=args.locations.split(',') if args.locations else None,
                               xlsx=args.xlsx)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f'{type(error).__name__}: {error}\n')
    print(json.dumps(dict(output=str(args.output), case_id=result['case_id'], label=result['label']), indent=2))


if __name__ == '__main__':
    main()
