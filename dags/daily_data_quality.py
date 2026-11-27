"""Daily data quality checks for partitioned tables.

One mapped task per table checks the partition of the run's logical date.
catchup=True, so unpausing the DAG (or `airflow dags backfill`) checks every
day since start_date. The last task alerts only when a check returned FAIL.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone

import pendulum
from airflow.decorators import dag, task
from airflow.operators.python import get_current_context

from config.tables import TABLES
from dq import alert, report
from dq.checks import CheckResult
from dq.config import load_tables
from dq.runner import run_table_checks

log = logging.getLogger(__name__)
TABLE_CONFIGS = {t.name: t for t in load_tables(TABLES)}


def _connect():
    # Demo uses a SQLite file. For a warehouse, return a DB-API connection from
    # a hook instead (for example PostgresHook(...).get_conn()) and pass
    # paramstyle="format" to run_table_checks.
    path = os.environ.get("DQ_SQLITE_PATH", "/opt/airflow/repo/demo/demo.db")
    return sqlite3.connect(path, timeout=30)


def _utc_naive(value: datetime) -> datetime:
    return datetime.fromtimestamp(value.timestamp(), tz=timezone.utc).replace(tzinfo=None)


def _end_date():
    # Lets the demo stop at the last day of synthetic data.
    value = os.environ.get("DQ_END_DATE")
    return pendulum.parse(value, tz="UTC").end_of("day") if value else None


@dag(
    dag_id="daily_data_quality",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 3, 1, tz="UTC"),
    end_date=_end_date(),
    catchup=True,
    # Runs go in date order so the late-arrival check compares against the
    # counts seen by earlier runs.
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=2),
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=30),
    },
    tags=["data-quality"],
    doc_md=__doc__,
)
def daily_data_quality():
    @task(map_index_template="{{ table_name }}")
    def check_table(table_name: str, logical_date=None, data_interval_end=None) -> list[dict]:
        get_current_context()["table_name"] = table_name
        partition = _utc_naive(logical_date).date()
        as_of = _utc_naive(data_interval_end)
        conn = _connect()
        try:
            results = run_table_checks(conn, TABLE_CONFIGS[table_name], partition, as_of)
        finally:
            conn.close()
        log.info(report.build_text(results))
        return [r.to_dict() for r in results]

    @task
    def alert_on_failures(per_table: list[list[dict]]) -> dict:
        results = [CheckResult.from_dict(d) for chunk in per_table for d in chunk]
        log.info(report.build_text(results))
        alert.notify(results)
        return report.summarize(results)

    alert_on_failures(check_table.expand(table_name=list(TABLE_CONFIGS)))


daily_data_quality()
