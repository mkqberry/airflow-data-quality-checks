import unittest
from datetime import date, datetime

from dq import checks
from dq.checks import CheckResult, Status

DAY = date(2026, 3, 10)
NORMAL = [1000, 1012, 990, 1005, 998, 1020, 985, 1003, 1010, 995, 1001, 1008, 992, 1004]


class RowCountTest(unittest.TestCase):
    def test_normal_day_is_ok(self):
        result = checks.check_row_count("t", DAY, 1007, NORMAL)
        self.assertEqual(result.status, Status.OK)
        self.assertLess(result.expected_min, 1007)
        self.assertGreater(result.expected_max, 1007)

    def test_half_volume_fails(self):
        result = checks.check_row_count("t", DAY, 500, NORMAL)
        self.assertEqual(result.status, Status.FAIL)
        self.assertIn("median", result.message)

    def test_moderate_drop_warns(self):
        result = checks.check_row_count("t", DAY, 920, NORMAL)
        self.assertEqual(result.status, Status.WARN)

    def test_mad_baseline_ignores_one_outlier_day(self):
        with_outlier = NORMAL[:-1] + [100]
        center, spread = checks.median_baseline(with_outlier)
        clean_center, clean_spread = checks.median_baseline(NORMAL)
        self.assertAlmostEqual(center, clean_center, delta=5)
        self.assertAlmostEqual(spread, clean_spread, delta=5)
        # A mean and standard deviation baseline would widen enough to hide this drop.
        self.assertEqual(checks.check_row_count("t", DAY, 800, with_outlier).status, Status.FAIL)
        self.assertEqual(checks.check_row_count("t", DAY, 1003, with_outlier).status, Status.OK)

    def test_missing_days_are_not_part_of_the_baseline(self):
        result = checks.check_row_count("t", DAY, 1000, NORMAL[:7] + [0, 0])
        self.assertEqual(result.status, Status.OK)
        self.assertIn("median of last 7 days", result.message)

    def test_short_history_is_skipped(self):
        result = checks.check_row_count("t", DAY, 10, NORMAL[:3])
        self.assertEqual(result.status, Status.OK)
        self.assertIn("skipped", result.message)

    def test_constant_history_uses_spread_floor(self):
        self.assertEqual(checks.check_row_count("t", DAY, 1010, [1000] * 14).status, Status.OK)
        self.assertEqual(checks.check_row_count("t", DAY, 850, [1000] * 14).status, Status.FAIL)


class MissingPartitionTest(unittest.TestCase):
    def test_no_rows_fails(self):
        self.assertEqual(checks.check_missing_partition("t", DAY, 0).status, Status.FAIL)
        self.assertEqual(checks.check_missing_partition("t", DAY, None).status, Status.FAIL)

    def test_rows_present_ok(self):
        self.assertEqual(checks.check_missing_partition("t", DAY, 12).status, Status.OK)


class FreshnessTest(unittest.TestCase):
    AS_OF = datetime(2026, 3, 11, 6, 0)

    def test_complete_day_is_ok(self):
        result = checks.check_freshness("t", DAY, datetime(2026, 3, 10, 23, 40), self.AS_OF, 2)
        self.assertEqual(result.status, Status.OK)
        self.assertAlmostEqual(result.value, 0.33, places=2)

    def test_loader_stopped_mid_day_fails(self):
        result = checks.check_freshness("t", DAY, datetime(2026, 3, 10, 14, 0), self.AS_OF, 2)
        self.assertEqual(result.status, Status.FAIL)
        self.assertEqual(result.value, 10.0)

    def test_day_in_progress_uses_as_of(self):
        as_of = datetime(2026, 3, 10, 12, 0)
        latest = datetime(2026, 3, 10, 11, 30)
        self.assertEqual(checks.check_freshness("t", DAY, latest, as_of, 1).status, Status.OK)
        self.assertEqual(checks.check_freshness("t", DAY, latest, as_of, 0.25).status,
                         Status.FAIL)

    def test_no_events_fails(self):
        self.assertEqual(checks.check_freshness("t", DAY, None, self.AS_OF, 2).status,
                         Status.FAIL)


class NullRatioTest(unittest.TestCase):
    def test_spike_fails(self):
        result = checks.check_null_ratio("t", DAY, "temp", 350, 1000, 0.05)
        self.assertEqual(result.status, Status.FAIL)
        self.assertEqual(result.name, "null_ratio.temp")
        self.assertEqual(result.value, 0.35)

    def test_under_limit_ok(self):
        self.assertEqual(checks.check_null_ratio("t", DAY, "temp", 10, 1000, 0.05).status,
                         Status.OK)


class LateArrivalTest(unittest.TestCase):
    def test_growth_after_check_warns(self):
        result = checks.check_late_arrival("t", DAY, 1000, 1180)
        self.assertEqual(result.status, Status.WARN)
        self.assertIn("1000 to 1180", result.message)

    def test_unchanged_or_tiny_growth_ok(self):
        self.assertEqual(checks.check_late_arrival("t", DAY, 1000, 1000).status, Status.OK)
        self.assertEqual(checks.check_late_arrival("t", DAY, 1000, 1005).status, Status.OK)

    def test_empty_partition_filled_later_warns(self):
        self.assertEqual(checks.check_late_arrival("t", DAY, 0, 900).status, Status.WARN)


class ResultTest(unittest.TestCase):
    def test_dict_round_trip(self):
        result = checks.check_null_ratio("t", DAY, "c", 1, 10, 0.5)
        self.assertEqual(CheckResult.from_dict(result.to_dict()), result)
        self.assertEqual(result.to_dict()["partition"], "2026-03-10")

    def test_worst(self):
        ok = checks.check_missing_partition("t", DAY, 5)
        fail = checks.check_missing_partition("t", DAY, 0)
        self.assertEqual(checks.worst([ok, fail, ok]), Status.FAIL)
        self.assertEqual(checks.worst([]), Status.OK)


if __name__ == "__main__":
    unittest.main()
