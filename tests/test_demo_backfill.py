"""End to end: build the synthetic database and backfill March like the DAG would."""
import sqlite3
import unittest
from datetime import date

from config.tables import TABLES
from demo import make_demo_db
from dq.checks import Status
from dq.config import load_tables
from dq.runner import backfill


class DemoBackfillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = sqlite3.connect(":memory:")
        make_demo_db.build(cls.conn)
        cls.runs = list(backfill(cls.conn, load_tables(TABLES), date(2026, 3, 1),
                                 date(2026, 3, 31)))
        cls.results = [r for _, results in cls.runs for r in results]
        cls.problems = {(r.table, r.name, r.partition, r.status)
                        for r in cls.results if r.status != Status.OK}

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_one_run_per_day(self):
        self.assertEqual(len(self.runs), 31)

    def test_missing_day(self):
        self.assertIn(("trips", "missing_partition", make_demo_db.MISSING_DAY, Status.FAIL),
                      self.problems)

    def test_half_volume_day(self):
        self.assertIn(("sensor_readings", "row_count", make_demo_db.HALF_VOLUME_DAY,
                       Status.FAIL), self.problems)

    def test_null_spike(self):
        self.assertIn(("sensor_readings", "null_ratio.temperature_c",
                       make_demo_db.NULL_SPIKE_DAY, Status.FAIL), self.problems)

    def test_late_update_found_by_the_run_after_the_load(self):
        found_on = [day for day, results in self.runs for r in results
                    if r.name == "late_arrival" and r.status == Status.WARN]
        self.assertEqual(found_on, [date(2026, 3, 23)])
        self.assertIn(("trips", "late_arrival", make_demo_db.LATE_DAY, Status.WARN),
                      self.problems)

    def test_nothing_else_is_flagged(self):
        # Includes the days right after the half-volume day: one bad day in
        # the baseline must not cause false alerts.
        self.assertEqual(len(self.problems), 4, sorted(self.problems))


if __name__ == "__main__":
    unittest.main()
