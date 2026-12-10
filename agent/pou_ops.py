"""Read-only PoU ops SLO check (D8 lab gate).

Pure reader over ``pou_ledger`` (owned by
:mod:`agent.tier3_cognitive_core`). NEVER writes to the database
(SQLite ``mode=ro`` URI plus ``PRAGMA query_only``; SELECT only) and
never touches the default home DB when ``db_path`` is None.

SLO honesty notes:

* Write success: the ledger stores only successful turn rows; there
  is no attempts counter anywhere in the schema, so a true
  rows/attempts rate is NOT derivable from the DB. The reported
  ``write_success_rate`` is therefore the documented proxy
  ``1.0 if turns > 0 else 0.0`` with ``write_success_rate_basis``
  saying so verbatim -- it is a presence signal, not a measured
  success rate.
* ``db_size_bytes`` is the main DB file size only (``-wal``/``-shm``
  sidecars are not counted).
* ``ledger_silence_days`` is ``(now - max(timestamp)) / 86400``;
  ``None`` when there are no turns (nothing to measure silence from).

Alerts (ASCII strings):

* silence: ``ledger_silence_days > silence_threshold_days`` (default
  7.0 days, per P08). An empty-but-present ledger reports turns=0
  and silence stays None; only an actually stale last-turn
  timestamp fires this alert.
* size: ``db_size_bytes > db_size_threshold_bytes`` (default 100 MiB,
  configurable via parameter).
* missing: db_path is None or the file does not exist.

All returned strings are ASCII-only (Windows cp1252 consoles).
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional, Union

SILENCE_ALERT_DAYS = 7.0
DB_SIZE_ALERT_BYTES = 100 * 1024 * 1024  # 100 MiB (main file only)

_DBPATH = Union[str, Path, None]


def ops_check(
    db_path: _DBPATH = None,
    *,
    now: Optional[float] = None,
    silence_threshold_days: float = SILENCE_ALERT_DAYS,
    db_size_threshold_bytes: int = DB_SIZE_ALERT_BYTES,
) -> Dict[str, Any]:
    """Compute the ops SLO snapshot for a PoU ledger (read-only).

    Args:
        db_path: Path to ``cognitive_state.db``. ``None`` returns the
            missing-db snapshot (never the default home DB).
        now: Epoch seconds used as "now" (defaults to ``time.time()``);
            injectable for deterministic tests.
        silence_threshold_days: Alert when ledger silence exceeds this.
        db_size_threshold_bytes: Alert when the DB file exceeds this.

    Returns:
        Dict with ``write_success_rate`` (+ ``_basis``),
        ``db_size_bytes``, ``ledger_silence_days``, ``turns``,
        ``last_timestamp``, the thresholds used, and ``alerts``.
    """
    now_ts = float(now) if now is not None else time.time()
    try:
        silence_thr = float(silence_threshold_days)
    except (TypeError, ValueError):
        silence_thr = SILENCE_ALERT_DAYS
    try:
        size_thr = int(db_size_threshold_bytes)
    except (TypeError, ValueError):
        size_thr = DB_SIZE_ALERT_BYTES

    base: Dict[str, Any] = {
        "write_success_rate": 0.0,
        "write_success_rate_basis": (
            "proxy: 1.0 if turns present else 0.0 "
            "(no attempts counter in ledger schema; rows/attempts not derivable)"
        ),
        "db_size_bytes": 0,
        "ledger_silence_days": None,
        "turns": 0,
        "last_timestamp": None,
        "silence_threshold_days": silence_thr,
        "db_size_threshold_bytes": size_thr,
        "alerts": [],
    }
    if db_path is None:
        base["alerts"] = ["ledger missing: no db_path given"]
        return base

    path = Path(db_path)
    if not path.exists():
        base["alerts"] = ["ledger missing: db file not found"]
        return base
    try:
        base["db_size_bytes"] = int(path.stat().st_size)
    except Exception:
        base["db_size_bytes"] = 0

    turns = 0
    last_ts: Optional[float] = None
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=30.0)
    except Exception:
        base["alerts"] = ["ledger unreadable: cannot open db read-only"]
        return base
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
            if exists:
                row = conn.execute(
                    "SELECT COUNT(*), MAX(timestamp) FROM pou_ledger"
                ).fetchone()
                turns = int(row[0] or 0)
                if row[1] is not None:
                    last_ts = float(row[1])
        except Exception:
            turns = 0
            last_ts = None
    finally:
        try:
            conn.close()
        except Exception:
            pass

    base["turns"] = turns
    base["last_timestamp"] = last_ts
    base["write_success_rate"] = 1.0 if turns > 0 else 0.0
    if last_ts is not None:
        base["ledger_silence_days"] = max(0.0, (now_ts - last_ts) / 86400.0)

    alerts = []
    silence = base["ledger_silence_days"]
    if silence is not None and silence > silence_thr:
        alerts.append(
            "ledger silence %.1fd exceeds %.1fd threshold" % (silence, silence_thr)
        )
    if base["db_size_bytes"] > size_thr:
        alerts.append(
            "db size %d bytes exceeds %d bytes threshold"
            % (base["db_size_bytes"], size_thr)
        )
    base["alerts"] = alerts
    return base
