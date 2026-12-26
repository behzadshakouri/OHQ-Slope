import math
import unittest
import numpy as np
from validation.ml_scenario_protocol import build_scenario_set, PARAMETER_ORDER
from validation.ml_conformal import (
    conformalize_cqr, picp, mpiw, interval_score, knn_quantile_surrogate,
    synthetic_target, run_smoke_test)


class MetricTests(unittest.TestCase):
    def test_picp_counts_points_strictly_inside_or_on_the_interval(self):
        y = np.array([0., 1., 2., 3.])
        lo = np.array([0., 0., 0., 0.])
        hi = np.array([1., 1., 1., 1.])
        self.assertEqual(picp(y, lo, hi), 0.5)

    def test_mpiw_is_the_mean_width(self):
        lo = np.array([0., 1.])
        hi = np.array([2., 5.])
        self.assertEqual(mpiw(lo, hi), 3.0)

    def test_interval_score_is_just_width_when_fully_covered(self):
        y = np.array([0.5])
        lo = np.array([0.])
        hi = np.array([1.])
        self.assertAlmostEqual(interval_score(y, lo, hi, alpha=0.1), 1.0)

    def test_interval_score_penalizes_a_miss_above_the_interval(self):
        y = np.array([2.0])
        lo = np.array([0.])
        hi = np.array([1.])
        alpha = 0.1
        expected = 1.0 + (2 / alpha) * 1.0
        self.assertAlmostEqual(interval_score(y, lo, hi, alpha=alpha), expected)

    def test_inverted_interval_has_zero_width_never_negative(self):
        # A sufficiently negative CQR correction can invert lo/hi (see
        # ConformalizeCqrTests below); mpiw must never report a negative
        # "size" for the resulting empty interval (Codex phase113 review).
        lo = np.array([9.0])
        hi = np.array([-9.0])
        self.assertEqual(mpiw(lo, hi), 0.0)

    def test_inverted_interval_never_covers_and_is_not_dropped_from_picp(self):
        y = np.array([0.0, 5.0])
        lo = np.array([9.0, 0.0])
        hi = np.array([-9.0, 1.0])
        # point 0 has an inverted (empty) interval: never covers; point 1 is
        # an ordinary interval that misses y=5. Denominator stays 2, not 1.
        self.assertEqual(picp(y, lo, hi), 0.0)

    def test_interval_score_penalizes_an_inverted_interval_as_a_large_miss(self):
        # Reproduces Codex's own example: calibration band [-10, 10] around
        # zero gives q_hat=-10; query [-1, 1] becomes [9, -9] (inverted).
        # The miss-penalty terms must use lo/hi as given (not reordered),
        # so this scores as a large miss, not a small or negative interval.
        y = np.array([0.0])
        lo = np.array([9.0])
        hi = np.array([-9.0])
        alpha = 0.1
        expected = 0.0 + (2 / alpha) * 9.0 + (2 / alpha) * 9.0
        self.assertAlmostEqual(interval_score(y, lo, hi, alpha=alpha), expected)
        self.assertGreater(interval_score(y, lo, hi, alpha=alpha), 0.0)


class ConformalizeCqrTests(unittest.TestCase):
    def test_zero_residual_calibration_gives_zero_inflation(self):
        cal_y = np.array([1., 2., 3., 4., 5.])
        q_hat = conformalize_cqr(cal_y.copy(), cal_y.copy(), cal_y, alpha=0.2)
        self.assertEqual(q_hat, 0.0)

    def test_margin_already_in_the_interval_gives_negative_inflation(self):
        cal_y = np.array([1., 2., 3., 4., 5.])
        cal_lo = cal_y - 1
        cal_hi = cal_y + 1
        q_hat = conformalize_cqr(cal_lo, cal_hi, cal_y, alpha=0.2)
        self.assertEqual(q_hat, -1.0)

    def test_inflation_grows_with_calibration_residuals(self):
        cal_y = np.array([0., 0., 0., 0., 10.])
        cal_lo = np.zeros(5)
        cal_hi = np.zeros(5)
        q_hat = conformalize_cqr(cal_lo, cal_hi, cal_y, alpha=0.2)
        self.assertGreater(q_hat, 0.0)

    def test_rank_matches_the_documented_one_based_order_statistic(self):
        # Codex phase113 review's own counterexamples: with cal_lo=cal_hi=0
        # and cal_y=1..n, each score equals its own index, so the k-th
        # smallest score is exactly k. Passing level=k/n into
        # numpy.quantile(method='higher') is NOT equivalent and previously
        # gave 9 (not 8) and 115 (not 114) for these two cases.
        for n, alpha, expected_rank in [(9, 0.2, 8), (125, 0.1, 114)]:
            with self.subTest(n=n, alpha=alpha):
                y = np.arange(1, n + 1, dtype=float)
                k = math.ceil((n + 1) * (1 - alpha))
                self.assertEqual(k, expected_rank)
                q_hat = conformalize_cqr(np.zeros(n), np.zeros(n), y, alpha=alpha)
                self.assertEqual(q_hat, float(expected_rank))

    def test_tied_scores_rank_is_well_defined(self):
        # A mix of tied and distinct scores: the required rank (k=4 of 6)
        # must count ties in sorted order, not collapse or skip them.
        cal_y = np.array([5., 5., 5., 5., 1., 9.])
        q_hat = conformalize_cqr(np.zeros(6), np.zeros(6), cal_y, alpha=0.5)
        k = math.ceil((6 + 1) * (1 - 0.5))
        self.assertEqual(k, 4)
        self.assertEqual(q_hat, 5.0)  # sorted scores [1,5,5,5,5,9]; 4th smallest is 5

    def test_insufficient_calibration_returns_explicit_infinity_not_silent_clip(self):
        # Codex phase113 review: n=4, alpha=0.1 needs rank 5 > n=4. The
        # previous code silently clipped to the max of only 4 scores;
        # the correct finite-sample-exact behavior is an unbounded
        # correction (+inf), signaling "not enough data", not a number.
        n, alpha = 4, 0.1
        k = math.ceil((n + 1) * (1 - alpha))
        self.assertGreater(k, n)
        y = np.arange(1, n + 1, dtype=float)
        q_hat = conformalize_cqr(np.zeros(n), np.zeros(n), y, alpha=alpha)
        self.assertEqual(q_hat, float('inf'))

    def test_infinite_correction_gives_trivial_full_coverage_interval(self):
        # An insufficient-calibration +inf correction should flow through
        # to an infinitely wide, trivially-covering interval, not a NaN or
        # a crash -- IEEE-754 inf arithmetic is relied on, verified here.
        q_hat = conformalize_cqr(np.zeros(4), np.zeros(4), np.arange(1., 5.), alpha=0.1)
        lo, hi = np.array([0.0]) - q_hat, np.array([0.0]) + q_hat
        self.assertTrue(np.isneginf(lo[0]) and np.isposinf(hi[0]))
        self.assertEqual(picp(np.array([12345.0]), lo, hi), 1.0)
        self.assertTrue(math.isinf(mpiw(lo, hi)))

    def test_rejects_out_of_range_alpha(self):
        with self.assertRaises(ValueError):
            conformalize_cqr(np.zeros(3), np.zeros(3), np.ones(3), alpha=0.0)
        with self.assertRaises(ValueError):
            conformalize_cqr(np.zeros(3), np.zeros(3), np.ones(3), alpha=1.0)

    def test_rejects_empty_calibration_set(self):
        with self.assertRaises(ValueError):
            conformalize_cqr(np.array([]), np.array([]), np.array([]), alpha=0.1)

    def test_rejects_mismatched_shapes(self):
        with self.assertRaises(ValueError):
            conformalize_cqr(np.zeros(3), np.zeros(4), np.ones(3), alpha=0.1)

    def test_rejects_non_finite_inputs(self):
        with self.assertRaises(ValueError):
            conformalize_cqr(np.array([0., np.nan]), np.zeros(2), np.ones(2), alpha=0.1)
        with self.assertRaises(ValueError):
            conformalize_cqr(np.zeros(2), np.array([0., np.inf]), np.ones(2), alpha=0.1)

    def test_rejects_base_quantiles_out_of_order(self):
        # cal_lo must be <= cal_hi elementwise; a surrogate producing
        # crossed base quantiles is a malformed input, not silently used.
        with self.assertRaises(ValueError):
            conformalize_cqr(np.array([1.0, 0.0]), np.array([0.0, 1.0]), np.zeros(2), alpha=0.1)


class KnnQuantileSurrogateTests(unittest.TestCase):
    def test_identical_training_targets_give_that_constant_as_every_quantile(self):
        x_train = np.random.default_rng(0).normal(size=(30, 2))
        y_train = np.full(30, 7.0)
        x_query = np.random.default_rng(1).normal(size=(5, 2))
        out = knn_quantile_surrogate(x_train, y_train, x_query, [0.1, 0.9], k=10)
        self.assertTrue(np.allclose(out, 7.0))


class SmokeTestMarginalCoverage(unittest.TestCase):
    def test_conformalized_coverage_is_close_to_the_nominal_target(self):
        s = build_scenario_set(n_scenarios=500, seed=20261226)
        r = run_smoke_test(s, PARAMETER_ORDER, alpha=0.10, k=25, n_repeats=30)
        self.assertAlmostEqual(r['conformalized']['picp_mean'], r['target_coverage'], delta=0.04)

    def test_synthetic_target_noise_is_heteroskedastic_as_designed(self):
        s = build_scenario_set(n_scenarios=200, seed=1)
        rng = np.random.default_rng(0)
        _, noise_scale = synthetic_target(s.params, PARAMETER_ORDER, rng)
        self.assertGreater(noise_scale.max(), noise_scale.min())


if __name__ == '__main__':
    unittest.main()
