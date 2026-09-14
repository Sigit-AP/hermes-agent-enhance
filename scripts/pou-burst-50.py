#!/usr/bin/env python3
"""D1 burst harness: 50-thread concurrent record_turn on a scratch DB (lab only).

Measures lost writes + DB-locked errors under concurrency. Does NOT touch
production. Prints JSON [lab].

Usage:
    python scripts/pou-burst-50.py --db /tmp/pou-burst.db [--json]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import pathlib
import sqlite3
import sys
import time
import traceback

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

THREADS = 50


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    from agent.tier3_cognitive_core import (
        CognitivePoULedger, PoUInteractionMetrics, _ensure_schema,
    )

    db = pathlib.Path(args.db)
    if db.exists():
        db.unlink()
    _ensure_schema(db)
    ledger = CognitivePoULedger(db)

    def one(i: int) -> str:
        try:
            m = PoUInteractionMetrics(task_complexity=0.8,
                                      master_comprehension=0.8,
                                      soul_assimilation=0.8,
                                      execution_precision=0.8,
                                      master_satisfaction=0.8)
            ledger.record_turn(f"burst-{i}", m, cause="d1-burst [lab]")
            return "ok"
        except Exception as e:  # noqa: BLE001 - harness must record, not raise
            return f"{type(e).__name__}: {e}"

    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=THREADS) as ex:
        results = list(ex.map(one, range(THREADS)))
    dt = time.perf_counter() - t0
    ok = sum(1 for r in results if r == "ok")
    conn = sqlite3.connect(str(db), timeout=30.0)
    try:
        rows = conn.execute("SELECT COUNT(*) FROM pou_ledger").fetchone()[0]
        dblocked = conn.execute(
            "SELECT COUNT(*) FROM pou_ledger WHERE cause LIKE '%burst%'").fetchone()[0]
    finally:
        conn.close()
    locked = sum(1 for r in results if "locked" in r.lower())
    print(json.dumps({"threads": THREADS, "ok": ok, "rows": rows,
                       "burst_rows": dblocked, "db_locked_errors": locked,
                       "t_s": round(dt, 3),
                       "errors": sorted(set(r for r in results if r != "ok"))[:5],
                       "label": "[lab]"}))
    return 0 if (ok == THREADS and rows == THREADS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
