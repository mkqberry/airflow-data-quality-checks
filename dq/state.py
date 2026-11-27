"""Remembers the row count each partition had when it was checked.

Needed for the late-arrival check. Lives in the same database as the data.
"""
from __future__ import annotations

from datetime import date, datetime

from dq.stats import TS_FORMAT, placeholder

STATE_TABLE = "dq_checked_partitions"


def ensure_table(conn) -> None:
    cursor = conn.cursor()
    cursor.execute(
        f"CREATE TABLE IF NOT EXISTS {STATE_TABLE} ("
        " table_name TEXT NOT NULL,"
        " partition_date TEXT NOT NULL,"
        " row_count INTEGER NOT NULL,"
        " checked_at TEXT NOT NULL,"
        " PRIMARY KEY (table_name, partition_date))"
    )
    cursor.close()
    conn.commit()


def load_counts(conn, table_name: str, first: date, last: date,
                paramstyle: str = "qmark") -> dict[date, int]:
    ph = placeholder(paramstyle)
    cursor = conn.cursor()
    cursor.execute(
        f"SELECT partition_date, row_count FROM {STATE_TABLE}"
        f" WHERE table_name = {ph} AND partition_date BETWEEN {ph} AND {ph}",
        (table_name, first.isoformat(), last.isoformat()),
    )
    rows = cursor.fetchall()
    cursor.close()
    return {date.fromisoformat(str(p)[:10]): int(n) for p, n in rows}


def save_counts(conn, table_name: str, counts: dict[date, int], checked_at: datetime,
                paramstyle: str = "qmark") -> None:
    ph = placeholder(paramstyle)
    sql = (
        f"INSERT INTO {STATE_TABLE} (table_name, partition_date, row_count, checked_at)"
        f" VALUES ({ph}, {ph}, {ph}, {ph})"
        " ON CONFLICT (table_name, partition_date)"
        " DO UPDATE SET row_count = excluded.row_count, checked_at = excluded.checked_at"
    )
    stamp = checked_at.strftime(TS_FORMAT)
    cursor = conn.cursor()
    for part, count in counts.items():
        cursor.execute(sql, (table_name, part.isoformat(), count, stamp))
    cursor.close()
    conn.commit()


def clear(conn) -> None:
    ensure_table(conn)
    cursor = conn.cursor()
    cursor.execute(f"DELETE FROM {STATE_TABLE}")
    cursor.close()
    conn.commit()
