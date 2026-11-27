"""Build a SQLite database with 60 days of synthetic data for two tables.

trips            ride-hailing trips, batch of rows per day
sensor_readings  20 IoT devices reporting every 15 minutes

Injected problems:
  trips            2026-03-12  partition missing (loader down that day)
  trips            2026-03-20  extra batch for that day loaded on 2026-03-23
  sensor_readings  2026-03-09  half the usual volume (10 devices silent)
  sensor_readings  2026-03-18  35% of temperature values are null

Usage: python demo/make_demo_db.py [--db demo/demo.db]
"""
from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

FIRST_DAY = date(2026, 1, 31)
DAYS = 60
SEED = 7
TS = "%Y-%m-%d %H:%M:%S"

MISSING_DAY = date(2026, 3, 12)
LATE_DAY = date(2026, 3, 20)
LATE_LOADED_AT = datetime(2026, 3, 23, 9, 0)
HALF_VOLUME_DAY = date(2026, 3, 9)
NULL_SPIKE_DAY = date(2026, 3, 18)

CITIES = ["north", "south", "east", "west", "center"]

SCHEMA = """
CREATE TABLE trips (
    trip_id INTEGER PRIMARY KEY,
    trip_date TEXT NOT NULL,
    pickup_ts TEXT NOT NULL,
    city TEXT,
    driver_id TEXT,
    fare_amount REAL,
    ingested_at TEXT NOT NULL
);
CREATE INDEX trips_date ON trips (trip_date);
CREATE TABLE sensor_readings (
    reading_id INTEGER PRIMARY KEY,
    reading_date TEXT NOT NULL,
    reading_ts TEXT NOT NULL,
    device_id TEXT,
    temperature_c REAL,
    humidity_pct REAL,
    ingested_at TEXT NOT NULL
);
CREATE INDEX sensor_readings_date ON sensor_readings (reading_date);
"""


def _maybe(rng: random.Random, value, null_rate: float):
    return None if rng.random() < null_rate else value


def trip_rows(rng: random.Random, day: date, count: int, loaded_at: datetime | None = None):
    start = datetime.combine(day, datetime.min.time())
    for _ in range(count):
        ts = start + timedelta(seconds=rng.randrange(86400))
        ingested = loaded_at or ts + timedelta(minutes=rng.uniform(3, 40))
        yield (day.isoformat(), ts.strftime(TS), rng.choice(CITIES),
               _maybe(rng, f"D{rng.randint(1, 400):04d}", 0.002),
               _maybe(rng, round(rng.uniform(4, 60), 2), 0.005),
               ingested.strftime(TS))


def sensor_rows(rng: random.Random, day: date, devices: int, temp_null_rate: float):
    start = datetime.combine(day, datetime.min.time())
    for device in range(1, devices + 1):
        for slot in range(96):
            if rng.random() < 0.02:  # dropped reading
                continue
            ts = start + timedelta(minutes=15 * slot, seconds=rng.randrange(60))
            ingested = ts + timedelta(minutes=rng.uniform(1, 20))
            yield (day.isoformat(), ts.strftime(TS), f"S{device:03d}",
                   _maybe(rng, round(rng.gauss(21, 3), 2), temp_null_rate),
                   _maybe(rng, round(rng.uniform(30, 70), 1), 0.01),
                   ingested.strftime(TS))


def build(conn: sqlite3.Connection, seed: int = SEED) -> None:
    rng = random.Random(seed)
    conn.executescript(SCHEMA)
    trip_sql = ("INSERT INTO trips (trip_date, pickup_ts, city, driver_id, fare_amount,"
                " ingested_at) VALUES (?, ?, ?, ?, ?, ?)")
    sensor_sql = ("INSERT INTO sensor_readings (reading_date, reading_ts, device_id,"
                  " temperature_c, humidity_pct, ingested_at) VALUES (?, ?, ?, ?, ?, ?)")
    for i in range(DAYS):
        day = FIRST_DAY + timedelta(days=i)
        trips = round(1200 * (1 + 0.0015 * i) * (1 + rng.gauss(0, 0.025)))
        if day != MISSING_DAY:
            conn.executemany(trip_sql, trip_rows(rng, day, trips))
        if day == LATE_DAY:
            conn.executemany(trip_sql, trip_rows(rng, day, round(trips * 0.18), LATE_LOADED_AT))
        devices = 10 if day == HALF_VOLUME_DAY else 20
        temp_nulls = 0.35 if day == NULL_SPIKE_DAY else 0.01
        conn.executemany(sensor_sql, sensor_rows(rng, day, devices, temp_nulls))
    conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).with_name("demo.db")))
    args = parser.parse_args()
    path = Path(args.db)
    path.unlink(missing_ok=True)
    with sqlite3.connect(path) as conn:
        build(conn)
        for table in ("trips", "sensor_readings"):
            (count,) = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            print(f"{table}: {count} rows")
    conn.close()
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
