import sqlite3
import unittest
from datetime import date, datetime

from dq import state, stats
from dq.config import TableConfig

TABLE = TableConfig(
    name="orders",
    partition_column="order_date",
    event_time_column="created_ts",
    ingested_at_column="ingested_at",
    null_limits={"customer_id": 0.1},
)

ROWS = [
    ("2026-03-01", "2026-03-01 08:00:00", "c1", "2026-03-01 08:05:00"),
    ("2026-03-01", "2026-03-01 21:00:00", None, "2026-03-01 21:10:00"),
    ("2026-03-02", "2026-03-02 10:00:00", "c2", "2026-03-02 10:01:00"),
    # Loaded two days late.
    ("2026-03-01", "2026-03-01 23:00:00", "c3", "2026-03-04 09:00:00"),
]


class StatsTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE orders (order_date TEXT, created_ts TEXT,"
                          " customer_id TEXT, ingested_at TEXT)")
        self.conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", ROWS)

    def tearDown(self):
        self.conn.close()

    def test_counts_only_rows_ingested_before_as_of(self):
        early = stats.read_partition_stats(self.conn, TABLE, date(2026, 3, 1), date(2026, 3, 2),
                                           datetime(2026, 3, 3, 6, 0))
        self.assertEqual(early[date(2026, 3, 1)].row_count, 2)
        self.assertEqual(early[date(2026, 3, 1)].null_counts, {"customer_id": 1})
        self.assertEqual(early[date(2026, 3, 1)].latest_event, datetime(2026, 3, 1, 21, 0))

        later = stats.read_partition_stats(self.conn, TABLE, date(2026, 3, 1), date(2026, 3, 2),
                                           datetime(2026, 3, 5, 6, 0))
        self.assertEqual(later[date(2026, 3, 1)].row_count, 3)
        self.assertEqual(later[date(2026, 3, 2)].row_count, 1)

    def test_empty_partitions_are_absent(self):
        result = stats.read_partition_stats(self.conn, TABLE, date(2026, 3, 3), date(2026, 3, 9),
                                            datetime(2026, 3, 10))
        self.assertEqual(result, {})

    def test_other_paramstyle(self):
        sql = stats.partition_stats_sql(TABLE, stats.placeholder("format"))
        self.assertEqual(sql.count("%s"), 3)
        with self.assertRaises(ValueError):
            stats.placeholder("named")

    def test_rejects_unsafe_identifiers(self):
        with self.assertRaises(ValueError):
            TableConfig("orders; DROP TABLE x", "d", "e", "i")

    def test_state_keeps_latest_count(self):
        state.ensure_table(self.conn)
        when = datetime(2026, 3, 2, 6, 0)
        state.save_counts(self.conn, "orders", {date(2026, 3, 1): 2}, when)
        state.save_counts(self.conn, "orders", {date(2026, 3, 1): 3}, when)
        counts = state.load_counts(self.conn, "orders", date(2026, 3, 1), date(2026, 3, 1))
        self.assertEqual(counts, {date(2026, 3, 1): 3})


if __name__ == "__main__":
    unittest.main()
