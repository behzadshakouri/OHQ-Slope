"""Portable, strict histories for external/native solver comparisons (stdlib only)."""
import csv
import hashlib
import json
import math
from pathlib import Path

FIELDS = ('time_h', 'quantity', 'location_id', 'variant', 'unit', 'value')
UNITS = {'pore_pressure': 'kPa', 'factor_of_safety': '1'}
SCHEMA = 'ohq-slope.reference-history.v1'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def validate(rows):
    """Reject hidden conversions, duplicate samples, nonfinite values and time reversal."""
    if not rows:
        raise ValueError('History is empty.')
    previous = {}
    for row in rows:
        if set(row) != set(FIELDS):
            raise ValueError(f'History requires exactly {FIELDS}.')
        quantity = row['quantity']
        if quantity not in UNITS or row['unit'] != UNITS[quantity]:
            raise ValueError(f'Unsupported quantity/unit: {quantity}/{row["unit"]}.')
        if not row['location_id'] or not row['variant']:
            raise ValueError('Location and variant must be explicit.')
        t, value = float(row['time_h']), float(row['value'])
        if not math.isfinite(t) or t < 0 or not math.isfinite(value):
            raise ValueError('Time and value must be finite; time must be nonnegative.')
        key = quantity, row['location_id'], row['variant']
        if key in previous and t <= previous[key]:
            raise ValueError(f'Duplicate or non-increasing time for {key}.')
        previous[key] = t
    return rows


def write_history(path, rows):
    validate(rows)
    with Path(path).open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def read_history(path):
    with Path(path).open(newline='', encoding='utf-8-sig') as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        row['time_h'], row['value'] = float(row['time_h']), float(row['value'])
    return validate(rows)


def row(t, quantity, location, variant, value):
    return dict(time_h=float(t), quantity=quantity, location_id=location,
                variant=variant, unit=UNITS[quantity], value=float(value))


def error_metrics(errors):
    return dict(n=len(errors), bias=math.fsum(errors)/len(errors),
                rmse=math.sqrt(math.fsum(e*e for e in errors)/len(errors)),
                max_absolute=max(abs(e) for e in errors))


def compare(left, right, left_variant, right_variant, *, after_h=None, through_h=None):
    """Exact registered sample matching, left minus right; never interpolate/extrapolate."""
    if after_h is not None and not math.isfinite(after_h):
        raise ValueError('after_h must be finite.')
    if through_h is not None and not math.isfinite(through_h):
        raise ValueError('through_h must be finite.')
    if after_h is not None and through_h is not None and after_h >= through_h:
        raise ValueError('Empty comparison time window.')

    def index(rows, variant):
        validate(rows)
        return {(r['quantity'], r['location_id'], float(r['time_h'])): float(r['value'])
                for r in rows if r['variant'] == variant
                and (after_h is None or float(r['time_h']) > after_h)
                and (through_h is None or float(r['time_h']) <= through_h)}

    a, b = index(left, left_variant), index(right, right_variant)
    if not a or a.keys() != b.keys():
        raise ValueError('Variants must have identical nonempty quantity/location/time keys.')
    groups, pooled = {}, {}
    for (quantity, location, t), value in a.items():
        error = value-b[quantity, location, t]
        groups.setdefault((quantity, location), []).append(error)
        pooled.setdefault(quantity, []).append(error)
    return dict(sign='left_minus_right', left_variant=left_variant,
                right_variant=right_variant, after_h_exclusive=after_h,
                through_h_inclusive=through_h,
                by_location=[dict(quantity=q, location_id=p, unit=UNITS[q], **error_metrics(e))
                             for (q, p), e in sorted(groups.items())],
                pooled={q: dict(unit=UNITS[q], **error_metrics(e)) for q, e in pooled.items()})


def compare_runs(left_folder, right_folder, left_variant, right_variant, **window):
    left_folder, right_folder = Path(left_folder), Path(right_folder)
    a = json.loads((left_folder/'manifest.json').read_text())
    b = json.loads((right_folder/'manifest.json').read_text())
    for manifest in (a, b):
        if manifest.get('schema') != SCHEMA or manifest.get('state') != 'completed':
            raise ValueError('Only completed normalized history runs can be compared.')
    if not a.get('case_id') or a['case_id'] != b.get('case_id'):
        raise ValueError('Case identity mismatch; register the same physical case first.')
    for folder, manifest in ((left_folder,a), (right_folder,b)):
        if sha256(folder/'history.csv') != manifest.get('history_sha256'):
            raise ValueError('History hash differs from manifest.')
    result = compare(read_history(left_folder/'history.csv'), read_history(right_folder/'history.csv'),
                     left_variant, right_variant, **window)
    result.update(case_id=a['case_id'], left_backend=a['backend'], right_backend=b['backend'],
                  left_history_sha256=a['history_sha256'], right_history_sha256=b['history_sha256'])
    return result
