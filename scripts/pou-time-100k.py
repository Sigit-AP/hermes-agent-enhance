#!/usr/bin/env python3
"""D1 item3: timings on seeded 100k DB (lab only). Single record_turn,
pou_status x21 (p50/p95), FTS match query. Prints JSON [lab]."""

from __future__ import annotations

import argparse
import json
import pathlib
import sqlite3
import statistics
import sys
import time

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    from agent.tier3_cognitive_core import (
        CognitivePoULedger, PoUInteractionMetrics, pou_status,
    )
    db = pathlib.Path(args.db)
    ledger = CognitivePoULedger(db)
    m = PoUInteractionMetrics(0.8, 0.8, 0.8, 0.8, 0.8)
    t0 = time.perf_counter()
    ledger.record_turn("timing-1", m, cause="d1-timing [lab]")
    t_single = time.perf_counter() - t0
    ts = []
    for _ in range(21):
        a = time.perf_counter()
        pou_status(db)
        ts.append(time.perf_counter() - a)
    ts.sort()
    p50, p95 = ts[10], ts[19]
    conn = sqlite3.connect(str(db), timeout=30.0)
    try:
        b = time.perf_counter()
        try:
            n = conn.execute(
                "SELECT COUNT(*) FROM cognitive_memory_fts"
                " WHERE cognitive_memory_fts MATCH 'seed'").fetchone()[0]
        except Exception:
            n = -1
        t_fts = time.perf_counter() - b
        rows = conn.execute("SELECT COUNT(*) FROM pou_ledger").fetchone()[0]
    finally:
        conn.close()
    print(json.dumps({"t_single_turn_s": round(t_single, 4),
                       "status_p50_s": round(p50, 4),
                       "status_p95_s": round(p95, 4),
                       "t_fts_match_s": round(t_fts, 4),
                       "fts_seed_hits": n, "rows": rows, "label": "[lab]"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
