"""Turn check results into a short text alert and a JSON summary."""
from __future__ import annotations

import json

from dq.checks import SEVERITY, CheckResult, Status, worst


def problems(results: list[CheckResult]) -> list[CheckResult]:
    bad = [r for r in results if r.status != Status.OK]
    return sorted(bad, key=lambda r: (-SEVERITY[r.status], r.partition, r.table, r.name))


def has_failures(results: list[CheckResult]) -> bool:
    return any(r.status == Status.FAIL for r in results)


def _counts(results: list[CheckResult]) -> dict[str, int]:
    return {str(s): sum(1 for r in results if r.status == s) for s in Status}


def _period(results: list[CheckResult]) -> str:
    days = sorted({r.partition for r in results})
    if not days:
        return "no partitions"
    if days[0] == days[-1]:
        return days[0].isoformat()
    return f"{days[0].isoformat()} to {days[-1].isoformat()}"


def summarize(results: list[CheckResult]) -> dict:
    return {
        "period": _period(results),
        "status": str(worst(results)),
        "checks": len(results),
        "counts": _counts(results),
        "problems": [r.to_dict() for r in problems(results)],
    }


def to_json(results: list[CheckResult]) -> str:
    return json.dumps(summarize(results), indent=2)


def build_text(results: list[CheckResult], max_lines: int = 20) -> str:
    counts = _counts(results)
    period = _period(results)
    bad = problems(results)
    if not bad:
        return f"Data quality {period}: all {len(results)} checks OK"
    lines = [f"Data quality {period}: {counts['FAIL']} FAIL, {counts['WARN']} WARN, "
             f"{counts['OK']} OK"]
    for r in bad[:max_lines]:
        lines.append(f"{r.status:<4}  {r.partition.isoformat()}  {r.table}  {r.name}: {r.message}")
    if len(bad) > max_lines:
        lines.append(f"and {len(bad) - max_lines} more")
    return "\n".join(lines)
