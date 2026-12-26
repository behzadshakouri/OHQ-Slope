"""Frozen scenario/parameter/train-calibration-test split protocol for the paper's ML/conformal contribution (priority 5); see docs/ml_conformal_protocol.md."""
from dataclasses import dataclass
import numpy as np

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


def assert_frozen_protocol_unchanged(scenario_set):
    """Re-derives the scenario set from its own seed and checks it matches.

    Compares split assignment by exact per-scenario membership
    (np.array_equal on the label array itself), not merely by category
    counts: swapping one 'train' and one 'calibration' label preserves
    every count but changes which scenario is in which split, and must be
    caught here (Codex phase113 review).
    """
    fresh = build_scenario_set(n_scenarios=len(scenario_set.params), seed=scenario_set.seed)
    if not np.array_equal(fresh.params, scenario_set.params):
        raise AssertionError('scenario params changed -- protocol is not frozen')
    if not np.array_equal(fresh.split, scenario_set.split):
        raise AssertionError('scenario split assignment changed -- protocol is not frozen')
    counts = {k: int((scenario_set.split == k).sum()) for k in ('train', 'calibration', 'test')}
    if not (counts['train'] > 0 and counts['calibration'] > 0 and counts['test'] > 0):
        raise AssertionError('a split is empty')
    return True
