"""Operator-configured catalog of registered archived calibration-trace
packages, exposed through the existing local API/portal exactly as
`backend.archived_catalog` exposes A1 archived-case runs -- the same
security posture (a browser never supplies a filesystem path; only an
operator-maintained catalog file does), scoped down to this capability's
much simpler shape: no calibration stages, no candidate vectors, no model
variants -- just a fixed, operator-registered (directory, expected_sha256,
source_script_sha256) binding per `trace_id`. The five log files' currency
is re-verified by `validation.calibration_trace.load_calibration_trace_
package` itself (hash-bound loading IS the currency check there; this
module does not duplicate that logic); the five original source scripts
that produced those logs (cal12.py/calfs.py/calfs2.py/calfs3.py/calfs4.py)
have no such loader -- this module hashes them as bytes and re-verifies
them itself, since they are never imported or executed.

Three kinds of trust, mirroring `archived_catalog`'s own split:
  - STRUCTURAL validity of the catalog file itself -- checked once, here,
    at `load_catalog` time (schema, required keys, the same bounded ID
    grammar, a real sha256-shaped digest per required file, no duplicate
    trace_id).
  - CURRENCY of a registered entry against the real files on disk -- checked
    every time that entry is resolved (`resolve_entry`), by delegating
    entirely to `validation.calibration_trace.load_calibration_trace_
    package`, which independently re-hashes and re-validates all five files
    against the catalog's own pinned hashes. A changed/missing file is
    refused there, not silently tolerated here.
  - CASE IDENTITY: every entry is this one fixed package type
    (`calibration_trace.CASE_ID`) -- never a second, operator-chosen case
    identity, since this catalog only ever holds this one kind of package.
"""
import json
import re
from pathlib import Path

from validation.calibration_trace import CASE_ID, TraceError, load_calibration_trace_package
from validation.reference_history import sha256

CATALOG_SCHEMA = 'ohq-slope.calibration-trace-catalog.v1'
_TOP_LEVEL_KEYS = {'schema', 'traces'}
_ENTRY_KEYS = {'trace_id', 'label', 'directory', 'expected_sha256', 'source_script_sha256'}
# The five original GeoStudio source scripts this package's J/Jfs values come
# from (cal12.py/calfs.py/calfs2.py/calfs3.py/calfs4.py) -- never imported or
# executed by this project, only hashed as bytes, so an operator's binding of
# this package's identity covers the scripts that produced the logged trials,
# not only the logs themselves.
SOURCE_SCRIPT_FILES = ('cal12.py', 'calfs.py', 'calfs2.py', 'calfs3.py', 'calfs4.py')
# Same bounded selector grammar as backend.archived_catalog's own _ID_PATTERN
# (alphanumeric first character, then alphanumeric/underscore/hyphen/dot, 1-64
# characters -- no slash, whitespace or control character) -- kept as its own
# copy rather than an import of that module's private name, since the two
# catalogs are otherwise independent and this one must not depend on A1's.
_ID_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
_HEX64_PATTERN = re.compile(r'^[0-9a-f]{64}$')


class CalibrationTraceCatalogError(ValueError):
    """A malformed catalog file, or an unknown/stale registered entry."""


def load_catalog(path):
    """Reads and structurally validates an operator's catalog file. Raises
    CalibrationTraceCatalogError for: missing file, invalid JSON, an
    unsupported top-level/entry key, a wrong schema string, a non-list
    `traces`, a non-object entry, a missing/extra key in an entry, a
    trace_id that is not a nonempty string matching the documented ID
    grammar, a duplicate trace_id, a directory that is not a nonempty
    string, or expected_sha256 that is not an object mapping each of the
    five required calibration_trace.REQUIRED_FILES to a real 64-character
    lowercase-hex digest (no missing/extra filename).

    Does NOT touch the registered directories themselves -- whether each
    still matches is checked later, per entry, by `resolve_entry`, not
    here."""
    from validation.calibration_trace import REQUIRED_FILES
    path = Path(path)
    if not path.is_file():
        raise CalibrationTraceCatalogError(f'Calibration-trace catalog file not found: {path}')
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise CalibrationTraceCatalogError(
            f'Calibration-trace catalog at {path} is not readable/valid JSON: {exc}') from exc
    if not isinstance(raw, dict):
        raise CalibrationTraceCatalogError(f'Calibration-trace catalog at {path} must be a JSON object.')
    unsupported = sorted(set(raw) - _TOP_LEVEL_KEYS)
    if unsupported:
        raise CalibrationTraceCatalogError(
            f'Calibration-trace catalog declares unsupported top-level key(s) {unsupported}; '
            f'only {sorted(_TOP_LEVEL_KEYS)} are supported.')
    if raw.get('schema') != CATALOG_SCHEMA:
        raise CalibrationTraceCatalogError(
            f"Calibration-trace catalog schema must be {CATALOG_SCHEMA!r}; got {raw.get('schema')!r}.")
    traces = raw.get('traces')
    if not isinstance(traces, list):
        raise CalibrationTraceCatalogError('Calibration-trace catalog "traces" must be a list.')

    entries = {}
    for index, entry in enumerate(traces):
        if not isinstance(entry, dict):
            raise CalibrationTraceCatalogError(f'Calibration-trace catalog traces[{index}] must be an object.')
        missing = sorted(_ENTRY_KEYS - set(entry))
        extra = sorted(set(entry) - _ENTRY_KEYS)
        if missing or extra:
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}] missing {missing}, unexpected {extra}; '
                f'each entry needs exactly {sorted(_ENTRY_KEYS)}.')
        trace_id = entry['trace_id']
        if not isinstance(trace_id, str) or not _ID_PATTERN.fullmatch(trace_id):
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}]: trace_id must match the documented ID grammar '
                f'{_ID_PATTERN.pattern!r} (got {trace_id!r}).')
        if trace_id in entries:
            raise CalibrationTraceCatalogError(f'Calibration-trace catalog declares duplicate trace_id {trace_id!r}.')
        if not isinstance(entry.get('label'), str) or not entry['label']:
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}] ({trace_id!r}): label must be a nonempty string.')
        if not isinstance(entry.get('directory'), str) or not entry['directory']:
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}] ({trace_id!r}): directory must be a nonempty '
                f'string path.')
        expected = entry.get('expected_sha256')
        if not isinstance(expected, dict):
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}] ({trace_id!r}): expected_sha256 must be an object.')
        file_missing = sorted(set(REQUIRED_FILES) - set(expected))
        file_extra = sorted(set(expected) - set(REQUIRED_FILES))
        if file_missing or file_extra:
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}] ({trace_id!r}): expected_sha256 missing '
                f'{file_missing}, unexpected {file_extra}; must name exactly {sorted(REQUIRED_FILES)}.')
        for name, digest in expected.items():
            if not isinstance(digest, str) or not _HEX64_PATTERN.fullmatch(digest):
                raise CalibrationTraceCatalogError(
                    f'Calibration-trace catalog traces[{index}] ({trace_id!r}): expected_sha256[{name!r}] must '
                    f'be a real 64-character lowercase-hex sha256 digest.')
        scripts = entry.get('source_script_sha256')
        if not isinstance(scripts, dict):
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}] ({trace_id!r}): source_script_sha256 must be '
                f'an object.')
        script_missing = sorted(set(SOURCE_SCRIPT_FILES) - set(scripts))
        script_extra = sorted(set(scripts) - set(SOURCE_SCRIPT_FILES))
        if script_missing or script_extra:
            raise CalibrationTraceCatalogError(
                f'Calibration-trace catalog traces[{index}] ({trace_id!r}): source_script_sha256 missing '
                f'{script_missing}, unexpected {script_extra}; must name exactly {sorted(SOURCE_SCRIPT_FILES)}.')
        for name, digest in scripts.items():
            if not isinstance(digest, str) or not _HEX64_PATTERN.fullmatch(digest):
                raise CalibrationTraceCatalogError(
                    f'Calibration-trace catalog traces[{index}] ({trace_id!r}): source_script_sha256[{name!r}] '
                    f'must be a real 64-character lowercase-hex sha256 digest.')
        entries[trace_id] = entry
    return {'schema': CATALOG_SCHEMA, 'entries': entries,
            'source': {'path': str(path.resolve()), 'sha256': sha256(path)}}


def resolve_entry(catalog, trace_id):
    """Looks up `trace_id` in an already-loaded catalog and independently
    re-verifies it is still current before returning anything. Raises
    CalibrationTraceCatalogError for an unregistered trace_id, or wraps
    (never swallows) a `TraceError` from `load_calibration_trace_package`
    for a registered entry whose files have moved, been deleted, or
    changed since registration.

    On success, returns (config, label, package, source_script_sha256):
    `config` is the plain operator-config dict `load_calibration_trace_
    package`/`build_and_save_trace_report` take unchanged (case_id/
    directory/expected_sha256); `package` is the already-loaded, already-
    normalized 43-row result (cheap: hashing + JSON parsing, no
    computation), returned so a caller performing only a preflight check
    never needs a second load just to confirm one succeeded;
    `source_script_sha256` is the freshly-recomputed digest of each of the
    five original source scripts (bytes only, never imported/executed),
    confirmed to still match the catalog's own pinned values -- a missing
    or changed script is refused here exactly like a missing or changed
    log file."""
    entry = catalog['entries'].get(trace_id)
    if entry is None:
        raise CalibrationTraceCatalogError(f'Unknown registered trace_id {trace_id!r}.')
    config = dict(case_id=CASE_ID, directory=entry['directory'], expected_sha256=dict(entry['expected_sha256']))
    try:
        package = load_calibration_trace_package(config)
    except TraceError as exc:
        raise CalibrationTraceCatalogError(
            f'Registered trace_id {trace_id!r} failed independent verification: {exc}') from exc
    directory = Path(entry['directory'])
    source_script_sha256 = {}
    for name in SOURCE_SCRIPT_FILES:
        script_path = directory / name
        if not script_path.is_file():
            raise CalibrationTraceCatalogError(
                f'Registered trace_id {trace_id!r}: missing original source script {name!r} at {script_path}.')
        digest = sha256(script_path)
        pinned = entry['source_script_sha256'][name]
        if digest != pinned:
            raise CalibrationTraceCatalogError(
                f'Registered trace_id {trace_id!r}: source script {name!r} sha256 mismatch '
                f'(expected {pinned}, got {digest}) -- refusing a changed source script.')
        source_script_sha256[name] = digest
    return config, entry['label'], package, source_script_sha256


def list_entries(catalog):
    """Public, browser-safe listing: id/label/availability only, never a
    raw directory path."""
    results = []
    for trace_id in sorted(catalog['entries']):
        entry = catalog['entries'][trace_id]
        try:
            resolve_entry(catalog, trace_id)
        except CalibrationTraceCatalogError as exc:
            results.append(dict(trace_id=trace_id, label=entry['label'], available=False, detail=str(exc)))
        else:
            results.append(dict(trace_id=trace_id, label=entry['label'], available=True, detail=None))
    return results
