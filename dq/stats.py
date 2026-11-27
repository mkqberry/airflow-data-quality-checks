"""Read per-partition stats through any DB-API 2.0 connection.

All queries only count rows ingested before `as_of`. That makes a run for an
old day see the table the way it looked back then, so a backfill gives the
same answer as the original daily run would have.

Dates and timestamps are passed as ISO strings, which works for SQLite text
columns and is cast implicitly by most other engines. Pass the driver's
`paramstyle` ("qmark" for sqlite3, "format" for psycopg2 and friends).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

PLACEHOLDERS = {"qmark": "?", "format": "%s", "pyformat": "%s"}
TS_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class PartitionStats:
    partition: date
    row_count: int
    latest_event: datetime | None
    null_counts: dict[str, int]


def placeholder(paramstyle: str) -> str:
    try:
        return PLACEHOLDERS[paramstyle]
    except KeyError:
        raise ValueError(f"unsupported paramstyle: {paramstyle}") from None


def to_datetime(value) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def to_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def partition_stats_sql(table, ph: str) -> str:
    null_sums = "".join(
        f",\n       SUM(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END)" for col in table.null_limits
    )
    return (
        f"SELECT {table.partition_column}, COUNT(*), MAX({table.event_time_column}){null_sums}\n"
        f"FROM {table.name}\n"
        f"WHERE {table.partition_column} BETWEEN {ph} AND {ph}\n"
        f"  AND {table.ingested_at_column} < {ph}\n"
        f"GROUP BY {table.partition_column}"
    )


def _fetchall(conn, sql: str, params: tuple) -> list[tuple]:
    cursor = conn.cursor()
    try:
        cursor.execute(sql, params)
        return cursor.fetchall()
    finally:
        cursor.close()


def read_partition_stats(conn, table, first: date, last: date, as_of: datetime,
                         paramstyle: str = "qmark") -> dict[date, PartitionStats]:
    """Stats for every non-empty partition in [first, last]."""
    sql = partition_stats_sql(table, placeholder(paramstyle))
    rows = _fetchall(conn, sql, (first.isoformat(), last.isoformat(), as_of.strftime(TS_FORMAT)))
    columns = list(table.null_limits)
    stats = {}
    for row in rows:
        part = to_date(row[0])
        nulls = {col: int(row[3 + i] or 0) for i, col in enumerate(columns)}
        stats[part] = PartitionStats(part, int(row[1]), to_datetime(row[2]), nulls)
    return stats

