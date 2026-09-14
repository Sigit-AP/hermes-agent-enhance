#!/usr/bin/env python3
"""Seed a 100k-row Tier-3 ledger copy for D1 scale measurement (lab only).

Creates <out> SQLite file via tier3 _ensure_schema, inserts 100k synthetic
pou_ledger rows (clearly labeled seed, NOT production). Idempotent: skips
if target already holds >=100k rows. Prints JSON with timings [lab].

Usage:
    python scripts/pou-seed-100k.py --out /tmp/pou100k.db [--json]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sqlite3
import sys
import time

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

N = 100_000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    from agent.tier3_cognitive_core import _ensure_schema

    out = pathlib.Path(args.out)
    t0 = time.perf_counter()
    _ensure_schema(out)
    t_schema = time.perf_counter() - t0

    conn = sqlite3.connect(str(out), timeout=30.0)
    try:
        n0 = conn.execute("SELECT COUNT(*) FROM pou_ledger").fetchone()[0]
    finally:
        conn.close()
    if n0 >= N:
        print(json.dumps({"out": str(out), "rows": n0, "seeded": False,
                           "t_schema_s": round(t_schema, 3), "label": "[lab]"}))
        return 0

    base_ts = 1_700_000_000.0
    rows = [
        (base_ts + i, f"seed-{i % 50}", 1.0 + (i % 5), 0.8, 0.8, 0.8, 0.8,
         1.0, float(i), 1, f"seed{i:06d}")
        for i in range(n0, N)
    ]
    t1 = time.perf_counter()
    conn = sqlite3.connect(str(out), timeout=30.0)
    try:
        conn.executemany(
            "INSERT INTO pou_ledger (timestamp, session_key, complexity,"
            " comprehension, soul_assimilation, precision, satisfaction,"
            " energy_delta, cumulative_energy, current_level, state_hash)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        conn.commit()
        n1 = conn.execute("SELECT COUNT(*) FROM pou_ledger").fetchone()[0]
    finally:
        conn.close()
    t_ins = time.perf_counter() - t1
    print(json.dumps({"out": str(out), "rows": n1, "seeded": True,
                       "t_schema_s": round(t_schema, 3),
                       "t_insert_s": round(t_ins, 3),
                       "rows_per_s": round((n1 - n0) / max(t_ins, 1e-9), 1),
                       "label": "[lab]"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
