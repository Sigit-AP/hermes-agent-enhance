"""Read-only PoU mastery aggregator (D9 lab gate).

Pure reader over ``pou_ledger`` (owned by
:mod:`agent.tier3_cognitive_core`) plus a row count of
``turn_episodes`` (owned by :mod:`agent.pou_episodic`). This module
NEVER writes to the database (SQLite ``mode=ro`` URI plus
``PRAGMA query_only``; SELECT statements only) and never touches the
default home DB when ``db_path`` is None.

Cause-marker grammar (inspected from the real writers, not guessed):

* ``record_turn_event`` auto turns write
  ``auto-turn: {success}/{total} tools ok (precision ..), u=..(corr{N}/retry{..}/rep{..}/q{..}), ...``
  therefore corrections = ``corr{N}`` and tool errors = ``total - success``
  parsed from ``{success}/{total} tools ok``.
* ``record_session_review_outcome`` review turns write
  ``review: {hits} frustration signal(s) in {turns} user turn(s), ...``
  therefore corrections = ``{hits}``, and the clean variants contain
  ``no corrections`` (0 by absence of any marker).
* Direct ``record_turn(..., cause=...)`` rows keep the caller cause
  verbatim; only the markers above are counted, everything else
  contributes 0 (honest absence, not an invented signal).

Ratios are per ledger turn (``count / turns``), 0.0 when turns == 0.
All returned keys/values are ASCII-only (Windows cp1252 consoles).
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional, Union

_AUTO_CORR_RE = re.compile(r"\(corr(\d+)/retry")
_GENERIC_CORR_RE = re.compile(r"\bcorr(\d+)\b")
_FRUSTRATION_RE = re.compile(r"(\d+)\s+frustration signal")
_TOOLS_OK_RE = re.compile(r"(\d+)/(\d+)\s+tools ok")

_DBPATH = Union[str, Path, None]


def _parse_corrections(cause: str) -> int:
    """Corrections for one cause string (auto-turn or review marker)."""
    if not cause:
        return 0
    m = _AUTO_CORR_RE.search(cause)
    if m:
        return int(m.group(1))
    m = _FRUSTRATION_RE.search(cause)
    if m:
        return int(m.group(1))
    # "no corrections" and plain causes carry no numeric marker.
    return 0


def _parse_tool_errors(cause: str) -> tuple:
    """Return (tool_errors, tool_total, has_tool_data) for one cause."""
    if not cause:
        return 0, 0, False
    m = _TOOLS_OK_RE.search(cause)
    if not m:
        return 0, 0, False
    success = int(m.group(1))
    total = int(m.group(2))
    return max(0, total - success), total, True


def _empty_report() -> Dict[str, Any]:
    return {
        "turns": 0,
        "corrections": 0,
        "corrections_per_turn": 0.0,
        "tool_errors": 0,
        "tool_calls_total": 0,
        "tool_turns": 0,
        "tool_errors_per_turn": 0.0,
        "tool_errors_per_tool_turn": 0.0,
        "hci_mean": 0.0,
        "hci_turns": 0,
        "recall_hits": 0,
        "episodes": 0,
        "by_level": {},
    }


def mastery_report(db_path: _DBPATH = None) -> Dict[str, Any]:
    """Aggregate mastery metrics from a PoU ledger (read-only).

    Args:
        db_path: Path to ``cognitive_state.db``. ``None`` returns the
            empty report (never touches the default home DB), matching
            :func:`agent.pou_calibration.calibration_report`.

    Returns:
        Dict with ``turns``, ``corrections_per_turn``,
        ``tool_errors_per_turn`` (both parsed from real cause markers,
        see module docstring), ``hci_mean``, ``recall_hits`` (count of
        rows in ``turn_episodes``; 0 when that table is absent), totals,
        and ``by_level`` mapping each level to its own turns,
        corrections, tool errors, ratios and ``hci_mean``. Missing or
        unreadable DBs return the empty report (all zeros).
    """
    if db_path is None:
        return _empty_report()
    path = Path(db_path)
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=30.0)
    except Exception:
        return _empty_report()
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
            if not exists:
                return _empty_report()
            rows = conn.execute(
                "SELECT current_level, hci, cause FROM pou_ledger ORDER BY id"
            ).fetchall()
        except Exception:
            return _empty_report()
        episodes = 0
        try:
            ep = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name = 'turn_episodes'"
            ).fetchone()
            if ep:
                episodes = int(
                    conn.execute("SELECT COUNT(*) FROM turn_episodes").fetchone()[0]
                )
        except Exception:
            episodes = 0
    finally:
        try:
            conn.close()
        except Exception:
            pass

    turns = len(rows)
    if turns == 0:
        rep = _empty_report()
        rep["recall_hits"] = episodes
        rep["episodes"] = episodes
        return rep

    total_corr = 0
    total_tool_err = 0
    total_tool_calls = 0
    tool_turns = 0
    hcis = []
    by_level: Dict[int, Dict[str, Any]] = {}
    for level_raw, hci_raw, cause_raw in rows:
        try:
            lvl = int(level_raw)
        except (TypeError, ValueError):
            lvl = 1
        cause = str(cause_raw or "")
        corr = _parse_corrections(cause)
        terr, ttotal, has_tools = _parse_tool_errors(cause)
        bucket = by_level.setdefault(
            lvl,
            {
                "turns": 0,
                "corrections": 0,
                "tool_errors": 0,
                "tool_calls_total": 0,
                "tool_turns": 0,
                "_hci_sum": 0.0,
                "_hci_n": 0,
            },
        )
        bucket["turns"] += 1
        bucket["corrections"] += corr
        bucket["tool_errors"] += terr
        bucket["tool_calls_total"] += ttotal
        if has_tools:
            bucket["tool_turns"] += 1
            tool_turns += 1
        total_corr += corr
        total_tool_err += terr
        total_tool_calls += ttotal
        if hci_raw is not None:
            try:
                hv = float(hci_raw)
                hcis.append(hv)
                bucket["_hci_sum"] += hv
                bucket["_hci_n"] += 1
            except (TypeError, ValueError):
                pass

    by_level_out: Dict[str, Any] = {}
    for lvl in sorted(by_level):
        b = by_level[lvl]
        n = b["turns"]
        by_level_out[lvl] = {
            "turns": n,
            "corrections": b["corrections"],
            "corrections_per_turn": (b["corrections"] / n) if n else 0.0,
            "tool_errors": b["tool_errors"],
            "tool_errors_per_turn": (b["tool_errors"] / n) if n else 0.0,
            "tool_calls_total": b["tool_calls_total"],
            "tool_turns": b["tool_turns"],
            "hci_mean": (b["_hci_sum"] / b["_hci_n"]) if b["_hci_n"] else 0.0,
        }

    return {
        "turns": turns,
        "corrections": total_corr,
        "corrections_per_turn": total_corr / turns,
        "tool_errors": total_tool_err,
        "tool_calls_total": total_tool_calls,
        "tool_turns": tool_turns,
        "tool_errors_per_turn": total_tool_err / turns,
        "tool_errors_per_tool_turn": (
            total_tool_err / tool_turns if tool_turns else 0.0
        ),
        "hci_mean": (sum(hcis) / len(hcis)) if hcis else 0.0,
        "hci_turns": len(hcis),
        "recall_hits": episodes,
        "episodes": episodes,
        "by_level": by_level_out,
    }
