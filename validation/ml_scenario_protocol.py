"""Frozen scenario/parameter/train-calibration-test split protocol for the paper's ML/conformal contribution (priority 5); see docs/ml_conformal_protocol.md."""
from dataclasses import dataclass
from pathlib import Path
import json
import numpy as np

FROZEN_MANIFEST_PATH = Path(__file__).resolve().parent / 'frozen_protocol_manifest.json'

SEED = 20261226

PARAMETER_RANGES = {
    'ksat_m_day':       (0.03, 2.0),
    'theta_sat':        (0.20, 0.45),
    'rainfall_mult':    (0.7, 1.3),
    'initial_head_m':   (-1.2, -0.3),
}
PARAMETER_ORDER = tuple(PARAMETER_RANGES.keys())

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
        'seed': SEED,
        'parameter_order': list(PARAMETER_ORDER),
        'parameter_ranges': {k: list(v) for k, v in PARAMETER_RANGES.items()},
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
    """Re-derives the scenario set from its own seed and checks it matches.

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
