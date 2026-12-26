"""Frozen scenario/parameter/train-calibration-test split protocol for the paper's ML/conformal contribution (priority 5); see docs/ml_conformal_protocol.md."""
from dataclasses import dataclass
from pathlib import Path
import csv
import hashlib
import io
import json
import numpy as np

FROZEN_MANIFEST_PATH = Path(__file__).resolve().parent / 'frozen_protocol_manifest.json'
CANONICAL_DESIGN_PATH = Path(__file__).resolve().parent / 'canonical_scenario_design_v1.csv'

PROTOCOL_VERSION = 'ohq-slope-ml-scenario-protocol-v1'
GENERATOR = {'name': 'latin_hypercube_uniform_shuffle', 'version': 'v1'}

SEED = 20261226

PARAMETER_RANGES = {
    'ksat_m_day':       (0.03, 2.0),
    'theta_sat':        (0.20, 0.45),
    'rainfall_mult':    (0.7, 1.3),
    'initial_head_m':   (-1.2, -0.3),
}
PARAMETER_ORDER = tuple(PARAMETER_RANGES.keys())
PARAMETER_UNITS = {
    'ksat_m_day':       'm/day',
    'theta_sat':        'fraction (-)',
    'rainfall_mult':    'dimensionless multiplier (-)',
    'initial_head_m':   'm',
}

N_SCENARIOS = 500
SPLIT_FRACTIONS = dict(train=0.5, calibration=0.25, test=0.25)


@dataclass
class ScenarioSet:
    params: np.ndarray
    split: np.ndarray
    seed: int = SEED


def latin_hypercube(n, d, rng):
    cut = np.linspace(0, 1, n + 1)
    u = rng.uniform(size=(n, d))
    points = np.empty((n, d))
    for j in range(d):
        bin_idx = rng.permutation(n)
        points[:, j] = cut[bin_idx] + u[:, j] * (cut[bin_idx + 1] - cut[bin_idx])
    return points


def build_scenario_set(n_scenarios=N_SCENARIOS, seed=SEED):
    """Builds one fixed Latin-hypercube scenario design and a uniformly
    random train/calibration/test label assignment over it.

    The scenarios themselves are a space-filling LHS design, not an i.i.d.
    sample -- LHS stratifies each parameter dimension on purpose, so draws
    are dependent by construction. What split-CQR's marginal-coverage
    guarantee actually needs is that calibration and test SCORES be
    exchangeable; that holds here because, conditional on this one fixed
    design, `rng.shuffle` assigns labels uniformly at random, so every
    equal-size calibration/test partition of these particular scenarios is
    equally likely. This says nothing about robustness to a shifted design
    (a different rainfall/moisture regime, say) or about conditional
    (rather than marginal) coverage -- see docs/ml_conformal_protocol.md
    (Codex phase113 review).
    """
    rng = np.random.default_rng(seed)
    d = len(PARAMETER_ORDER)
    unit = latin_hypercube(n_scenarios, d, rng)
    lo = np.array([PARAMETER_RANGES[k][0] for k in PARAMETER_ORDER])
    hi = np.array([PARAMETER_RANGES[k][1] for k in PARAMETER_ORDER])
    params = lo + unit * (hi - lo)

    n_train = int(round(n_scenarios * SPLIT_FRACTIONS['train']))
    n_cal = int(round(n_scenarios * SPLIT_FRACTIONS['calibration']))
    labels = np.array(['train'] * n_train + ['calibration'] * n_cal
                       + ['test'] * (n_scenarios - n_train - n_cal))
    rng.shuffle(labels)

    return ScenarioSet(params=params, split=labels, seed=seed)


def _current_configuration():
    return {
        'protocol_version': PROTOCOL_VERSION,
        'generator': dict(GENERATOR),
        'seed': SEED,
        'parameter_order': list(PARAMETER_ORDER),
        'parameter_ranges': {k: list(v) for k, v in PARAMETER_RANGES.items()},
        'parameter_units': dict(PARAMETER_UNITS),
        'n_scenarios': N_SCENARIOS,
        'split_fractions': dict(SPLIT_FRACTIONS),
    }


def assert_configuration_matches_frozen_manifest(manifest_path=FROZEN_MANIFEST_PATH):
    """Compares the live SEED/PARAMETER_ORDER/PARAMETER_RANGES/N_SCENARIOS/
    SPLIT_FRACTIONS against a manifest file recorded when the protocol was
    first frozen, independently of the current code.

    This closes a gap assert_frozen_protocol_unchanged's regenerate-and-
    compare check cannot: that check rebuilds a scenario set using
    whatever the current live configuration happens to be, so if the
    configuration itself silently drifted (e.g. PARAMETER_RANGES edited)
    between two calls, the "fresh" regeneration and the set being checked
    are both built under the same (drifted) configuration and trivially
    agree with each other -- a changed-config scenario set then passes as
    "unchanged" (Codex review, Progress/116_Codex_ML_Correction_Review_2026-12-26).
    Comparing the live configuration against a file written independently
    of the current code catches that drift instead of assuming it absent.
    """
    manifest_path = Path(manifest_path)
    if not manifest_path.exists():
        raise AssertionError(f'frozen protocol manifest not found at {manifest_path}')
    recorded = json.loads(manifest_path.read_text())['configuration']
    current = _current_configuration()
    if current != recorded:
        raise AssertionError(
            f'live configuration differs from frozen manifest at {manifest_path}: '
            f'current={current} recorded={recorded}')
    return True


def assert_frozen_protocol_unchanged(scenario_set):
    """Generic reproducibility helper: re-derives the GIVEN scenario set
    from its own stated seed/size and checks it matches.

    This works for any scenario_set, including a small test fixture
    (n_scenarios=40, seed=17, say) -- it certifies only that the set
    reproduces itself deterministically, NOT that it is the canonical
    500-scenario, seed=20261226 study design the paper actually uses. A
    non-canonical scenario_set passes this function, correctly (it IS
    reproducible), while still not being the frozen study: use
    assert_is_canonical_study_design for that distinct, stricter claim
    (Codex review, Progress/117_Codex_PWP_v2_Review_2026-12-26: "Keep a
    generic small-test helper distinct from a strict canonical-study
    verifier").

    Also checks the live configuration itself against the persisted
    frozen manifest first (see assert_configuration_matches_frozen_manifest):
    without that, a scenario set built after a silent configuration edit
    would otherwise pass this function's own regenerate-and-compare check.

    Compares split assignment by exact per-scenario membership
    (np.array_equal on the label array itself), not merely by category
    counts: swapping one 'train' and one 'calibration' label preserves
    every count but changes which scenario is in which split, and must be
    caught here (Codex phase113 review).
    """
    assert_configuration_matches_frozen_manifest()
    fresh = build_scenario_set(n_scenarios=len(scenario_set.params), seed=scenario_set.seed)
    if not np.array_equal(fresh.params, scenario_set.params):
        raise AssertionError('scenario params changed -- protocol is not frozen')
    if not np.array_equal(fresh.split, scenario_set.split):
        raise AssertionError('scenario split assignment changed -- protocol is not frozen')
    counts = {k: int((scenario_set.split == k).sum()) for k in ('train', 'calibration', 'test')}
    if not (counts['train'] > 0 and counts['calibration'] > 0 and counts['test'] > 0):
        raise AssertionError('a split is empty')
    return True


def _canonical_rows(scenario_set):
    """The exportable row representation: a stable scenario_id (array
    position, 0-based), each parameter, and the split label."""
    rows = []
    for i in range(len(scenario_set.params)):
        row = {'scenario_id': i}
        for j, key in enumerate(PARAMETER_ORDER):
            row[key] = float(scenario_set.params[i, j])
        row['split'] = str(scenario_set.split[i])
        rows.append(row)
    return rows


def _csv_fieldnames():
    return ['scenario_id'] + list(PARAMETER_ORDER) + ['split']


def _read_canonical_csv(path):
    rows = []
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            row = {'scenario_id': int(r['scenario_id'])}
            for key in PARAMETER_ORDER:
                row[key] = float(r[key])
            row['split'] = r['split']
            rows.append(row)
    return rows


def _rows_to_csv_text(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_csv_fieldnames())
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def export_canonical_design(path=CANONICAL_DESIGN_PATH, n_scenarios=N_SCENARIOS, seed=SEED, overwrite=False):
    """Writes the canonical scenario design (stable scenario_id, every
    parameter, split label) to a CSV, so the frozen study design can be
    checked against a persisted, human-readable export -- not only ever
    against another live regeneration (Codex review,
    Progress/117_Codex_PWP_v2_Review_2026-12-26: "complete the
    actual-design export/verify ... exact rows/membership"). Returns the
    written file's sha256.

    Refuses to overwrite an existing file whose content differs from what
    would be written (a genuinely different design), unless overwrite=True
    is passed explicitly: a generic export call must not be able to
    silently replace the frozen canonical reference with a different
    design at the same path. Re-exporting the SAME design is always a
    harmless no-op, proven identical byte-for-byte, not merely assumed.
    Nothing is written to disk when refused -- the content is compared
    before any write is attempted (Codex review,
    Progress/118_Codex_Canonical_Manifest_Review_2026-12-26: "Refuse
    conflicting existing outputs by default, or permit only a proven
    byte-identical idempotent no-op").
    """
    scenario_set = build_scenario_set(n_scenarios=n_scenarios, seed=seed)
    rows = _canonical_rows(scenario_set)
    # Compared and written as bytes throughout, never via text-mode
    # read_text/write_text: csv.DictWriter's default '\r\n' line
    # terminator survives a raw write unchanged, but read_text()'s
    # universal-newline translation silently collapses it to '\n' on
    # read, which would make a byte-identical re-export of the SAME
    # design look "different" by line-ending alone and wrongly refuse.
    data = _rows_to_csv_text(rows).encode('utf-8')
    path = Path(path)
    if path.exists():
        existing = path.read_bytes()
        if existing != data and not overwrite:
            raise FileExistsError(
                f'{path} already exists with different content (a different '
                f'design); refusing to silently overwrite it. Pass overwrite=True '
                f'if replacing it with the n_scenarios={n_scenarios}, seed={seed} '
                f'design is intended.')
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def assert_canonical_design_unchanged(manifest_path=FROZEN_MANIFEST_PATH, path=None):
    """Verifies the persisted canonical scenario design two ways: (a)
    against its own recorded digest in the frozen manifest, catching
    direct tampering of the exported file, and (b) against a fresh
    regeneration from the LIVE build_scenario_set/latin_hypercube code at
    the canonical seed/size, catching a silent algorithm-level change
    that assert_frozen_protocol_unchanged's live-regeneration-vs-live-
    regeneration comparison cannot (Codex review,
    Progress/117_Codex_PWP_v2_Review_2026-12-26: "generator
    identity/digest ... roundtrip/drift tests").

    Validates the configuration of the GIVEN manifest_path (forwarding it
    to assert_configuration_matches_frozen_manifest), not always the
    repository's default manifest; when path is not given explicitly, the
    CSV location is resolved relative to that SAME given manifest_path
    (from its own canonical_design_path field), not a separately-defaulted
    path. Without both of these, a caller supplying its own manifest_path
    would have its configuration silently checked against the default
    manifest instead, and its design file silently checked against the
    default CSV instead -- an older version of this function did exactly
    that (Codex review, Progress/118_Codex_Canonical_Manifest_Review_2026-12-26:
    "Propagate the supplied manifest and its resolved design path ...
    Do not silently consult a second reference").
    """
    assert_configuration_matches_frozen_manifest(manifest_path=manifest_path)
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text())
    if path is None:
        path = manifest_path.parent / manifest['canonical_design_path']
    path = Path(path)
    if not path.exists():
        raise AssertionError(f'canonical scenario design not found at {path}')
    recorded_digest = manifest['canonical_design_sha256']
    actual_digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual_digest != recorded_digest:
        raise AssertionError(
            f'canonical design file at {path} does not match its recorded digest '
            f'(the persisted file was modified): recorded={recorded_digest} '
            f'actual={actual_digest}')

    recorded_rows = _read_canonical_csv(path)
    cfg = manifest['configuration']
    fresh = build_scenario_set(n_scenarios=cfg['n_scenarios'], seed=cfg['seed'])
    fresh_rows = _canonical_rows(fresh)
    if fresh_rows != recorded_rows:
        raise AssertionError(
            'live build_scenario_set/latin_hypercube regeneration no longer matches '
            'the persisted canonical design -- the generating algorithm changed even '
            'though the recorded configuration did not')
    return True


def assert_is_canonical_study_design(scenario_set, manifest_path=FROZEN_MANIFEST_PATH):
    """Strict canonical-study verifier: checks that a GIVEN scenario_set IS
    the canonical frozen study design (matching seed, scenario count, and
    exact content), not merely that it reproduces itself from its own
    stated seed -- which assert_frozen_protocol_unchanged alone accepts
    for any seed/size, including a small test fixture (Codex review,
    Progress/117_Codex_PWP_v2_Review_2026-12-26: a "noncanonical count 40
    seed 17 design" must not be accepted as if it were the 500-scenario,
    seed=20261226 canonical study).
    """
    manifest = json.loads(Path(manifest_path).read_text())
    cfg = manifest['configuration']
    if scenario_set.seed != cfg['seed']:
        raise AssertionError(
            f'scenario_set.seed={scenario_set.seed} does not match the canonical '
            f"study seed={cfg['seed']} -- this is not the canonical study design")
    if len(scenario_set.params) != cfg['n_scenarios']:
        raise AssertionError(
            f'scenario_set has {len(scenario_set.params)} scenarios, but the '
            f"canonical study design has {cfg['n_scenarios']} -- this is not "
            f'the canonical study design')
    assert_canonical_design_unchanged(manifest_path=manifest_path)
    canonical_path = Path(manifest_path).parent / manifest['canonical_design_path']
    recorded_rows = _read_canonical_csv(canonical_path)
    given_rows = _canonical_rows(scenario_set)
    if given_rows != recorded_rows:
        raise AssertionError(
            'scenario_set has the canonical seed and scenario count, but its '
            'content (params/split) does not match the persisted canonical design')
    return True
