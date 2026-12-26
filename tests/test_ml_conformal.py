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
