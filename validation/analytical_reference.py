"""Pure, hash-bound supplemental analytical data; no scoring or solver execution."""
import copy
import csv
from dataclasses import dataclass
import hashlib
import io
import math
from pathlib import Path
import re


SCHEMA = 'ohq-slope.a1-supplemental-reference.v1'
PURPOSE = 'paper_analytical_0_26'
UNITS = {'time': 'hours', 'value': 'dimensionless_fs'}
FIELDS = {'schema', 'purpose', 'case_id', 'source_path', 'expected_sha256', 'units', 'label'}
_SHA256 = re.compile(r'[0-9a-f]{64}')


@dataclass(frozen=True)
class AnalyticalCurve:
    source_path: str
    source_sha256: str
    times_h: tuple
    fs: tuple


def validate_reference_descriptor(reference, case_id):
    """Normalize a detached descriptor for the scientific case, not its UI selector.

    Structural validation only: safe to call while parsing trusted config.
    The returned expected digest belongs in submitted job identity/provenance.
    """
    if not isinstance(reference, dict):
        raise ValueError('supplemental_reference must be an object.')
    missing, extra = FIELDS - set(reference), set(reference) - FIELDS
    if missing or extra:
        raise ValueError(f'supplemental_reference missing {sorted(missing)}, unexpected {sorted(extra)}.')
    if reference['schema'] != SCHEMA or reference['purpose'] != PURPOSE:
        raise ValueError(f'supplemental_reference requires schema {SCHEMA!r} and purpose {PURPOSE!r}.')
    if not isinstance(case_id, str) or not case_id or reference['case_id'] != case_id:
        raise ValueError('supplemental_reference case_id must match the scientific case identity.')
    if reference['units'] != UNITS:
        raise ValueError(f'supplemental_reference units must be exactly {UNITS!r}.')
    for key in ('source_path', 'label'):
        if not isinstance(reference[key], str) or not reference[key].strip():
            raise ValueError(f'supplemental_reference {key} must be a nonempty string.')
    digest = reference['expected_sha256']
    if not isinstance(digest, str) or _SHA256.fullmatch(digest) is None:
        raise ValueError('supplemental_reference expected_sha256 must contain exactly 64 lowercase hex digits.')
    normalized = copy.deepcopy(reference)
    normalized['source_path'] = str(Path(reference['source_path']).resolve())
    return normalized


def read_analytical_curve(path, expected_sha256=None):
    """Read once; verify and parse the exact same captured bytes.

    Omitting a digest supports the existing low-level path-only diagnostic;
    trusted shared workflows should use load_reference with a full descriptor.
    No sorting, conversion of units, interpolation, or scoring occurs here.
    """
    source = Path(path).resolve()
    if expected_sha256 is not None and (
            not isinstance(expected_sha256, str) or _SHA256.fullmatch(expected_sha256) is None):
        raise ValueError('expected_sha256 must contain exactly 64 lowercase hex digits.')
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError(f'{source}: supplemental reference hash mismatch; expected {expected_sha256}, got {digest}.')
    reader = csv.reader(io.StringIO(data.decode('utf-8'), newline=''))
    header = next(reader, None)
    if header is None or [cell.strip() for cell in header] != ['time_h', 'FS']:
        raise ValueError(f"{source}: expected header ['time_h', 'FS'].")
    pairs = []
    for index, cells in enumerate(reader, start=2):
        if len(cells) != 2:
            raise ValueError(f'{source}: row {index} requires exactly two values.')
        try:
            time_h, fs_value = map(float, cells)
        except ValueError as exc:
            raise ValueError(f'{source}: row {index} requires numeric values.') from exc
        if not math.isfinite(time_h) or not math.isfinite(fs_value):
            raise ValueError(f'{source}: time_h and FS values must all be finite.')
        if pairs and time_h <= pairs[-1][0]:
            raise ValueError(f'{source}: time_h values must be strictly increasing with no duplicates (in file order).')
        pairs.append((time_h, fs_value))
    if len(pairs) < 2:
        raise ValueError(f'{source}: at least 2 data rows are required for interpolation, got {len(pairs)}.')
    return AnalyticalCurve(str(source), digest, tuple(t for t, _ in pairs), tuple(v for _, v in pairs))


def load_reference(reference, case_id):
    """Pure identity/hash/data preflight reusable by CLI, catalog, and execution.

    Keep the returned descriptor in the immutable submitted configuration;
    re-call at execution so replacing source bytes cannot evade its expected pin.
    """
    descriptor = validate_reference_descriptor(reference, case_id)
    curve = read_analytical_curve(descriptor['source_path'], descriptor['expected_sha256'])
    return descriptor, curve
