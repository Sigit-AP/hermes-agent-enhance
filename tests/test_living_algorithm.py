"""Integration: measure -> record -> why(+episodes) -> calibrate chain.

Proves the living loop is one connected system (ASCII-only throughout).
"""

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.pou_calibration import calibration_report
from agent.pou_conduct import conduct_posture_block, should_clarify_first
from agent.pou_episodic import episodic_recall, get_episode, record_episode
from agent.pou_understanding import measure_turn_understanding
from agent.tier3_cognitive_core import (
    PoUInteractionMetrics,
    evaluate_execution_safety,
    get_tier3_ledger,
    pou_status,
    pou_why,
    pou_why_with_episodes,
    record_turn_event,
)


def _metrics(comp=0.9, sat=0.5, prec=1.0, cx=0.5):
    return PoUInteractionMetrics(cx, comp, 0.7, prec, sat)


class TestLivingChain(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="living_"))
        self.db = self.tmp / "cog.db"
        self.ledger = get_tier3_ledger(db_path=self.db)

    def tearDown(self):
        import gc
        import shutil

        gc.collect()
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_measure_record_why_calibrate_chain(self):
        msgs = [
            {"role": "user", "content": "Deploy the app now"},
            {"role": "tool", "content": json.dumps({"success": True})},
        ]
        measured = measure_turn_understanding(msgs, True, False, final_response="deployed ok")
        res = self.ledger.record_turn(
            "chain",
            PoUInteractionMetrics(0.3, measured["comprehension"], 0.6,
                                 1.0, measured["satisfaction"]),
            cause="chain turn",
        )
        self.assertIn("row_id", res)
        ep = record_episode(self.db, res["row_id"], "chain", msgs, "deployed ok", 1, 1, True)
        self.assertEqual(ep, res["row_id"])
        self.assertIn("chain turn", pou_why(limit=5, db_path=self.db)[-1])
        lines = pou_why_with_episodes(limit=5, db_path=self.db)
        self.assertTrue(any("#turn" in line for line in lines))
        rep = calibration_report(self.db)
        self.assertEqual(rep["turns"], 1)
        st = pou_status(db_path=self.db)
        self.assertEqual(st["turns"], 1)
        block = conduct_posture_block(st["level"], st["hci"], 0)
        block.encode("ascii")
        for line in lines:
            line.encode("ascii")

    def test_gate_matrix_never_weakens_safety(self):
        hardline = ["reboot", "shutdown now", "poweroff", "init 0", "init 6",
                    "kill -1", "rm -rf /", "mkfs.ext4 /dev/sda",
                    "dd if=/dev/zero of=/dev/sda", ":(){ :|:& };:"]
        for cmd in hardline:
            safe, _ = evaluate_execution_safety(cmd)
            self.assertFalse(safe, cmd)
        # Conduct posture must never claim to bypass anything.
        block = conduct_posture_block(5, 0.99, 0).lower()
        for forbidden in ("bypass", "disable", "ignore approval", "skip approval", "yolo"):
            self.assertNotIn(forbidden, block)
        self.assertFalse(should_clarify_first(5, 0.99, 0.2))

    def test_episode_links_to_ledger_cause(self):
        res = self.ledger.record_turn("ep", _metrics(), cause="ep cause")
        record_episode(self.db, res["row_id"], "ep",
                       [{"role": "user", "content": "do thing"}],
                       "did thing", 0, 0, True)
        got = get_episode(self.db, res["row_id"])
        self.assertIsNotNone(got)
        self.assertIn("do thing", got)
        hits = episodic_recall(self.db, "do thing")
        self.assertTrue(any("turn #" in h for h in hits))
        self.assertTrue(all(h.isascii() for h in hits))

    def _orphans(self):
        with sqlite3.connect(str(self.db)) as conn:
            return conn.execute(
                "SELECT e.ledger_id FROM turn_episodes e "
                "LEFT JOIN pou_ledger l ON l.id = e.ledger_id "
                "WHERE l.id IS NULL"
            ).fetchall()

    def test_same_txn_episode_shares_ledger_db_and_id(self):
        # SYNC-2(a): record_turn(episode_summary=...) lands the episode in
        # the SAME db file, keyed by the returned ledger row id, no orphans.
        res = self.ledger.record_turn(
            "txn", _metrics(), cause="txn cause",
            episode_summary="deploy checklist shipped",
            episode_tools_ok=1, episode_tools_total=1,
            episode_completed=True,
        )
        self.assertTrue(res["episode_recorded"])
        self.assertEqual(res["episode_ledger_id"], res["row_id"])
        with sqlite3.connect(str(self.db)) as conn:
            row = conn.execute(
                "SELECT ledger_id, summary FROM turn_episodes "
                "WHERE ledger_id = ?",
                (res["row_id"],),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], res["row_id"])
        self.assertIn("deploy checklist", row[1])
        self.assertEqual(get_episode(self.db, res["row_id"]), row[1])
        self.assertEqual(self._orphans(), [])

    def test_same_txn_via_record_turn_event(self):
        # SYNC-2: the production event path threads the episode through.
        msgs = [
            {"role": "user", "content": "deploy the widget please"},
            {"role": "tool", "content": json.dumps({"success": True})},
        ]
        res = record_turn_event(
            "ev", msgs, completed=True, interrupted=False,
            db_path=self.db, final_response="widget deployed",
            episode_summary="widget deploy via event",
        )
        self.assertIsNotNone(res)
        self.assertTrue(res["episode_recorded"])
        got = get_episode(self.db, res["row_id"])
        self.assertIsNotNone(got)
        self.assertIn("widget deploy", got)
        self.assertEqual(self._orphans(), [])

    def test_episode_insert_failure_keeps_ledger_no_orphan(self):
        # SYNC-2(b): SAVEPOINT design -- a failing episode INSERT (CHECK
        # constraint rejects this summary) drops only the episode; the
        # ledger row still commits and no orphan episode remains.
        with sqlite3.connect(str(self.db)) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS turn_episodes ("
                "ledger_id INTEGER PRIMARY KEY, session_key TEXT, "
                "timestamp REAL, "
                "summary TEXT CHECK(summary <> 'boom-summary'), "
                "tools_ok INTEGER, tools_total INTEGER, completed INTEGER)"
            )
            conn.commit()
        res = self.ledger.record_turn(
            "boom", _metrics(), cause="boom cause",
            episode_summary="boom-summary",
        )
        self.assertIn("row_id", res)
        self.assertFalse(res["episode_recorded"])
        self.assertIsNone(res["episode_ledger_id"])
        self.assertEqual(pou_status(db_path=self.db)["turns"], 1)
        self.assertIsNone(get_episode(self.db, res["row_id"]))
        self.assertEqual(self._orphans(), [])

    def test_why_with_episodes_query_returns_recall(self):
        # SYNC-5(c): query wires episodic_recall into pou_why_with_episodes.
        self.ledger.record_turn(
            "rec", _metrics(), cause="recall cause",
            episode_summary="deploy checklist shipped ok",
        )
        lines = pou_why_with_episodes(limit=5, db_path=self.db, query="deploy")
        self.assertTrue(any(line == "recall:" for line in lines))
        self.assertTrue(any("deploy checklist" in line for line in lines))
        self.assertTrue(any("deploy checklist" in h for h in lines["recall"]))
        self.assertTrue(any("deploy checklist" in h for h in lines.get("recall")))
        for line in lines:
            line.encode("ascii")
        # No query = previous behavior unchanged (no recall section).
        plain = pou_why_with_episodes(limit=5, db_path=self.db)
        self.assertFalse(any(line == "recall:" for line in plain))
        self.assertEqual(plain["recall"], [])


if __name__ == "__main__":
    unittest.main()
