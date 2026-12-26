import unittest
import numpy as np
from validation.ml_scenario_protocol import (
    build_scenario_set, assert_frozen_protocol_unchanged, PARAMETER_RANGES, PARAMETER_ORDER)


class ScenarioProtocolTests(unittest.TestCase):
    def test_same_seed_reproduces_the_same_scenario_set(self):
        a = build_scenario_set(n_scenarios=50, seed=1)
        b = build_scenario_set(n_scenarios=50, seed=1)
        self.assertTrue(np.array_equal(a.params, b.params))
        self.assertTrue(assert_frozen_protocol_unchanged(a))

    def test_different_seed_gives_different_params(self):
        a = build_scenario_set(n_scenarios=50, seed=1)
        b = build_scenario_set(n_scenarios=50, seed=2)
        self.assertFalse(np.array_equal(a.params, b.params))

    def test_splits_partition_every_scenario_exactly_once(self):
        s = build_scenario_set(n_scenarios=80, seed=3)
        counts = {k: int((s.split == k).sum()) for k in ('train', 'calibration', 'test')}
        self.assertEqual(sum(counts.values()), 80)
        self.assertEqual(counts['train'], 40)
        self.assertEqual(counts['calibration'], 20)
        self.assertEqual(counts['test'], 20)

    def test_params_stay_within_declared_ranges(self):
        s = build_scenario_set(n_scenarios=300, seed=4)
        for j, key in enumerate(PARAMETER_ORDER):
            lo, hi = PARAMETER_RANGES[key]
            self.assertGreaterEqual(s.params[:, j].min(), lo)
            self.assertLessEqual(s.params[:, j].max(), hi)

    def test_tampered_scenario_set_is_rejected(self):
        s = build_scenario_set(n_scenarios=20, seed=5)
        s.params[0, 0] += 1.0
        with self.assertRaises(AssertionError):
            assert_frozen_protocol_unchanged(s)

    def test_split_membership_swap_is_rejected_even_though_counts_match(self):
        # Codex phase113 review: swapping one 'train' and one 'calibration'
        # label preserves every category count, so a counts-only check
        # passes it undetected. Membership must be compared directly.
        s = build_scenario_set(n_scenarios=40, seed=17)
        i = np.flatnonzero(s.split == 'train')[0]
        j = np.flatnonzero(s.split == 'calibration')[0]
        original = s.split.copy()
        s.split[i], s.split[j] = s.split[j], s.split[i]
        self.assertFalse(np.array_equal(s.split, original))  # the swap did something
        with self.assertRaises(AssertionError):
            assert_frozen_protocol_unchanged(s)


if __name__ == '__main__':
    unittest.main()
