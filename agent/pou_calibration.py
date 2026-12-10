"""Read-only PoU ledger calibration reporter for Hermes Agent.

Pure reader over the ``pou_ledger`` table owned by
:mod:`agent.tier3_cognitive_core`. This module NEVER writes to the
database (opens SQLite in read-only URI mode + ``PRAGMA query_only``)
and NEVER mutates constants -- it only snapshots them into the
recommendations for human review.

All recommendation strings are ASCII-only (Windows cp1252 consoles).
"""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.tier3_cognitive_core import (
    AUTO_TURN_MAX_COMPLEXITY,
    ENERGY_SCALE,
    FARMING_GAIN_FACTOR,
    FARMING_TRIVIAL_COUNT,
    FARMING_WINDOW_SECONDS,
    INACTIVITY_HALVING_DAYS,
    MIN_TURNS_FOR_PROMOTION,
    POU_HISTORY_WINDOW,
)


def _constants_snapshot() -> str:
    """One-line ASCII snapshot of the live calibration constants."""
    return (
        "constants: ENERGY_SCALE=%.1f POU_HISTORY_WINDOW=%d "
        "MIN_TURNS_FOR_PROMOTION=%d FARMING_TRIVIAL_COUNT=%d "
        "FARMING_GAIN_FACTOR=%.2f FARMING_WINDOW_SECONDS=%.1f "
        "INACTIVITY_HALVING_DAYS=%.1f AUTO_TURN_MAX_COMPLEXITY=%.2f"
        % (
            float(ENERGY_SCALE),
            int(POU_HISTORY_WINDOW),
            int(MIN_TURNS_FOR_PROMOTION),
            int(FARMING_TRIVIAL_COUNT),
            float(FARMING_GAIN_FACTOR),
            float(FARMING_WINDOW_SECONDS),
            float(INACTIVITY_HALVING_DAYS),
            float(AUTO_TURN_MAX_COMPLEXITY),
        )
    )


def _constants_dict() -> Dict[str, float]:
    """Numeric snapshot of the live calibration constants (copies only)."""
    return {
        "ENERGY_SCALE": float(ENERGY_SCALE),
        "POU_HISTORY_WINDOW": int(POU_HISTORY_WINDOW),
        "MIN_TURNS_FOR_PROMOTION": int(MIN_TURNS_FOR_PROMOTION),
        "FARMING_TRIVIAL_COUNT": int(FARMING_TRIVIAL_COUNT),
        "FARMING_GAIN_FACTOR": float(FARMING_GAIN_FACTOR),
        "FARMING_WINDOW_SECONDS": float(FARMING_WINDOW_SECONDS),
        "INACTIVITY_HALVING_DAYS": float(INACTIVITY_HALVING_DAYS),
        "AUTO_TURN_MAX_COMPLEXITY": float(AUTO_TURN_MAX_COMPLEXITY),
    }


def calibration_report(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Build a read-only calibration report from the PoU ledger.

    Args:
        db_path: Path to ``cognitive_state.db``. ``None`` is treated as
            "no data" (never touches the default home DB).

    Returns:
        Dict with turns, level_histogram, mean/std of energy_delta,
        mean_hci, promotion/demotion counts, cause-marker hit counts,
        days_span, constants snapshot, and recommendations. When the
        table is missing/unreadable returns
        ``{"turns": 0, "recommendations": []}``.

    Read-only: opens SQLite via ``mode=ro`` URI plus ``PRAGMA
    query_only = ON``; issues SELECT statements only.
    """
    if db_path is None:
        return {"turns": 0, "recommendations": []}
    path = Path(db_path)
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=30.0)
    except Exception:
        return {"turns": 0, "recommendations": []}
    try:
        try:
            conn.execute("PRAGMA query_only = ON")
        except Exception:
            pass
        try:
            exists = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name = 'pou_ledger'"
            ).fetchone()
        except Exception:
            return {"turns": 0, "recommendations": []}
        if not exists:
            return {"turns": 0, "recommendations": []}
        rows = conn.execute(
            "SELECT energy_delta, current_level, hci, cause, timestamp "
            "FROM pou_ledger ORDER BY id"
        ).fetchall()
    except Exception:
        return {"turns": 0, "recommendations": []}
    finally:
        try:
            conn.close()
        except Exception:
            pass

    turns = len(rows)
    if turns == 0:
        return {"turns": 0, "recommendations": []}

    levels: List[int] = []
    deltas: List[float] = []
    hcis: List[float] = []
    causes: List[str] = []
    stamps: List[float] = []
    for energy_delta, level, hci, cause, timestamp in rows:
        try:
            deltas.append(float(energy_delta))
        except (TypeError, ValueError):
            deltas.append(0.0)
        try:
            levels.append(int(level))
        except (TypeError, ValueError):
            levels.append(1)
        if hci is not None:
            try:
                hcis.append(float(hci))
            except (TypeError, ValueError):
                pass
        causes.append(str(cause or ""))
        if timestamp is not None:
            try:
                stamps.append(float(timestamp))
            except (TypeError, ValueError):
                pass

    histogram: Dict[int, int] = {}
    for lvl in levels:
        histogram[lvl] = histogram.get(lvl, 0) + 1

    mean_delta = sum(deltas) / len(deltas)
    var = sum((d - mean_delta) ** 2 for d in deltas) / len(deltas)
    std_delta = math.sqrt(var) if var > 0 else 0.0
    mean_hci = (sum(hcis) / len(hcis)) if hcis else 0.0

    promotions = sum(1 for prev, cur in zip(levels, levels[1:]) if cur > prev)
    demotions = sum(1 for prev, cur in zip(levels, levels[1:]) if cur < prev)
    farming_hits = sum(1 for c in causes if "farming-guard" in c)
    decay_hits = sum(1 for c in causes if "inactivity decay" in c)
    quest_hits = sum(1 for c in causes if "quest done" in c)
    days_span = ((max(stamps) - min(stamps)) / 86400.0) if len(stamps) >= 2 else 0.0

    recommendations: List[str] = []
    if turns < 50:
        recommendations.append("collect more data: %d/50 turns" % turns)
    if turns >= 20 and mean_delta <= 0:
        recommendations.append(
            "energy mean non-positive: consider raising ENERGY_SCALE"
        )
    if turns >= 100 and promotions == 0:
        recommendations.append("no promotions in 100+ turns: review T0/curve")
    if turns >= 30 and demotions > promotions:
        recommendations.append("demotions exceed promotions: check penalty kappa")
    if farming_hits > 0:
        recommendations.append(
            "farming guard active (%d hits): healthy" % farming_hits
        )
    recommendations.append(_constants_snapshot())

    return {
        "turns": turns,
        "level_histogram": histogram,
        "mean_delta": mean_delta,
        "std_delta": std_delta,
        "mean_hci": mean_hci,
        "promotions": promotions,
        "demotions": demotions,
        "farming_hits": farming_hits,
        "decay_hits": decay_hits,
        "quest_hits": quest_hits,
        "days_span": days_span,
        "constants": _constants_dict(),
        "recommendations": recommendations,
    }


# --- D2 lab simulation helpers (pure; no DB, no constant mutation) ---
# Honest profile mirrors the strong-turn fixture used by the existing
# calibration tests. Bot profile mirrors record_turn_event's neutral
# auto-turn: complexity capped at AUTO_TURN_MAX_COMPLEXITY, neutral
# comprehension/satisfaction, precision 0.6 (its no-tools default).

HONEST_PROFILE: Dict[str, float] = {
    "task_complexity": 0.8,
    "master_comprehension": 0.95,
    "soul_assimilation": 0.9,
    "execution_precision": 1.0,
    "master_satisfaction": 0.8,
}
BOT_PROFILE: Dict[str, float] = {
    "task_complexity": float(AUTO_TURN_MAX_COMPLEXITY),
    "master_comprehension": 0.7,
    "soul_assimilation": 0.5,
    "execution_precision": 0.6,
    "master_satisfaction": 0.0,
}


def _sim_delta(profile: Dict[str, float], level: int) -> float:
    """Energy delta for one profile turn via the real tier3 formula."""
    from agent.tier3_cognitive_core import (
        CognitivePoULedger,
        PoUInteractionMetrics,
    )

    metrics = PoUInteractionMetrics(
        task_complexity=float(profile["task_complexity"]),
        master_comprehension=float(profile["master_comprehension"]),
        soul_assimilation=float(profile["soul_assimilation"]),
        execution_precision=float(profile["execution_precision"]),
        master_satisfaction=float(profile["master_satisfaction"]),
    )
    return float(CognitivePoULedger.calculate_energy_delta(metrics, int(level)))


def _sim_target(level: int) -> float:
    from agent.tier3_cognitive_core import CognitivePoULedger

    return float(CognitivePoULedger.difficulty_target(int(level) + 1))


def simulate_turns_to_promotion(
    current_energy: float = 0.0,
    current_level: int = 1,
    *,
    per_turn_delta: Optional[float] = None,
    profile: Optional[Dict[str, float]] = None,
    max_turns: int = 100000,
) -> Dict[str, Any]:
    """Estimate turns to the NEXT level's energy target (energy gate only).

    Pure helper from live constants/formula -- no DB access. The
    per-turn delta comes from
    ``CognitivePoULedger.calculate_energy_delta`` at the current level
    (``profile`` defaults to :data:`HONEST_PROFILE`) unless
    ``per_turn_delta`` is given explicitly.

    Honesty bound: promotion also requires HCI >= 0.98, no fatal
    dissonance, and ``turns_total >= MIN_TURNS_FOR_PROMOTION`` (see
    ``promotion_gates``). HCI depends on rolling history and is NOT
    simulated here, so the result is a lower bound on turns to
    promotion, labeled ``energy_gate_only``.
    """
    lvl = max(1, int(current_level))
    energy = float(current_energy)
    target = _sim_target(lvl)
    if per_turn_delta is None:
        prof = dict(HONEST_PROFILE)
        if profile:
            prof.update({k: float(v) for k, v in profile.items()})
        delta = _sim_delta(prof, lvl)
    else:
        prof = dict(profile) if profile else {}
        delta = float(per_turn_delta)
    cap = max(0, int(max_turns))
    remaining = max(0.0, target - energy)
    if delta <= 0:
        turns_energy: Optional[int] = None
        reachable = False
    else:
        turns_energy = int(math.ceil(remaining / delta)) if remaining > 0 else 0
        reachable = turns_energy <= cap
    min_history = int(MIN_TURNS_FOR_PROMOTION)
    return {
        "current_energy": energy,
        "current_level": lvl,
        "energy_target_next_level": target,
        "energy_remaining": remaining,
        "per_turn_delta": delta,
        "turns_to_energy_target": turns_energy,
        "reachable_within_max_turns": reachable,
        "max_turns": cap,
        "min_turns_for_promotion_history_gate": min_history,
        "turns_lower_bound_with_history_gate": (
            max(turns_energy, min_history) if turns_energy is not None else None
        ),
        "energy_gate_only": True,
        "note": (
            "lower bound: HCI>=0.98 gate and fatal-dissonance gate not "
            "simulated (HCI needs rolling history)"
        ),
        "profile": prof,
    }


def farming_profitability(
    bot_turns_per_hour: int = 60,
    honest_turns_per_hour: int = 20,
    *,
    level: int = 1,
) -> Dict[str, Any]:
    """Bot-vs-honest XP/hour from live constants (D2 farming proof).

    Bot assumes every turn is a trivial auto-turn (BOT_PROFILE) fired
    ``bot_turns_per_hour`` times inside one
    ``FARMING_WINDOW_SECONDS`` window: the first
    ``FARMING_TRIVIAL_COUNT`` gains are full-rate, later gains in the
    window are multiplied by ``FARMING_GAIN_FACTOR`` (mirrors the
    guard in ``CognitivePoULedger.record_turn``). Honest assumes
    ``honest_turns_per_hour`` HONEST_PROFILE turns (complexity above
    the auto cap, so never counted as trivial). All assumptions are
    echoed in the result; change the arguments to re-run the proof.
    """
    lvl = max(1, int(level))
    bot_before = _sim_delta(BOT_PROFILE, lvl)
    bot_after = bot_before * float(FARMING_GAIN_FACTOR) if bot_before > 0 else bot_before
    honest_delta = _sim_delta(HONEST_PROFILE, lvl)
    n_bot = max(0, int(bot_turns_per_hour))
    n_honest = max(0, int(honest_turns_per_hour))
    full_turns = min(n_bot, int(FARMING_TRIVIAL_COUNT))
    throttled_turns = max(0, n_bot - full_turns)
    bot_xp_per_hour = full_turns * bot_before + throttled_turns * bot_after
    honest_xp_per_hour = n_honest * honest_delta
    ratio = (bot_xp_per_hour / honest_xp_per_hour) if honest_xp_per_hour > 0 else None
    target = _sim_target(lvl)
    return {
        "level": lvl,
        "energy_target_next_level": target,
        "bot_profile": dict(BOT_PROFILE),
        "honest_profile": dict(HONEST_PROFILE),
        "bot_turns_per_hour_assumed": n_bot,
        "honest_turns_per_hour_assumed": n_honest,
        "farming_window_seconds": float(FARMING_WINDOW_SECONDS),
        "farming_trivial_count": int(FARMING_TRIVIAL_COUNT),
        "farming_gain_factor": float(FARMING_GAIN_FACTOR),
        "bot_per_turn_before_guard": bot_before,
        "bot_per_turn_after_guard": bot_after,
        "bot_full_rate_turns_per_hour": full_turns,
        "bot_throttled_turns_per_hour": throttled_turns,
        "bot_xp_per_hour": bot_xp_per_hour,
        "honest_per_turn": honest_delta,
        "honest_xp_per_hour": honest_xp_per_hour,
        "bot_over_honest_ratio": ratio,
        "bot_profitable": (ratio > 1.0) if ratio is not None else False,
        "bot_turns_to_energy_target_full_rate": (
            simulate_turns_to_promotion(0.0, lvl, per_turn_delta=bot_before)[
                "turns_to_energy_target"
            ]
        ),
        "bot_turns_to_energy_target_guarded_rate": (
            simulate_turns_to_promotion(0.0, lvl, per_turn_delta=bot_after)[
                "turns_to_energy_target"
            ]
        ),
        "honest_turns_to_energy_target": (
            simulate_turns_to_promotion(0.0, lvl, per_turn_delta=honest_delta)[
                "turns_to_energy_target"
            ]
        ),
        "note": (
            "energy-only XP/hour under stated assumptions; HCI gate "
            "not simulated, so turns-to-target are lower bounds"
        ),
    }
