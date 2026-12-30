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

Two kinds of trust are kept separate on purpose:
  - STRUCTURAL validity of the catalog file itself (schema, required keys,
    no duplicate/malformed (case_id, run_id) pairs) -- checked once, here,
    at `load_catalog` time.
  - CURRENCY of a registered entry against the actual run on disk -- checked
    EVERY time that entry is resolved (`resolve_entry`), by independently
    re-hashing history.csv (via the already-accepted `validation.case_report
    .load_run`, the same check `run_workflow` repeats internally) against the
    hash the catalog recorded when the entry was registered. A run that has
    changed since registration is refused, not silently substituted.
This module deliberately does NOT duplicate `a1_archived_workflow`'s own
`_validate_config` (calibration_stages key/binding checks): that is a
private detail of an already-accepted module, and calling `run_workflow`
itself (by a future job-dispatch tick, or by this module's own tests against
the real registered entry) exercises it for free the moment a resolved
config is actually used -- reinventing it here would risk drifting out of
sync with the one accepted implementation.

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
from pathlib import Path

from validation.case_report import load_run

CATALOG_SCHEMA = 'ohq-slope.archived-case-catalog.v1'
_TOP_LEVEL_KEYS = {'schema', 'cases'}
_ENTRY_KEYS = {'case_id', 'run_id', 'label', 'run', 'expected_history_sha256', 'workflow_config'}


class CatalogError(ValueError):
    """A malformed catalog file, or an unknown/stale/mismatched registered entry."""


def load_catalog(path):
    """Reads and structurally validates an operator's catalog file. Raises
    CatalogError (never silently drops or repairs a bad entry) for: missing
    file, invalid JSON, an unsupported top-level/entry key, a wrong schema
    string, a non-list `cases`, a non-object entry, a missing/extra key in
    an entry, an empty/non-string case_id or run_id, a duplicate (case_id,
    run_id) pair, a workflow_config that is not an object or that redundantly
    declares its own `run` (the entry's own `run` field is the only source
    of that path), or a workflow_config missing its own explicit case_id.

    Does NOT touch the filesystem beyond the catalog file itself -- whether
    each registered run still exists/matches is checked later, per entry, by
    `resolve_entry`, not here. An operator can therefore inspect a catalog's
    structure even while a registered run is temporarily unavailable."""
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
        missing, extra = sorted(_ENTRY_KEYS - set(entry)), sorted(set(entry) - _ENTRY_KEYS)
        if missing or extra:
            raise CatalogError(f'Archive catalog cases[{index}] missing {missing}, unexpected {extra}; '
                                f'each entry needs exactly {sorted(_ENTRY_KEYS)}.')
        case_id, run_id = entry['case_id'], entry['run_id']
        if not isinstance(case_id, str) or not case_id or not isinstance(run_id, str) or not run_id:
            raise CatalogError(f'Archive catalog cases[{index}]: case_id/run_id must be nonempty strings.')
        key = (case_id, run_id)
        if key in entries:
            raise CatalogError(f'Archive catalog declares duplicate case_id/run_id {key!r}.')
        if not isinstance(entry.get('label'), str) or not entry['label']:
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): label must be a nonempty string.')
        if not isinstance(entry.get('run'), str) or not entry['run']:
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): run must be a nonempty string path.')
        if not isinstance(entry.get('expected_history_sha256'), str) or not entry['expected_history_sha256']:
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): '
                                f'expected_history_sha256 must be a nonempty string.')
        workflow_config = entry.get('workflow_config')
        if not isinstance(workflow_config, dict):
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): workflow_config must be an object.')
        if 'run' in workflow_config:
            raise CatalogError(f"Archive catalog cases[{index}] ({key!r}): workflow_config must not declare its "
                                f"own 'run' -- the entry's own run field is the only source of that path.")
        if not isinstance(workflow_config.get('case_id'), str) or not workflow_config['case_id']:
            raise CatalogError(f'Archive catalog cases[{index}] ({key!r}): workflow_config must explicitly '
                                f'declare a nonempty case_id (never relies on an implicit default).')
        entries[key] = entry
    return {'schema': CATALOG_SCHEMA, 'entries': entries}


def resolve_entry(catalog, case_id, run_id):
    """Looks up (case_id, run_id) in an already-loaded catalog and
    independently re-verifies it is still current before returning anything.
    Raises CatalogError for: an unregistered (case_id, run_id); a run
    directory that now fails `load_run`'s own manifest/completion/history-
    hash checks (moved, deleted, truncated, or tampered since registration);
    a history that has changed since this entry was catalogued (its current
    manifest history_sha256 no longer matches expected_history_sha256 --
    refused, never silently re-pointed at the new history); or a workflow_
    config case_id that disagrees with the run's own manifest case_id.

    On success, returns (workflow_config, label, manifest): workflow_config
    is ready to pass to `a1_archived_workflow.run_workflow` unchanged (it
    still carries its own case_id and now also `run`); run_workflow performs
    its own independent load_run/hash check again and its own calibration_
    stages shape validation, so a resolved config's deeper shape is still
    enforced even though this function does not duplicate that check."""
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
    return dict(entry['workflow_config'], run=entry['run']), entry['label'], manifest


def list_entries(catalog):
    """Public, browser-safe listing: id/label/availability only, never a raw
    path or the workflow_config itself. `available=False` carries a short
    `detail` (the CatalogError's own message) so an operator-facing view can
    explain a stale/moved run concisely rather than show a broken button."""
    results = []
    for case_id, run_id in sorted(catalog['entries']):
        entry = catalog['entries'][(case_id, run_id)]
        try:
            resolve_entry(catalog, case_id, run_id)
        except CatalogError as exc:
            results.append(dict(case_id=case_id, run_id=run_id, label=entry['label'],
                                 available=False, detail=str(exc)))
        else:
            results.append(dict(case_id=case_id, run_id=run_id, label=entry['label'],
                                 available=True, detail=None))
    return results
