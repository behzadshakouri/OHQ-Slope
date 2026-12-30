"""Operator-configured catalog of registered archived-case runs.

Part of Worker323 (per Codex A18/322): the first of four components (catalog,
API/job wiring, portal view, verification) needed to expose the already-
accepted `validation.a1_archived_workflow` audit through the existing local
API/portal. This module is ONLY the catalog: load a JSON file naming which
already-completed runs are available, with which workflow_config, under
stable operator-chosen (case_id, run_id) identifiers -- no HTTP route, no job
type, no frontend change (those are later, separately-scoped ticks).

Why a catalog at all: `a1_archived_workflow.run_workflow` takes a `run`
filesystem path and a `calibration_stages` config with literal candidate
vectors. A browser must never supply either directly (no path, no source
file, no candidate override, no solver command -- per the end-to-end
contract's own security posture, mirroring backend.workflow's existing
refusal to accept raw solver controls from a request). The catalog is the
only place a `run` path and its `workflow_config` are allowed to originate:
an operator-maintained file, loaded at server startup, never a request body.

Three kinds of trust are kept separate on purpose:
  - STRUCTURAL validity of the catalog file itself (schema, required keys,
    a documented ID grammar, a real sha256-shaped digest, no duplicate/
    malformed (case_id, run_id) pairs) -- checked once, here, at
    `load_catalog` time.
  - CURRENCY of a registered entry against the actual run on disk -- checked
    EVERY time that entry is resolved (`resolve_entry`), by independently
    re-hashing history.csv (via the already-accepted `validation.case_report
    .load_run`, the same check `run_workflow` repeats internally) against the
    hash the catalog recorded when the entry was registered. A run that has
    changed since registration is refused, not silently substituted.
  - PREFLIGHT shape validity of the embedded workflow_config -- also checked
    at every `resolve_entry`, by calling `a1_archived_workflow.validate_config`
    (a pure, side-effect-free check: no file I/O, no stage execution, no
    scoring). Per Codex's 324 review, a catalog entry whose workflow_config is
    missing a calibration stage or carries an unsupported key (seismic_load
    included) must never be reported available -- it would only fail later,
    when a job finally tried to run it. This module does NOT duplicate that
    validator's own logic (it was made public by this same tick specifically
    so this reuse does not require reimplementing it, per Codex's suggestion)
    -- reinventing it here would risk drifting out of sync with the one
    accepted implementation. `run_workflow` still performs its own call to
    the same function when a job actually runs; this is deliberate redundancy
    (preflight at listing/resolution time, enforcement again at execution
    time), not a second, different check.
  - CANDIDATE-VECTOR binding, ALWAYS at every `resolve_entry` (not gated on
    anything the entry chooses to declare): `a1_calibration_objective.
    check_candidate_u_matches_bound_parameters` (made public this tick,
    extracted from `ArchivedHistoryBackend.evaluate`'s own first check, so
    it is the one implementation, never duplicated) decodes each stage's
    candidate_u and verifies it genuinely matches that archived run's own
    bound `params_A1.json` snapshot -- using a freshly-constructed
    `ArchivedHistoryBackend` (cheap local I/O: a manifest/history/snapshot
    read and hash each, never a solve or score, so this remains an
    appropriate preflight cost). Per Codex's 326 review a wrong-length/non-
    finite candidate must be rejected (decode_parameters's own check, still
    the first thing this does); per Codex's 330 review, a well-shaped but
    WRONG candidate -- one that does not match the archive it claims to
    belong to -- must be rejected too, whether or not the entry also
    declares an (optional) parameter_provenance/candidate_parameters: an
    earlier version of this module gated backend construction on that
    declaration being present, which left an undeclared wrong candidate
    (Codex's exact `[0.5]*8`-against-the-real-archive probe) unchecked.
  - DECLARED-PROVENANCE binding, also at every `resolve_entry`, called
    unconditionally alongside the always-on check above (per Codex's 328
    review): each stage's OPTIONAL declared parameter_provenance/
    candidate_parameters, if present, is checked via `a1_calibration_
    objective.check_declared_provenance` (made public for 328, mirroring
    why `validate_config` was made public for 325) against the same
    backend. This SUPPLEMENTS the always-on candidate-binding check above;
    it cannot replace it, since it is a no-op when neither optional field
    is declared (true of every entry registered so far, including the real
    a1_reference/seed7 one). `calib.run_task` still performs the identical
    checks every time a stage actually runs -- deliberate redundancy,
    preflight at listing/resolution time and enforcement again at
    execution time, not a second, different check, same as `validate_config`.

The catalog's own `case_id`/`run_id` are OPERATOR-CHOSEN SELECTOR keys (what
a browser will eventually name), independent of `workflow_config['case_id']`,
which is the unrelated INTERNAL manifest case identity `run_workflow` itself
checks against the run's own manifest.json (today always `xu2022_a1_rainfall`
-- see `validation.external_cases.A1_CASE`). A catalog entry must declare
`workflow_config['case_id']` explicitly (never relies on run_workflow's own
default) so a mismatch is caught here, at resolution, with a clear catalog-
specific message, before any stage runs.
"""
import json
import re
from pathlib import Path

from validation.a1_archived_workflow import validate_config
from validation.a1_calibration_objective import (
    ArchivedHistoryBackend, check_candidate_u_matches_bound_parameters, check_declared_provenance)
from validation.case_report import load_run
from validation.reference_history import sha256

CATALOG_SCHEMA = 'ohq-slope.archived-case-catalog.v1'
_TOP_LEVEL_KEYS = {'schema', 'cases'}
_ENTRY_KEYS = {'case_id', 'run_id', 'label', 'run', 'expected_history_sha256', 'workflow_config'}
# supplemental_reference is the ONLY optional entry key (Codex 342/346):
# an operator-registered, hash-pinned comparison against a piece of
# already-published reference data (today only paper_analytical_0_26),
# never a second run/history/candidate. Existing entries that omit it
# resolve exactly as before -- see resolve_entry.
_OPTIONAL_ENTRY_KEYS = {'supplemental_reference'}
SUPPLEMENTAL_REFERENCE_SCHEMA = 'ohq-slope.a1-supplemental-reference.v1'
_SUPPORTED_SUPPLEMENTAL_PURPOSES = {'paper_analytical_0_26'}
_SUPPLEMENTAL_REFERENCE_KEYS = {'schema', 'purpose', 'case_id', 'source_path', 'expected_sha256', 'units', 'label'}
# Fixed today (Codex 342: "units hours/dimensionless FS") -- not yet a
# per-purpose registry, since only one purpose is supported.
_SUPPLEMENTAL_UNITS = {'time': 'hours', 'value': 'dimensionless_fs'}
# Codex 324: a documented, bounded selector grammar -- alphanumeric first
# character, then alphanumeric/underscore/hyphen/dot, 1-64 characters total.
# No slash (path-shaped), no whitespace/control character, no leading dot/
# dash/underscore (so a traversal-shaped or hidden-file-shaped string such as
# '../bad/control\n' or '../../run' is rejected here rather than merely
# relying on these being dict keys today, per 322's identifier-safety
# requirement ahead of any future route/UI binding).
_ID_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
_HEX64_PATTERN = re.compile(r'^[0-9a-f]{64}$')


class CatalogError(ValueError):
    """A malformed catalog file, or an unknown/stale/mismatched registered entry."""


def load_catalog(path):
    """Reads and structurally validates an operator's catalog file. Raises
    CatalogError (never silently drops or repairs a bad entry) for: missing
    file, invalid JSON, an unsupported top-level/entry key, a wrong schema
    string, a non-list `cases`, a non-object entry, a missing/extra key in
    an entry, a case_id/run_id that is not a nonempty string matching the
    documented ID grammar (alphanumeric first character, then alphanumeric/
    underscore/hyphen/dot, max 64 characters -- no slash, whitespace, control
    character, or other traversal-shaped content), a duplicate (case_id,
    run_id) pair, an expected_history_sha256 that is not a real 64-character
    lowercase-hex digest, a workflow_config that is not an object or that
    redundantly declares its own `run` (the entry's own `run` field is the
    only source of that path), or a workflow_config missing its own explicit
    case_id.

    Does NOT touch the filesystem beyond the catalog file itself -- whether
    each registered run still exists/matches is checked later, per entry, by
    `resolve_entry`, not here. An operator can therefore inspect a catalog's
    structure even while a registered run is temporarily unavailable.

    The returned dict's `source` (path/sha256 of the catalog file itself)
    exists so a caller that records provenance (backend.server.Jobs) can
    name exactly which catalog version was in effect for a job, without a
    second read of the file. A hand-built catalog dict (as several tests in
    tests/test_archived_catalog.py construct directly, bypassing this
    function) may omit `source`; only provenance recording needs it, never
    `resolve_entry`/`list_entries` themselves."""
    path = Path(path)
    if not path.is_file():
        raise CatalogError(f'Archive catalog file not found: {path}')
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise CatalogError(f'Archive catalog at {path} is not readable/valid JSON: {exc}') from exc
    if not isinstance(raw, dict):
        raise CatalogError(f'Archive catalog at {path} must be a JSON object.')
    unsupported = sorted(set(raw) - _TOP_LEVEL_KEYS)
    if unsupported:
        raise CatalogError(f'Archive catalog declares unsupported top-level key(s) {unsupported}; '
                            f'only {sorted(_TOP_LEVEL_KEYS)} are supported.')
    if raw.get('schema') != CATALOG_SCHEMA:
        raise CatalogError(f"Archive catalog schema must be {CATALOG_SCHEMA!r}; got {raw.get('schema')!r}.")
    cases = raw.get('cases')
    if not isinstance(cases, list):
        raise CatalogError('Archive catalog "cases" must be a list.')

    entries = {}
    for index, entry in enumerate(cases):
        if not isinstance(entry, dict):
            raise CatalogError(f'Archive catalog cases[{index}] must be an object.')
        missing = sorted(_ENTRY_KEYS - set(entry))
        extra = sorted(set(entry) - _ENTRY_KEYS - _OPTIONAL_ENTRY_KEYS)
        if missing or extra:
            raise CatalogError(f'Archive catalog cases[{index}] missing {missing}, unexpected {extra}; '
                                f'each entry needs exactly {sorted(_ENTRY_KEYS)}, optionally also '
                                f'{sorted(_OPTIONAL_ENTRY_KEYS)}.')
        case_id, run_id = entry['case_id'], entry['run_id']
        if (not isinstance(case_id, str) or not _ID_PATTERN.fullmatch(case_id)
                or not isinstance(run_id, str) or not _ID_PATTERN.fullmatch(run_id)):
            raise CatalogError(f'Archive catalog cases[{index}]: case_id/run_id must match the documented '
                                f'ID grammar {_ID_PATTERN.pattern!r} (got case_id={case_id!r}, run_id={run_id!r}).')
        key = (case_id, run_id)
        if key in entries:
            raise CatalogError(f'Archive catalog declares duplicate case_id/run_id {key!r}.')
        if not isinstance(entry.get('label'), str) or not entry['label']:
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): label must be a nonempty string.')
        if not isinstance(entry.get('run'), str) or not entry['run']:
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): run must be a nonempty string path.')
        if not isinstance(entry.get('expected_history_sha256'), str) or not _HEX64_PATTERN.fullmatch(
                entry['expected_history_sha256']):
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): expected_history_sha256 must be a '
                                f'real 64-character lowercase-hex sha256 digest.')
        workflow_config = entry.get('workflow_config')
        if not isinstance(workflow_config, dict):
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): workflow_config must be an object.')
        if 'run' in workflow_config:
            raise CatalogError(f"Archive catalog cases[{index}] ({key!r}): workflow_config must not declare its "
                                f"own 'run' -- the entry's own run field is the only source of that path.")
        if 'analytical_csv' in workflow_config:
            raise CatalogError(f"Archive catalog cases[{index}] ({key!r}): workflow_config must not declare its "
                                f"own 'analytical_csv' -- the entry's own supplemental_reference, once resolved, "
                                f"is the only source of that path.")
        if not isinstance(workflow_config.get('case_id'), str) or not workflow_config['case_id']:
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): workflow_config must explicitly '
                                f'declare a nonempty case_id (never relies on an implicit default).')
        supplemental = entry.get('supplemental_reference')
        if supplemental is not None:
            _validate_supplemental_reference_shape(supplemental, case_id, key, index)
        entries[key] = entry
    return {'schema': CATALOG_SCHEMA, 'entries': entries,
            'source': {'path': str(path.resolve()), 'sha256': sha256(path)}}


def _validate_supplemental_reference_shape(supplemental, case_id, key, index):
    """Structural-only (mirrors the rest of load_catalog): schema/purpose/
    case_id/units are fixed literals, source_path/label are nonempty
    strings, expected_sha256 is a real digest shape -- never touches the
    filesystem (whether the file still matches is resolve_entry's job,
    exactly like expected_history_sha256 above)."""
    if not isinstance(supplemental, dict):
        raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): supplemental_reference must be an object.')
    missing = sorted(_SUPPLEMENTAL_REFERENCE_KEYS - set(supplemental))
    extra = sorted(set(supplemental) - _SUPPLEMENTAL_REFERENCE_KEYS)
    if missing or extra:
        raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): supplemental_reference missing {missing}, '
                            f'unexpected {extra}; needs exactly {sorted(_SUPPLEMENTAL_REFERENCE_KEYS)}.')
    if supplemental['schema'] != SUPPLEMENTAL_REFERENCE_SCHEMA:
        raise CatalogError(f"Archive catalog cases[{index}] ({key!r}): supplemental_reference schema must be "
                            f"{SUPPLEMENTAL_REFERENCE_SCHEMA!r}; got {supplemental['schema']!r}.")
    if supplemental['purpose'] not in _SUPPORTED_SUPPLEMENTAL_PURPOSES:
        raise CatalogError(f"Archive catalog cases[{index}] ({key!r}): supplemental_reference purpose must be one "
                            f"of {sorted(_SUPPORTED_SUPPLEMENTAL_PURPOSES)}; got {supplemental['purpose']!r}.")
    if supplemental['case_id'] != case_id:
        raise CatalogError(f"Archive catalog cases[{index}] ({key!r}): supplemental_reference case_id "
                            f"{supplemental['case_id']!r} must match the entry's own case_id {case_id!r}.")
    if not isinstance(supplemental['source_path'], str) or not supplemental['source_path']:
        raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): supplemental_reference source_path must be '
                            f'a nonempty string path.')
    if not isinstance(supplemental['expected_sha256'], str) or not _HEX64_PATTERN.fullmatch(
            supplemental['expected_sha256']):
        raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): supplemental_reference expected_sha256 '
                            f'must be a real 64-character lowercase-hex sha256 digest.')
    if supplemental['units'] != _SUPPLEMENTAL_UNITS:
        raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): supplemental_reference units must be '
                            f'exactly {_SUPPLEMENTAL_UNITS!r}; got {supplemental["units"]!r}.')
    if not isinstance(supplemental['label'], str) or not supplemental['label']:
        raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): supplemental_reference label must be a '
                            f'nonempty string.')


def resolve_entry(catalog, case_id, run_id):
    """Looks up (case_id, run_id) in an already-loaded catalog and
    independently re-verifies it is still current before returning anything.
    Raises CatalogError for: an unregistered (case_id, run_id); a run
    directory that now fails `load_run`'s own manifest/completion/history-
    hash checks (moved, deleted, truncated, or tampered since registration);
    a history that has changed since this entry was catalogued (its current
    manifest history_sha256 no longer matches expected_history_sha256 --
    refused, never silently re-pointed at the new history); a workflow_
    config case_id that disagrees with the run's own manifest case_id; or
    (per Codex's 324 review) a workflow_config that fails
    `a1_archived_workflow.validate_config`'s own pure preflight shape check
    (missing a calibration stage, an unsupported key such as seismic_load,
    or a wrong model_variant/window binding) -- so a structurally-broken
    entry is never reported available, even though no stage has run; or
    (Codex 342/346) a registered supplemental_reference whose source_path's
    current bytes no longer hash to its pinned expected_sha256.

    On success, returns (workflow_config, label, manifest): workflow_config
    is ready to pass to `a1_archived_workflow.run_workflow` unchanged (it
    still carries its own case_id and now also `run`, and `analytical_csv`
    when a supplemental_reference was registered and just re-verified);
    run_workflow performs its own independent load_run/hash check and its
    own call to the same validate_config again at execution time --
    deliberate redundancy, not a second different check."""
    key = (case_id, run_id)
    entry = catalog['entries'].get(key)
    if entry is None:
        raise CatalogError(f'Unknown registered case_id/run_id {key!r}.')
    try:
        manifest, _ = load_run(entry['run'])
    except (OSError, ValueError) as exc:
        raise CatalogError(f'Registered run for {key!r} failed independent verification: {exc}') from exc
    if manifest['history_sha256'] != entry['expected_history_sha256']:
        raise CatalogError(
            f"Registered run for {key!r} has changed since it was catalogued: catalog expects history_sha256 "
            f"{entry['expected_history_sha256']!r}, the run now has {manifest['history_sha256']!r}. Refusing to "
            f"silently use a different history; re-register deliberately if this change is expected.")
    declared_case_id = entry['workflow_config']['case_id']
    if manifest['case_id'] != declared_case_id:
        raise CatalogError(
            f"Registered run for {key!r} has manifest case_id {manifest['case_id']!r}, but the catalog's "
            f"workflow_config declares case_id {declared_case_id!r}; refusing a mismatched case/run pair.")
    resolved_config = dict(entry['workflow_config'], run=entry['run'])
    supplemental = entry.get('supplemental_reference')
    if supplemental is not None:
        # Re-verify the SAME immutable bytes the catalog pinned at registration --
        # mirrors expected_history_sha256 above: a changed file is refused, never
        # silently re-read as a different reference (Codex 342/346).
        try:
            actual_sha256 = sha256(Path(supplemental['source_path']))
        except OSError as exc:
            raise CatalogError(f"Registered entry for {key!r} has a supplemental_reference source_path that "
                                f"failed independent verification: {exc}") from exc
        if actual_sha256 != supplemental['expected_sha256']:
            raise CatalogError(
                f"Registered entry for {key!r} has a supplemental_reference that has changed since it was "
                f"catalogued: catalog expects sha256 {supplemental['expected_sha256']!r}, the file now has "
                f"{actual_sha256!r}. Refusing to silently use a different file; re-register deliberately if "
                f"this change is expected.")
        resolved_config['analytical_csv'] = supplemental['source_path']
    try:
        validate_config(resolved_config)
    except ValueError as exc:
        raise CatalogError(f'Registered entry for {key!r} has an invalid workflow_config, caught by preflight '
                            f'before any job could be queued: {exc}') from exc
    for stage_name, stage in resolved_config.get('calibration_stages', {}).items():
        # ALWAYS constructed (per Codex's 330 review): a registered candidate_u must
        # genuinely match this archived run's own bound params_A1.json snapshot,
        # whether or not the entry also declares an optional parameter_provenance/
        # candidate_parameters -- gating this behind "only if declared" (this
        # module's own prior approach) left an undeclared wrong candidate unchecked.
        try:
            backend = ArchivedHistoryBackend(resolved_config['run'], stage['model_variant'],
                                              resolved_config['case_id'])
        except ValueError as exc:
            raise CatalogError(f"Registered entry for {key!r} has an invalid calibration_stages[{stage_name!r}], "
                                f"caught by preflight before any job could be queued: {exc}") from exc
        try:
            check_candidate_u_matches_bound_parameters(stage['candidate_u'], backend)
        except ValueError as exc:
            raise CatalogError(f"Registered entry for {key!r} has an invalid calibration_stages[{stage_name!r}]"
                                f".candidate_u, caught by preflight before any job could be queued: {exc}") from exc
        # check_declared_provenance is already a no-op when neither optional field is
        # declared -- called unconditionally, it supplements the always-on check
        # above, never replaces it.
        try:
            check_declared_provenance(stage, backend)
        except ValueError as exc:
            raise CatalogError(
                f"Registered entry for {key!r} has a calibration_stages[{stage_name!r}] declared "
                f"provenance that is caught by preflight before any job could be queued: {exc}") from exc
    return resolved_config, entry['label'], manifest


def list_entries(catalog):
    """Public, browser-safe listing: id/label/availability only, never a raw
    path or the workflow_config itself. `available=False` carries a short
    `detail` (the CatalogError's own message) so an operator-facing view can
    explain a stale/moved run concisely rather than show a broken button.
    `has_supplemental_reference` is the one exception to "no raw path" --
    just a boolean flag (never the source_path/hash themselves) so a listing
    view can show a badge before any job runs (Codex 342 point 3)."""
    results = []
    for case_id, run_id in sorted(catalog['entries']):
        entry = catalog['entries'][(case_id, run_id)]
        has_supplemental = entry.get('supplemental_reference') is not None
        try:
            resolve_entry(catalog, case_id, run_id)
        except CatalogError as exc:
            results.append(dict(case_id=case_id, run_id=run_id, label=entry['label'],
                                 available=False, detail=str(exc),
                                 has_supplemental_reference=has_supplemental))
        else:
            results.append(dict(case_id=case_id, run_id=run_id, label=entry['label'],
                                 available=True, detail=None,
                                 has_supplemental_reference=has_supplemental))
    return results
