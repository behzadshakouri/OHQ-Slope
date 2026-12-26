import unittest

from hydrology.a1_experiment_rainfall import (
    is_raining, intervals_h, apply_area_m3_per_h, schedule_m3_day, total_volume_m3,
    SLOPE_BODY_PLAN_AREA_M2, MODEL_BOX_PLAN_AREA_M2, TOTAL_HOURS,
)


class IsRainingTests(unittest.TestCase):
    def test_known_on_and_off_points(self):
        for t in (0., 1., 2.99, 4., 6.99, 16., 18.99):
            self.assertTrue(is_raining(t), msg=t)
        for t in (3., 3.99, 7., 7.99, 19., 19.99):
            self.assertFalse(is_raining(t), msg=t)

    def test_rejects_outside_documented_window(self):
        with self.assertRaises(ValueError):
            is_raining(-0.1)
        with self.assertRaises(ValueError):
            is_raining(20.)


class IntervalsTests(unittest.TestCase):
    def test_ten_intervals_covering_0_to_20_with_no_gap_or_overlap(self):
        ivs = intervals_h()
        self.assertEqual(len(ivs), 10)
        self.assertEqual(ivs[0][0], 0.)
        self.assertEqual(ivs[-1][1], TOTAL_HOURS)
        for (s0, e0, _), (s1, e1, _) in zip(ivs, ivs[1:]):
            self.assertEqual(e0, s1)
        for i, (s, e, on) in enumerate(ivs):
            self.assertEqual(on, i % 2 == 0)
            self.assertAlmostEqual(e - s, 3. if on else 1.)

    def test_five_complete_cycles(self):
        self.assertEqual(sum(1 for _, _, on in intervals_h() if on), 5)


class ConversionTests(unittest.TestCase):
    def test_slope_body_area_rate(self):
        self.assertAlmostEqual(apply_area_m3_per_h(SLOPE_BODY_PLAN_AREA_M2), 0.2025)

    def test_model_box_area_rate(self):
        self.assertAlmostEqual(apply_area_m3_per_h(MODEL_BOX_PLAN_AREA_M2), 0.30375)

    def test_schedule_matches_intervals_and_rate(self):
        sched = schedule_m3_day(SLOPE_BODY_PLAN_AREA_M2)
        ivs = intervals_h()
        self.assertEqual(len(sched), len(ivs))
        expected_on_rate = 0.2025 * 24.
        for (s, e, rate), (si, ei, on) in zip(sched, ivs):
            self.assertEqual((s, e), (si, ei))
            self.assertAlmostEqual(rate, expected_on_rate if on else 0.)

    def test_total_volume_matches_direct_sum(self):
        direct = sum((e - s) * rate / 24. for s, e, rate in schedule_m3_day(SLOPE_BODY_PLAN_AREA_M2))
        self.assertAlmostEqual(total_volume_m3(SLOPE_BODY_PLAN_AREA_M2), direct, places=10)
        self.assertAlmostEqual(total_volume_m3(SLOPE_BODY_PLAN_AREA_M2), 3.0375)

    def test_total_depth_cross_checks_figure8_cumulative(self):
        depth_mm = total_volume_m3(SLOPE_BODY_PLAN_AREA_M2) / SLOPE_BODY_PLAN_AREA_M2 * 1000.
        self.assertAlmostEqual(depth_mm, 1012.5)


if __name__ == '__main__':
    unittest.main()
