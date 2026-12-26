import unittest
import numpy as np
import validation.ml_scenario_protocol as protocol
from validation.ml_scenario_protocol import (
    build_scenario_set, assert_frozen_protocol_unchanged,
    assert_configuration_matches_frozen_manifest, PARAMETER_RANGES, PARAMETER_ORDER)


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

    def test_configuration_matches_the_persisted_frozen_manifest(self):
        self.assertTrue(assert_configuration_matches_frozen_manifest())

    def test_silently_edited_configuration_is_rejected_even_though_regeneration_agrees_with_itself(self):
        # Codex follow-up review (Progress/116_Codex_ML_Correction_Review_2026-12-26):
        # mutating PARAMETER_RANGES and then building a new scenario set
        # under the mutated config previously passed
        # assert_frozen_protocol_unchanged, because the "fresh" regeneration
        # inside that check uses the same (already-mutated) live config and
        # so trivially agrees with the set being checked. The persisted
        # manifest comparison must catch this even though scenario-level
        # regeneration cannot.
        original = protocol.PARAMETER_RANGES['ksat_m_day']
        protocol.PARAMETER_RANGES['ksat_m_day'] = (original[0], original[1] + 0.1)
        try:
            new = protocol.build_scenario_set(n_scenarios=40, seed=17)
            with self.assertRaises(AssertionError):
                assert_frozen_protocol_unchanged(new)
            with self.assertRaises(AssertionError):
                assert_configuration_matches_frozen_manifest()
        finally:
            protocol.PARAMETER_RANGES['ksat_m_day'] = original
        # configuration restored: the normal case must pass again
        s = protocol.build_scenario_set(n_scenarios=40, seed=17)
        self.assertTrue(assert_frozen_protocol_unchanged(s))


if __name__ == '__main__':
    unittest.main()
