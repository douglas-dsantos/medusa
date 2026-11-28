#!/usr/bin/env python3
"""Run a reproducible, isolated synthetic SQLite capacity microbenchmark.

This script creates a temporary database, does not connect to DATABASE_URL,
creates no biological/clinical data, and removes its temporary files on exit.
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, max(0, int((len(ordered) * q + 0.999999)) - 1))], 6)


def run(rows: int) -> dict:
    rng = random.Random(480)
    with tempfile.TemporaryDirectory(prefix="medusa-capacity-v480-") as temp:
        db_path = Path(temp) / "synthetic_capacity.sqlite"
        connection = sqlite3.connect(db_path)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE synthetic_events (event_id INTEGER PRIMARY KEY, category TEXT NOT NULL, bucket INTEGER NOT NULL, payload TEXT NOT NULL)")
        connection.execute("CREATE INDEX idx_synthetic_events_category_bucket ON synthetic_events(category, bucket)")
        started = time.perf_counter()
        batch = []
        for i in range(rows):
            batch.append((i + 1, f"category-{i % 20:02d}", i % 1000, f"synthetic-payload-{rng.randrange(1000000):06d}"))
            if len(batch) >= 5000:
                connection.executemany("INSERT INTO synthetic_events VALUES (?, ?, ?, ?)", batch)
                batch.clear()
        if batch:
            connection.executemany("INSERT INTO synthetic_events VALUES (?, ?, ?, ?)", batch)
        connection.commit()
        insert_seconds = time.perf_counter() - started
        queries = {
            "indexed_category_bucket": ("SELECT count(*) FROM synthetic_events WHERE category=? AND bucket BETWEEN ? AND ?", ("category-07", 100, 300)),
            "category_aggregate": ("SELECT category, count(*) FROM synthetic_events GROUP BY category ORDER BY category", ()),
            "bucket_lookup": ("SELECT count(*) FROM synthetic_events WHERE bucket BETWEEN ? AND ?", (400, 450)),
        }
        timings = {}
        for name, (sql, params) in queries.items():
            samples = []
            for _ in range(60):
                t0 = time.perf_counter()
                connection.execute(sql, params).fetchall()
                samples.append(time.perf_counter() - t0)
            timings[name] = {"samples": len(samples), "p50_seconds": percentile(samples, 0.50),
                             "p95_seconds": percentile(samples, 0.95), "mean_seconds": round(statistics.mean(samples), 6)}
        page_count = connection.execute("PRAGMA page_count").fetchone()[0]
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.close()
        db_bytes = db_path.stat().st_size if db_path.exists() else 0
        return {"benchmark": "isolated_synthetic_sqlite_microbenchmark", "generated_at": datetime.now(timezone.utc).isoformat(),
                "rows_inserted": rows, "insert_seconds": round(insert_seconds, 6), "database_file_bytes": db_bytes,
                "sqlite_page_count": page_count, "sqlite_page_size_bytes": page_size, "query_timings": timings,
                "data_classification": "synthetic_non_biological", "database_url_used": False,
                "interpretation": "Reproducible local microbenchmark only. Not a production capacity forecast, PostgreSQL benchmark, or biological validation."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=50000, help="Synthetic rows (100..2,000,000; default 50,000)")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    if not 100 <= args.rows <= 2_000_000:
        parser.error("--rows must be between 100 and 2,000,000")
    report = run(args.rows)
    encoded = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
