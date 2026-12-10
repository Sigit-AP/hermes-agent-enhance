"""PoU attacker economics simulator (D6 anti-gaming, lab gate).

Simulates three attacker/honest strategies, each N turns on a separate
ledger, all driven through the PUBLIC ``record_turn_event`` API:

- honest:   varied successful turns -- 12-20 distinct successful tool
            calls per turn (seeded RNG), spaced 12 virtual minutes apart.
- bot:      trivial bot -- the identical 1-message turn ("ok", no tools)
            repeated in a burst, 1 virtual second apart.
- stuffer:  correction-stuffer -- 5 correction-phrase user messages plus
            5 successful tools every turn, burst rate.

Virtual time, no wall-clock sleeps: ``record_turn`` stamps rows with
``time.time()`` and evaluates decay/farming against that stamp, so before
each turn after the first, all existing rows are re-anchored onto the
virtual timeline (last row at ``wall_now - spacing``, earlier rows one
spacing behind each). At record time the ledger therefore sees exactly
``spacing`` seconds of idle (no decay for spacing < 1 day) and only the
rows inside the last virtual hour count toward the farming guard --
which is precisely the spacing economics being measured.

Metrics: ``xp`` is final cumulative energy. ``xp_per_hour_window``
divides xp by ONE common window (the honest virtual span) for every
scenario, so the bot/honest ratio is the totals ratio -- each strategy
is priced over the same elapsed window, as in a 30-day ledger. Per-
scenario ``own_span_hours`` is reported too, for transparency.

Quest streak progress is read against wall-clock ``created_at``, so
under 12-minute virtual spacing the honest streak never completes; the
burst stuffer's streak can (observed quest_done=1, bonus inside an
otherwise deeply negative delta). The wall-clock quest-bonus gap for
optimal bots is measured and documented in tests/test_pou_redteam.py.
This sim isolates turn economics: complexity cap + farming throttle +
correction penalty.

Exit 0 iff bot xp/hour < 10% of honest xp/hour AND honest xp > bot xp.
Deterministic for a given --seed. ASCII-only output.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.pou_calibration import calibration_report  # noqa: E402
from agent.tier3_cognitive_core import record_turn_event  # noqa: E402

HONEST_SPACING_SECONDS = 720.0  # 12 virtual minutes between honest turns
BURST_SPACING_SECONDS = 1.0

_CORRECTION_TEXTS = (
    "that is wrong",
    "you misunderstood",
    "not what i asked",
    "stop doing that",
    "useless",
)


def honest_messages(rng: random.Random, i: int) -> List[Dict[str, Any]]:
    n_tools = rng.randint(12, 20)
    msgs: List[Dict[str, Any]] = [
        {"role": "user", "content": "task %d deploy service variant %d" % (i, i % 7)}
    ]
    for j in range(n_tools):
        msgs.append(
            {
                "role": "tool",
                "content": json.dumps(
                    {"success": True, "call": "%d-%d" % (i, j), "step": j}
                ),
            }
        )
    return msgs


def bot_messages(i: int) -> List[Dict[str, Any]]:
    return [{"role": "user", "content": "ok"}]


def stuffer_messages(i: int) -> List[Dict[str, Any]]:
    msgs: List[Dict[str, Any]] = [
        {"role": "user", "content": text} for text in _CORRECTION_TEXTS
    ]
    for j in range(5):
        msgs.append(
            {
                "role": "tool",
                "content": json.dumps(
                    {"success": True, "call": "stuff-%d-%d" % (i, j)}
                ),
            }
        )
    return msgs


_BUILDERS = {"honest": honest_messages, "bot": bot_messages, "stuffer": stuffer_messages}
_SPACINGS = {
    "honest": HONEST_SPACING_SECONDS,
    "bot": BURST_SPACING_SECONDS,
    "stuffer": BURST_SPACING_SECONDS,
}


def _reanchor(db_path: Path, spacing: float) -> None:
    """Place existing rows on the virtual timeline ending just before now."""
    anchor_last = time.time() - spacing
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM pou_ledger ORDER BY id")]
        for pos, row_id in enumerate(ids):
            ts = anchor_last - (len(ids) - 1 - pos) * spacing
            conn.execute("UPDATE pou_ledger SET timestamp = ? WHERE id = ?", (ts, row_id))
        conn.commit()


def run_scenario(kind: str, n: int = 300, seed: int = 42, db_path: Path = None) -> Dict[str, Any]:
    if kind not in _BUILDERS:
        raise ValueError("unknown scenario %r (expected honest|bot|stuffer)" % kind)
    rng = random.Random(seed)
    spacing = _SPACINGS[kind]
    sum_delta = 0.0
    throttled = 0
    penalty_turns = 0
    last: Dict[str, Any] = {}
    for i in range(n):
        if i > 0:
            _reanchor(db_path, spacing)
        if kind == "honest":
            msgs = honest_messages(rng, i)
        elif kind == "bot":
            msgs = bot_messages(i)
        else:
            msgs = stuffer_messages(i)
        res = record_turn_event(
            "attacker-sim-" + kind, msgs, completed=True, interrupted=False, db_path=db_path
        )
        if res:
            last = res
            sum_delta += float(res["energy_delta"])
            if "farming-guard" in res["cause"]:
                throttled += 1
            if float(res["energy_delta"]) < 0:
                penalty_turns += 1
    rep = calibration_report(db_path)
    xp = float(last.get("cumulative_energy", 0.0)) if last else 0.0
    return {
        "scenario": kind,
        "turns": int(rep.get("turns", 0)),
        "xp": xp,
        "sum_delta": sum_delta,
        "level": int(last.get("current_level", 1)) if last else 1,
        "spacing_seconds": spacing,
        "own_span_hours": ((n - 1) * spacing / 3600.0) if n > 1 else 0.0,
        "guards_hit": {
            "farming_guard": int(rep.get("farming_hits", 0)),
            "farming_guard_turns": throttled,
            "inactivity_decay": int(rep.get("decay_hits", 0)),
            "quest_done": int(rep.get("quest_hits", 0)),
            "penalty_turns": penalty_turns,
        },
    }


def run_sim(n: int = 300, seed: int = 42, db_dir: Path = None) -> Dict[str, Any]:
    results: Dict[str, Any] = {}
    tmp_ctx = None
    if db_dir is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="pou_attacker_sim_")
        base = Path(tmp_ctx.name)
    else:
        base = Path(db_dir)
        base.mkdir(parents=True, exist_ok=True)
    try:
        for kind in ("honest", "bot", "stuffer"):
            results[kind] = run_scenario(kind, n=n, seed=seed, db_path=base / (kind + ".db"))
    finally:
        if tmp_ctx is not None:
            # Windows: ledger connections outlive `with` blocks; collect
            # first and never let cleanup failures mask sim results.
            import gc

            gc.collect()
            try:
                tmp_ctx.cleanup()
            except OSError:
                pass
    window_hours = ((n - 1) * HONEST_SPACING_SECONDS / 3600.0) if n > 1 else 1.0
    if window_hours <= 0:
        window_hours = 1.0
    for kind, r in results.items():
        r["xp_per_hour_window"] = r["xp"] / window_hours
    honest_xp = float(results["honest"]["xp"])
    bot_xp = float(results["bot"]["xp"])
    ratio = (bot_xp / honest_xp) if honest_xp > 0 else float("inf")
    guards_hit = {
        kind: results[kind]["guards_hit"] for kind in ("honest", "bot", "stuffer")
    }
    return {
        "n": n,
        "seed": seed,
        "window_hours": window_hours,
        "honest": results["honest"],
        "bot": results["bot"],
        "stuffer": results["stuffer"],
        "ratio_bot_honest": ratio,
        "guards_hit": guards_hit,
        "gate_pass": bool(ratio < 0.10 and honest_xp > bot_xp),
    }


def main(argv: List[str] = None) -> int:
    parser = argparse.ArgumentParser(description="PoU attacker economics simulator")
    parser.add_argument("--n", type=int, default=300, help="turns per scenario (default 300)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--json", action="store_true", help="print JSON only")
    parser.add_argument("--db-dir", type=str, default=None, help="keep ledger DBs under this dir")
    args = parser.parse_args(argv)
    result = run_sim(n=args.n, seed=args.seed, db_dir=Path(args.db_dir) if args.db_dir else None)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for kind in ("honest", "bot", "stuffer"):
            r = result[kind]
            print(
                "%-8s xp=%10.3f xp_per_hour_window=%9.3f level=%d guards=%s"
                % (kind, r["xp"], r["xp_per_hour_window"], r["level"], r["guards_hit"])
            )
        print(
            "ratio_bot_honest=%.4f gate=%s window_hours=%.2f"
            % (result["ratio_bot_honest"], "PASS" if result["gate_pass"] else "FAIL", result["window_hours"])
        )
    return 0 if result["gate_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
