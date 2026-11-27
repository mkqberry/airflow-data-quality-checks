"""Per-table settings for the checks."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class TableConfig:
    name: str
    partition_column: str
    event_time_column: str
    ingested_at_column: str
    null_limits: dict[str, float] = field(default_factory=dict)
    baseline_days: int = 14
    min_baseline_days: int = 7
    warn_z: float = 3.0
    fail_z: float = 5.0
    freshness_hours: float = 3.0
    lookback_days: int = 7
    late_growth_ratio: float = 0.01

    def __post_init__(self) -> None:
        # Names are put into SQL text, so only allow plain identifiers.
        names = [self.name, self.partition_column, self.event_time_column,
                 self.ingested_at_column, *self.null_limits]
        for name in names:
            if not _IDENTIFIER.match(name):
                raise ValueError(f"not a plain SQL identifier: {name!r}")


def load_tables(raw: list[dict]) -> list[TableConfig]:
    return [TableConfig(**item) for item in raw]
