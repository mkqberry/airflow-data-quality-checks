import json
import os
import unittest
from datetime import date
from unittest import mock

from dq import alert, checks, report

DAY = date(2026, 3, 12)
URL = "https://hooks.example.invalid/dq"


def ok_results():
    return [checks.check_missing_partition("trips", DAY, 1200),
            checks.check_null_ratio("trips", DAY, "driver_id", 1, 1200, 0.01)]


def failing_results():
    return ok_results() + [checks.check_missing_partition("sensor_readings", DAY, 0),
                           checks.check_late_arrival("trips", date(2026, 3, 10), 1000, 1200)]


class ReportTest(unittest.TestCase):
    def test_text_lists_only_problems_worst_first(self):
        lines = report.build_text(failing_results()).splitlines()
        self.assertEqual(lines[0], "Data quality 2026-03-10 to 2026-03-12: 1 FAIL, 1 WARN, 2 OK")
        self.assertTrue(lines[1].startswith("FAIL  2026-03-12  sensor_readings"))
        self.assertTrue(lines[2].startswith("WARN  2026-03-10  trips  late_arrival"))
        self.assertEqual(len(lines), 3)

    def test_text_when_all_ok(self):
        self.assertEqual(report.build_text(ok_results()),
                         "Data quality 2026-03-12: all 2 checks OK")

    def test_text_is_truncated(self):
        many = [checks.check_missing_partition(f"t{i}", DAY, 0) for i in range(30)]
        lines = report.build_text(many, max_lines=5).splitlines()
        self.assertEqual(lines[-1], "and 25 more")

    def test_json_summary(self):
        summary = json.loads(report.to_json(failing_results()))
        self.assertEqual(summary["status"], "FAIL")
        self.assertEqual(summary["counts"], {"OK": 2, "WARN": 1, "FAIL": 1})
        self.assertEqual(len(summary["problems"]), 2)


class AlertTest(unittest.TestCase):
    def test_skipped_when_everything_is_ok(self):
        with mock.patch.dict(os.environ, {alert.WEBHOOK_ENV: URL}), \
                mock.patch("urllib.request.urlopen") as urlopen:
            self.assertFalse(alert.notify(ok_results()))
        urlopen.assert_not_called()

    def test_warn_alone_does_not_alert(self):
        warn_only = ok_results() + [checks.check_late_arrival("trips", DAY, 1000, 1200)]
        with mock.patch.dict(os.environ, {alert.WEBHOOK_ENV: URL}), \
                mock.patch("urllib.request.urlopen") as urlopen:
            self.assertFalse(alert.notify(warn_only))
        urlopen.assert_not_called()

    def test_posts_text_on_failure(self):
        with mock.patch.dict(os.environ, {alert.WEBHOOK_ENV: URL}), \
                mock.patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            self.assertTrue(alert.notify(failing_results()))
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, URL)
        self.assertEqual(request.get_method(), "POST")
        self.assertIn("missing_partition", json.loads(request.data)["text"])

    def test_only_logs_without_url(self):
        env = {k: v for k, v in os.environ.items() if k != alert.WEBHOOK_ENV}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("urllib.request.urlopen") as urlopen, \
                self.assertLogs("dq.alert", level="WARNING"):
            self.assertFalse(alert.notify(failing_results()))
        urlopen.assert_not_called()

    def test_rejects_non_http_url(self):
        with self.assertRaises(ValueError):
            alert.send_text("x", url="file:///etc/passwd")


if __name__ == "__main__":
    unittest.main()
