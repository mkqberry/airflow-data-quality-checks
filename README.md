# airflow-data-quality-checks

One Airflow DAG that checks the daily partitions of large tables, can backfill
any date range, and alerts only when something is actually broken. The check
logic is a small pure-Python package (`dq/`) that runs and is tested without
Airflow. All data here is synthetic (ride-hailing trips and IoT sensor readings).

## Why

Data checks often grow as a pile of cron jobs, one per table, each with its own
thresholds and its own noisy email. A fixed threshold either alerts every
weekend or misses a half-empty day, and there is no easy way to re-check last
month after fixing a bug. This repo replaces that with one daily DAG, one config
and thresholds learned from recent history.

A lesson from running this for real: a DAG overview filtered to "last 24 hours"
can hide a run that has been stuck for days. So the checks look at the data
itself (is the partition there, does it cover the whole day) instead of trusting
that the loading job finished.

## How it works

```
config/tables.py                       Airflow, daily at 06:00 UTC, catchup=True
  trips                                  check_table[trips]            --+
  sensor_readings   ---- expand --->     check_table[sensor_readings]  --+--> alert_on_failures
                                              |                              (only if any FAIL)
                                              v
                                 dq.runner.run_table_checks(partition = logical date)
                                   stats.py   one GROUP BY query per table (DB-API)
                                   checks.py  pure functions -> CheckResult
                                   state.py   row counts seen by earlier runs
                                   report.py / alert.py
```

Checks per table and partition, each returning OK, WARN or FAIL:

- **row_count**: compares the day's rows with the median of the previous 14
  days. The allowed band is based on the median absolute deviation (MAD), so
  one broken day in the history does not widen the band or shift the center.
  WARN beyond 3 deviations, FAIL beyond 5.
- **missing_partition**: no rows at all for the day.
- **freshness**: the newest event in the partition is more than N hours before
  the end of the day (or before now, for a day still in progress). Catches a
  loader that stopped in the middle of the day.
- **null_ratio.<column>**: share of nulls in a column above its limit.
- **late_arrival**: a partition checked on an earlier run has since grown.
  Anything built from it is now incomplete. This is a WARN: it is listed in the
  report but does not trigger an alert on its own.

**Backfill.** Every stats query only counts rows ingested before the run's
`as_of` time (end of the data interval). A run for 2026-03-12 executed today
sees the table as it looked on 2026-03-13 06:00, so backfilling a month gives
the same answers the daily runs would have given. With `catchup=True` and
`max_active_runs=1`, Airflow runs these days in order. The demo uses `sqlite3`;
`stats.py` takes the driver's `paramstyle`, so another engine only needs a
DB-API connection (for example from an Airflow hook).

## How to run

Python 3.11, standard library only.

```
python demo/make_demo_db.py
python demo/run_checks.py --from 2026-03-01 --to 2026-03-31
```

The demo database has 60 days with four injected problems. Output, shortened:

```
2026-03-09  trips OK  sensor_readings FAIL
2026-03-12  trips FAIL  sensor_readings OK
2026-03-23  trips WARN  sensor_readings OK

Data quality 2026-03-01 to 2026-03-31: 3 FAIL, 1 WARN, 711 OK
FAIL  2026-03-09  sensor_readings  row_count: 937 rows, median of last 14 days is 1880, deviation -25.1
FAIL  2026-03-12  trips  missing_partition: no rows for partition 2026-03-12
FAIL  2026-03-18  sensor_readings  null_ratio.temperature_c: 673 of 1878 rows have no temperature_c (35.8%)
WARN  2026-03-20  trips  late_arrival: partition grew from 1358 to 1602 rows after it was checked
```

The late batch for 2026-03-20 was loaded on 2026-03-23, so the run for that
day is the one that notices it. Set `DQ_ALERT_WEBHOOK_URL` to post the text to
a chat webhook as `{"text": ...}`; without it the alert is only logged.

To see the DAG in the Airflow UI, build the demo database, run `docker compose up`
(Airflow 2.10 standalone), open http://localhost:8080 as `admin` with the
password from the container log and unpause `daily_data_quality`. It catches up
from 2026-03-01 to 2026-03-31 (`DQ_END_DATE`), one mapped task per table per day.

## Tests

```
python -m unittest discover -s tests -v
```

Unit tests for every check (including the MAD baseline ignoring an outlier
day), the stats queries against in-memory SQLite, the report and alert (no
alert when everything is OK or only WARN), and an end-to-end backfill over the
demo data that must find exactly the four injected problems. The DAG file is
only parsed, since Airflow is not needed for the tests.

## Project layout

```
dags/daily_data_quality.py   TaskFlow DAG, mapped task per table, alert task
config/tables.py             tables, columns and thresholds
dq/config.py                 TableConfig
dq/stats.py                  per-partition stats query (row count, latest event, nulls)
dq/checks.py                 check functions and CheckResult
dq/state.py                  row counts seen by earlier runs (for late arrivals)
dq/runner.py                 runs all checks for one table and day, and backfill()
dq/report.py                 plain-text alert and JSON summary
dq/alert.py                  webhook post with urllib, or log only
demo/make_demo_db.py         synthetic SQLite database with injected problems
demo/run_checks.py           backfill a date range without Airflow
tests/                       unittest suite
docker-compose.yaml          Airflow 2.10 standalone for the UI
```
