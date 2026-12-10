"""Tests for `hermes audit --json` (D4, read-only audit dump).

Seeded tmp ledger via record_turn_event / record_turn(episode_summary),
cmd_audit invoked directly (same pattern as cmd_level/cmd_why in
test_virtual_production.py) plus one subprocess parser-wiring check.
Read-only proof: sha256 of the db file is identical before/after.
"""

import argparse
import gc
import hashlib
import io
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed(db: Path) -> int:
    from agent.tier3_cognitive_core import (
        CognitivePoULedger,
        PoUInteractionMetrics,
        record_turn_event,
    )

    msgs = [
        {"role": "user", "content": "please fix the deploy script"},
        {"role": "tool", "content": "ok done"},
        {"role": "assistant", "content": "fixed"},
    ]
    record_turn_event(
        "audit-test", msgs, completed=True, interrupted=False,
        db_path=db, final_response="fixed",
    )
    try:
        record_turn_event(
            "audit-test", msgs, completed=True, interrupted=False,
            db_path=db, final_response="fixed again",
            episode_summary="audit explicit episode turn",
        )
    except TypeError:
        pass
    ledger = CognitivePoULedger(db)
    good = PoUInteractionMetrics(0.8, 0.95, 0.9, 0.95, 0.7)
    try:
        ledger.record_turn(
            "audit-test", good, cause="audit seed turn",
            episode_summary="audit direct episode turn",
        )
    except TypeError:
        ledger.record_turn("audit-test", good, cause="audit seed turn")
    with sqlite3.connect(str(db), timeout=30.0) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM pou_ledger").fetchone()[0])


def _run_audit(db, limit=20, as_json=True):
    import hermes_cli.main as main

    buf = io.StringIO()
    with redirect_stdout(buf):
        main.cmd_audit(argparse.Namespace(json=as_json, db=str(db), limit=limit))
    return buf.getvalue()


class TestHermesAudit(unittest.TestCase):
    def _tmpdir(self):
        td = tempfile.mkdtemp(prefix="pou_audit_")

        def _cleanup():
            try:
                import agent.tier3_cognitive_core as core

                core._cached_ledger.cache_clear()
            except Exception:
                pass
            gc.collect()
            shutil.rmtree(td, ignore_errors=True)

        self.addCleanup(_cleanup)
        return Path(td)

    def test_json_dump_turns_and_readonly(self):
        db = self._tmpdir() / "cognitive_state.db"
        seeded = _seed(db)
        self.assertEqual(seeded, 3)
        before = _sha256(db)
        payload = json.loads(_run_audit(db))
        self.assertEqual(payload["ledger"]["turns"], seeded)
        self.assertEqual(len(payload["ledger"]["rows"]), seeded)
        causes = [r.get("cause", "") for r in payload["ledger"]["rows"]]
        self.assertTrue(any("audit seed turn" in c for c in causes))
        self.assertIsInstance(payload["quests"], list)
        self.assertIsInstance(payload["episodes"], list)
        self.assertGreaterEqual(len(payload["episodes"]), 1)
        self.assertIn("ENERGY_SCALE", payload["gates"]["constants"])
        self.assertEqual(payload["mastery"]["turns"], seeded)
        self.assertEqual(payload["ops"]["turns"], seeded)
        self.assertEqual(_sha256(db), before)

    def test_limit_caps_rows_not_turns(self):
        db = self._tmpdir() / "cognitive_state.db"
        seeded = _seed(db)
        payload = json.loads(_run_audit(db, limit=2))
        self.assertEqual(payload["ledger"]["turns"], seeded)
        self.assertEqual(len(payload["ledger"]["rows"]), 2)

    def test_human_text_mode(self):
        db = self._tmpdir() / "cognitive_state.db"
        seeded = _seed(db)
        out = _run_audit(db, as_json=False)
        self.assertIn("Ledger turns", out)
        self.assertIn(str(seeded), out)
        self.assertIn("--json", out)

    def test_missing_tables_empty_no_crash(self):
        db = self._tmpdir() / "empty.db"
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute("CREATE TABLE unrelated (id INTEGER)")
            conn.commit()
        before = _sha256(db)
        payload = json.loads(_run_audit(db))
        self.assertEqual(payload["ledger"], {"turns": 0, "rows": []})
        self.assertEqual(payload["quests"], [])
        self.assertEqual(payload["episodes"], [])
        self.assertIn("ENERGY_SCALE", payload["gates"]["constants"])
        self.assertEqual(payload["mastery"]["turns"], 0)
        self.assertIn("turns", payload["ops"])
        self.assertEqual(_sha256(db), before)

    def test_missing_db_file_not_created(self):
        db = self._tmpdir() / "does-not-exist.db"
        payload = json.loads(_run_audit(db))
        self.assertEqual(payload["ledger"]["turns"], 0)
        self.assertEqual(payload["ledger"]["rows"], [])
        self.assertFalse(db.exists())

    def test_subprocess_parser_wiring(self):
        db = self._tmpdir() / "cognitive_state.db"
        seeded = _seed(db)
        before = _sha256(db)
        proc = subprocess.run(
            [sys.executable, "-m", "hermes_cli.main", "audit",
             "--json", "--db", str(db), "--limit", "5"],
            capture_output=True, text=True, timeout=180,
            cwd=str(PROJECT_ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["ledger"]["turns"], seeded)
        self.assertEqual(_sha256(db), before)


if __name__ == "__main__":
    unittest.main()
