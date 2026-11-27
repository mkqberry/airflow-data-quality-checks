"""Tables to check. One mapped Airflow task is created per entry.

Fields map to dq.config.TableConfig; anything left out uses its default.
"""

TABLES = [
    {
        "name": "trips",
        "partition_column": "trip_date",
        "event_time_column": "pickup_ts",
        "ingested_at_column": "ingested_at",
        "null_limits": {"driver_id": 0.01, "fare_amount": 0.02},
        "baseline_days": 14,
        "freshness_hours": 2,
    },
    {
        "name": "sensor_readings",
        "partition_column": "reading_date",
        "event_time_column": "reading_ts",
        "ingested_at_column": "ingested_at",
        "null_limits": {"device_id": 0.001, "temperature_c": 0.05, "humidity_pct": 0.05},
        "baseline_days": 14,
        "freshness_hours": 1,
    },
]
