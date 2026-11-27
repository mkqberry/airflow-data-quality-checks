"""Check functions. Each one takes plain numbers and returns a CheckResult."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from statistics import median

# Scales the median absolute deviation so it matches the standard deviation
# for normally distributed data.
MAD_SCALE = 1.4826


class Status(StrEnum):
    OK = "OK"
    WARN = "WARN"
    FAIL = "FAIL"


SEVERITY = {Status.OK: 0, Status.WARN: 1, Status.FAIL: 2}


@dataclass(frozen=True)
class CheckResult:
    table: str
    name: str
    partition: date
    status: Status
    value: float | None
    expected_min: float | None
    expected_max: float | None
    message: str

    def to_dict(self) -> dict:
        data = asdict(self)
        data["partition"] = self.partition.isoformat()
        data["status"] = str(self.status)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> CheckResult:
        return cls(**{**data, "partition": date.fromisoformat(data["partition"]),
                      "status": Status(data["status"])})


def median_baseline(values: list[float]) -> tuple[float, float]:
    """Median and scaled MAD. One extreme day moves neither of them much."""
    center = median(values)
    mad = median(abs(v - center) for v in values)
    return center, MAD_SCALE * mad


def check_row_count(table: str, partition: date, row_count: int, baseline: list[int], *,
                    warn_z: float = 3.0, fail_z: float = 5.0, min_points: int = 7,
                    min_spread_ratio: float = 0.02) -> CheckResult:
    """Compare a day's row count with the median of the previous days."""
    points = [v for v in baseline if v > 0]
    if len(points) < min_points:
        return CheckResult(table, "row_count", partition, Status.OK, row_count, None, None,
                           f"skipped, only {len(points)} days of history")
    center, spread = median_baseline(points)
    # Very stable tables have a MAD near zero; keep a small floor so normal
    # jitter does not look like an outlier.
    spread = max(spread, min_spread_ratio * center, 1.0)
    z = (row_count - center) / spread
    if abs(z) >= fail_z:
        status = Status.FAIL
    elif abs(z) >= warn_z:
        status = Status.WARN
    else:
        status = Status.OK
    low = max(0.0, center - warn_z * spread)
    high = center + warn_z * spread
    message = (f"{row_count} rows, median of last {len(points)} days is {center:.0f}, "
               f"deviation {z:+.1f}")
    return CheckResult(table, "row_count", partition, status, row_count,
                       round(low, 1), round(high, 1), message)


def check_missing_partition(table: str, partition: date, row_count: int | None) -> CheckResult:
    if not row_count:
        return CheckResult(table, "missing_partition", partition, Status.FAIL, 0, 1, None,
                           f"no rows for partition {partition.isoformat()}")
    return CheckResult(table, "missing_partition", partition, Status.OK, row_count, 1, None,
                       "partition present")


def check_freshness(table: str, partition: date, latest_event: datetime | None,
                    as_of: datetime, max_lag_hours: float) -> CheckResult:
    """FAIL when the partition's newest event is too far behind.

    The reference is the end of the partition's day, or `as_of` if the day is
    not over yet. A loader that stopped at 14:00 leaves a 10 hour gap.
    """
    day_end = datetime.combine(partition + timedelta(days=1), datetime.min.time())
    reference = min(as_of, day_end)
    if latest_event is None:
        return CheckResult(table, "freshness", partition, Status.FAIL, None, 0, max_lag_hours,
                           "no events in partition")
    lag = max(0.0, (reference - latest_event).total_seconds() / 3600)
    status = Status.FAIL if lag > max_lag_hours else Status.OK
    return CheckResult(table, "freshness", partition, status, round(lag, 2), 0, max_lag_hours,
                       f"newest event is {lag:.1f}h behind {reference:%Y-%m-%d %H:%M}, "
                       f"limit {max_lag_hours:g}h")


def check_null_ratio(table: str, partition: date, column: str, null_count: int,
                     row_count: int, max_ratio: float) -> CheckResult:
    ratio = null_count / row_count if row_count else 0.0
    status = Status.FAIL if ratio > max_ratio else Status.OK
    return CheckResult(table, f"null_ratio.{column}", partition, status, round(ratio, 4),
                       0, max_ratio,
                       f"{null_count} of {row_count} rows have no {column} ({ratio:.1%})")


def check_late_arrival(table: str, partition: date, checked_count: int, current_count: int,
                       max_growth_ratio: float = 0.01) -> CheckResult:
    """WARN when a partition that was already checked got more rows later.

    Anything built from that partition in the meantime is now incomplete.
    """
    growth = current_count - checked_count
    limit = checked_count * max_growth_ratio
    if growth > limit:
        status = Status.WARN
        message = (f"partition grew from {checked_count} to {current_count} rows "
                   f"after it was checked")
    else:
        status = Status.OK
        message = "no rows added after the check"
    return CheckResult(table, "late_arrival", partition, status, current_count,
                       checked_count, round(checked_count + limit, 1), message)


def worst(results: list[CheckResult]) -> Status:
    return max((r.status for r in results), key=SEVERITY.__getitem__, default=Status.OK)
