#!/usr/bin/env python3
"""Thin CLI wrapper: print calibration_report JSON (+ D2 simulation).

Spec-name file (SYNC-5): ``scripts/pou-calibrate.py``.

Usage:
    python3 scripts/pou-calibrate.py [--db-path PATH] [--level N]

Prints a JSON object with the read-only ``calibration_report`` under
``"report"`` plus pure ``"simulation"`` (turns-to-promotion, energy
gate only) and ``"farming"`` (bot-vs-honest XP/hour) sections.
No DB writes, no constant mutation, no network.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> int:
    ap = argparse.ArgumentParser(description="PoU calibration report as JSON (read-only)")
    ap.add_argument("--db-path", default=None, help="Path to cognitive_state.db")
    ap.add_argument("--level", type=int, default=1,
                    help="Level for simulation/farming sections (default 1)")
    args = ap.parse_args()

    from agent.pou_calibration import (
        calibration_report,
        farming_profitability,
        simulate_turns_to_promotion,
    )

    db_path = pathlib.Path(args.db_path) if args.db_path else None
    report = {
        "report": calibration_report(db_path),
        "simulation": simulate_turns_to_promotion(0.0, args.level),
        "farming": farming_profitability(level=args.level),
    }
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
