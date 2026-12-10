#!/usr/bin/env python3
"""D1 soak: N-turn record_turn loop with zero-error gate (lab only).

Fresh scratch DB via _ensure_schema, then N record_turn calls back to
back. Verifies row count == attempts (and == N) with zero errors, and
reports timing + errors [lab].

An existing --db is never unlinked unless --force-overwrite is given.

Usage:
    python scripts/pou-soak-100k.py --db PATH [--n 100000] [--json]
                                    [--force-overwrite]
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
    ap.add_argument("--db", required=True)
    ap.add_argument("--n", type=int, default=N,
                    help="number of record_turn calls (default: 100000)")
    ap.add_argument("--json", action="store_true",
                    help="structured JSON output (default: human summary)")
    ap.add_argument("--force-overwrite", action="store_true",
                    help="allow unlinking an existing --db file")
    args = ap.parse_args()
    if args.n <= 0:
        ap.error("--n must be > 0")

    db = pathlib.Path(args.db)
    if db.exists() and not args.force_overwrite:
        msg = (f"refusing to unlink existing db: {db} "
               "(pass --force-overwrite to replace it)")
        if args.json:
            print(json.dumps({"attempts": 0, "rows": 0, "errors": [msg],
                              "t_s": 0.0, "turns_per_s": 0.0,
                              "pass": False, "label": "[lab]"}))
        print(msg, file=sys.stderr)
        return 2

    db.parent.mkdir(parents=True, exist_ok=True)
    if db.exists():
        db.unlink()

    from agent.tier3_cognitive_core import (
        CognitivePoULedger, PoUInteractionMetrics, _ensure_schema,
    )
    _ensure_schema(db)
    ledger = CognitivePoULedger(db)
    m = PoUInteractionMetrics(0.8, 0.8, 0.8, 0.8, 0.8)
    errs: list[str] = []
    attempts = 0
    t0 = time.perf_counter()
    for i in range(args.n):
        attempts += 1
        try:
            ledger.record_turn(f"soak-{i % 20}", m, cause="d1-soak [lab]")
        except Exception as e:  # noqa: BLE001 - soak must count, not raise
            errs.append(f"{type(e).__name__}: {e}")
            if len(errs) > 5:
                break
    dt = time.perf_counter() - t0
    conn = sqlite3.connect(str(db), timeout=30.0)
    try:
        rows = conn.execute("SELECT COUNT(*) FROM pou_ledger").fetchone()[0]
    finally:
        conn.close()
    ok = (rows == args.n and attempts == args.n and not errs)
    turns_per_s = round(attempts / max(dt, 1e-9), 1)
    if args.json:
        print(json.dumps({"attempts": attempts, "rows": rows, "errors": errs[:5],
                           "t_s": round(dt, 1), "turns_per_s": turns_per_s,
                           "pass": ok, "label": "[lab]"}))
    else:
        print(f"soak [lab]: n={args.n} attempts={attempts} rows={rows} "
              f"errors={len(errs)} t_s={round(dt, 1)} "
              f"turns_per_s={turns_per_s}")
        for err in errs[:5]:
            print(f"  error: {err}")
        print(f"soak [lab]: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
