"""Run all checks for one table and one daily partition."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta

from dq import checks, state, stats
from dq.checks import CheckResult
from dq.config import TableConfig

# The DAG runs at 06:00 UTC for the previous day, so a check for day D sees
# everything ingested before D+1 06:00.
DEFAULT_AS_OF_OFFSET = timedelta(days=1, hours=6)


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def run_table_checks(conn, table: TableConfig, partition: date, as_of: datetime,
                     paramstyle: str = "qmark") -> list[CheckResult]:
    history_start = partition - timedelta(days=max(table.baseline_days, table.lookback_days))
    part_stats = stats.read_partition_stats(conn, table, history_start, partition, as_of,
                                            paramstyle)
    current = part_stats.get(partition)
    row_count = current.row_count if current else 0

    results = [checks.check_missing_partition(table.name, partition, row_count)]
    if current:
        baseline_days = _days(partition - timedelta(days=table.baseline_days),
                              partition - timedelta(days=1))
        baseline = [part_stats[d].row_count for d in baseline_days if d in part_stats]
        results.append(checks.check_row_count(
            table.name, partition, row_count, baseline, warn_z=table.warn_z,
            fail_z=table.fail_z, min_points=table.min_baseline_days))
        results.append(checks.check_freshness(table.name, partition, current.latest_event,
                                              as_of, table.freshness_hours))
        for column, limit in table.null_limits.items():
            results.append(checks.check_null_ratio(
                table.name, partition, column, current.null_counts[column], row_count, limit))

    # Re-count the last few partitions that were already checked.
    state.ensure_table(conn)
    lookback_first = partition - timedelta(days=table.lookback_days)
    checked = state.load_counts(conn, table.name, lookback_first, partition, paramstyle)
    updates = {partition: max(row_count, checked.get(partition, 0))}
    for day in _days(lookback_first, partition - timedelta(days=1)):
        if day not in checked:
            continue
        now = part_stats[day].row_count if day in part_stats else 0
        results.append(checks.check_late_arrival(table.name, day, checked[day], now,
                                                 table.late_growth_ratio))
        updates[day] = max(now, checked[day])
    state.save_counts(conn, table.name, updates, as_of, paramstyle)
    return results


def backfill(conn, tables: list[TableConfig], first: date, last: date,
             as_of_offset: timedelta = DEFAULT_AS_OF_OFFSET,
             paramstyle: str = "qmark") -> Iterator[tuple[date, list[CheckResult]]]:
    """Check each day in order, the same way catchup runs of the DAG would."""
    for day in _days(first, last):
        as_of = datetime.combine(day, datetime.min.time()) + as_of_offset
        results = []
        for table in tables:
            results.extend(run_table_checks(conn, table, day, as_of, paramstyle))
        yield day, results
