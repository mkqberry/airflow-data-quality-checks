"""Run the checks day by day without Airflow, like a backfill, and print the report.

Usage: python demo/run_checks.py --from 2026-03-01 --to 2026-03-31 [--db demo/demo.db]
"""
from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.tables import TABLES  # noqa: E402
from dq import alert, report, state  # noqa: E402
from dq.checks import worst  # noqa: E402
from dq.config import load_tables  # noqa: E402
from dq.runner import backfill  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill data quality checks.")
    parser.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    parser.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    parser.add_argument("--db", default=str(Path(__file__).with_name("demo.db")))
    parser.add_argument("--json", help="also write the JSON summary to this file")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if not Path(args.db).exists():
        sys.exit(f"{args.db} not found, run demo/make_demo_db.py first")
    tables = load_tables(TABLES)
    conn = sqlite3.connect(args.db)
    state.clear(conn)  # start the backfill with no memory of earlier runs

    all_results = []
    for day, results in backfill(conn, tables, args.first, args.last):
        per_table = "  ".join(
            f"{t.name} {worst([r for r in results if r.table == t.name])}" for t in tables)
        print(f"{day.isoformat()}  {per_table}")
        all_results.extend(results)
    conn.close()

    print()
    print(report.build_text(all_results))
    print()
    if args.json:
        Path(args.json).write_text(report.to_json(all_results) + "\n", encoding="utf-8")
        print(f"JSON summary written to {args.json}")
    alert.notify(all_results)


if __name__ == "__main__":
    main()
