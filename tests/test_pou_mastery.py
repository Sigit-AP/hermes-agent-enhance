"""Tests for agent.pou_mastery.mastery_report (read-only D9 aggregator).

Seeds temp ledgers through the real writer
``agent.tier3_cognitive_core.record_turn_event`` with known correction
counts (user texts containing CORRECTION_PHRASES) and known tool
failures (JSON tool contents with success === False, which
``_turn_tool_stats`` counts as not-ok, producing the real
``"{success}/{total} tools ok"`` + ``corr{N}`` cause markers).

Expected ratios are exact fractions computed from the crafted turns:
  A clean       : corr 0, tools 1 ok / 1 total          -> errors 0
  B correction  : corr 1, tools 1 ok / 2 total          -> errors 1
  C corrections : corr 2, tools 0                        -> errors 0
  D clean       : corr 0, tools 0                        -> errors 0
Totals over 4 turns: corrections 3 -> 0.75/turn; tool errors 1 -> 0.25/turn.
"""

import gc
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.pou_episodic import record_episode
from agent.pou_mastery import mastery_report
from agent.tier3_cognitive_core import CognitivePoULedger, record_turn_event


def _tool_ok():
    return {"role": "tool", "content": json.dumps({"success": True, "result": "fine"})}


def _tool_fail():
    return {"role": "tool", "content": json.dumps({"success": False, "error": "boom"})}


def _user(text):
    return {"role": "user", "content": text}


class TestPouMastery(unittest.TestCase):
    def _new_db(self, name="cog.db"):
        tmp = tempfile.mkdtemp(prefix="pou_mastery_")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(gc.collect)
        return Path(tmp) / name

    def _seed_four_turns(self, db):
        out = record_turn_event(
            "sA", [_user("please fix the parser"), _tool_ok()],
            completed=True, interrupted=False, db_path=db, final_response="done",
        )
        self.assertIsNotNone(out)
        out = record_turn_event(
            "sB", [_user("that's wrong, fix it"), _tool_fail(), _tool_ok()],
            completed=True, interrupted=False, db_path=db, final_response="done",
        )
        self.assertIsNotNone(out)
        out = record_turn_event(
            "sC",
            [_user("that's wrong again"), _user("stop doing that"), _user("try once more")],
            completed=True, interrupted=False, db_path=db, final_response="done",
        )
        self.assertIsNotNone(out)
        out = record_turn_event(
            "sD", [_user("thanks, looks good")],
            completed=True, interrupted=False, db_path=db, final_response="done",
        )
        self.assertIsNotNone(out)

    def test_exact_ratios_from_record_turn_event(self):
        db = self._new_db()
        CognitivePoULedger(db)  # schema (writer also ensures it)
        self._seed_four_turns(db)
        # Episodes: 2 rows -> recall_hits must equal the episode count.
        record_episode(db, 1, "sA", [_user("please fix the parser")], "done", 1, 1, True)
        record_episode(db, 2, "sB", [_user("that's wrong, fix it")], "done", 1, 2, True)

        with sqlite3.connect(str(db), timeout=30.0) as conn:
            causes = [r[0] for r in conn.execute(
                "SELECT cause FROM pou_ledger ORDER BY id").fetchall()]
            episode_count = conn.execute(
                "SELECT COUNT(*) FROM turn_episodes").fetchone()[0]
        # record_turn_event may also write same-txn episodes (SYNC-2);
        # record_episode above uses INSERT OR REPLACE on ids 1-2.
        self.assertGreaterEqual(episode_count, 2)
        # Precondition: real markers present (guards against silent drift).
        self.assertIn("corr0/retry", causes[0])
        self.assertIn("1/1 tools ok", causes[0])
        self.assertIn("corr1/retry", causes[1])
        self.assertIn("1/2 tools ok", causes[1])
        self.assertIn("corr2/retry", causes[2])
        self.assertIn("0/0 tools ok", causes[2])

        rep = mastery_report(db)
        self.assertEqual(rep["turns"], 4)
        self.assertEqual(rep["corrections"], 3)
        self.assertEqual(rep["corrections_per_turn"], 0.75)
        self.assertEqual(rep["tool_errors"], 1)
        self.assertEqual(rep["tool_errors_per_turn"], 0.25)
        self.assertEqual(rep["tool_calls_total"], 3)
        self.assertEqual(rep["tool_turns"], 4)  # every auto-turn writes tools-ok
        self.assertEqual(rep["tool_errors_per_tool_turn"], 0.25)
        self.assertEqual(rep["recall_hits"], episode_count)
        self.assertEqual(rep["episodes"], episode_count)
        self.assertGreater(rep["hci_mean"], 0.0)
        # by_level: all 4 turns at L1 (energy far below T(2)).
        self.assertEqual(set(rep["by_level"].keys()), {1})
        lvl1 = rep["by_level"][1]
        self.assertEqual(lvl1["turns"], 4)
        self.assertEqual(lvl1["corrections"], 3)
        self.assertEqual(lvl1["corrections_per_turn"], 0.75)
        self.assertEqual(lvl1["tool_errors"], 1)
        self.assertEqual(lvl1["tool_errors_per_turn"], 0.25)
        self.assertAlmostEqual(lvl1["hci_mean"], rep["hci_mean"], places=12)
        for v in rep.values():
            if isinstance(v, str):
                v.encode("ascii")  # ASCII-only surface

    def test_review_frustration_marker(self):
        # Direct rows carrying the real review-outcome cause shape:
        # "review: {hits} frustration signal(s) in {turns} user turn(s)".
        db = self._new_db()
        CognitivePoULedger(db)
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            rows = [
                (2, "review: 2 frustration signal(s) in 3 user turn(s), quadratic slash applied", 0.5),
                (1, "review: no corrections, 2 learning action(s) saved over 1 user turn(s)", 0.9),
            ]
            for i, (lvl, cause, hci) in enumerate(rows):
                conn.execute(
                    "INSERT INTO pou_ledger (timestamp, session_key, complexity,"
                    " comprehension, soul_assimilation, precision, satisfaction,"
                    " energy_delta, cumulative_energy, current_level,"
                    " state_hash, cause, hci)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (1700000000.0 + i, f"s{i}", 0.3, 0.5, 0.5, 0.5, -0.6,
                     10.0, 100.0, lvl, "tier3-verified", cause, hci),
                )
            conn.commit()
        rep = mastery_report(db)
        self.assertEqual(rep["turns"], 2)
        self.assertEqual(rep["corrections"], 2)
        self.assertEqual(rep["corrections_per_turn"], 1.0)
        self.assertEqual(rep["tool_errors"], 0)
        self.assertEqual(rep["tool_errors_per_turn"], 0.0)
        self.assertAlmostEqual(rep["hci_mean"], 0.7, places=12)
        self.assertEqual(rep["by_level"][2]["corrections"], 2)
        self.assertEqual(rep["by_level"][1]["corrections"], 0)
        self.assertEqual(rep["recall_hits"], 0)  # no turn_episodes table

    def test_empty_and_missing(self):
        db = self._new_db()
        CognitivePoULedger(db)
        rep = mastery_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["corrections_per_turn"], 0.0)
        self.assertEqual(rep["tool_errors_per_turn"], 0.0)
        self.assertEqual(rep["hci_mean"], 0.0)
        self.assertEqual(rep["by_level"], {})

        missing = self._new_db("nope.db")
        rep = mastery_report(missing)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["recall_hits"], 0)

        rep = mastery_report(None)  # never the default home DB
        self.assertEqual(rep["turns"], 0)

    def test_read_only(self):
        db = self._new_db()
        self._seed_four_turns(db)

        def snapshot():
            with sqlite3.connect(str(db), timeout=30.0) as conn:
                return conn.execute(
                    "SELECT id, cause, hci, current_level FROM pou_ledger ORDER BY id"
                ).fetchall()

        before = snapshot()
        mastery_report(db)
        self.assertEqual(snapshot(), before)


class TestPouMasteryDefensiveBranches(unittest.TestCase):
    def _new_db(self, name="cog.db"):
        tmp = tempfile.mkdtemp(prefix="pou_mastery_")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(gc.collect)
        return Path(tmp) / name

    def _insert(self, db, lvl, hci, cause):
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute(
                "INSERT INTO pou_ledger (timestamp, session_key, complexity,"
                " comprehension, soul_assimilation, precision, satisfaction,"
                " energy_delta, cumulative_energy, current_level,"
                " state_hash, cause, hci)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (1700000000.0, "s", 0.3, 0.5, 0.5, 0.5, 0.0,
                 10.0, 100.0, lvl, "tier3-verified", cause, hci),
            )
            conn.commit()

    def test_missing_ledger_table_returns_empty(self):
        db = self._new_db("bare.db")
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute("CREATE TABLE other (id INTEGER PRIMARY KEY)")
            conn.commit()
        rep = mastery_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["by_level"], {})

    def test_wrong_schema_ledger_returns_empty(self):
        db = self._new_db("wrong.db")
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute("CREATE TABLE pou_ledger (id INTEGER PRIMARY KEY)")
            conn.commit()
        rep = mastery_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["corrections"], 0)

    def test_corrupt_db_file_returns_empty(self):
        db = self._new_db("corrupt.db")
        db.write_bytes(b"this is not a sqlite database at all")
        rep = mastery_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["recall_hits"], 0)

    def test_bad_typed_cells_and_empty_causes(self):
        db = self._new_db()
        CognitivePoULedger(db)  # schema only
        # Bad level -> 1, bad hci skipped, empty cause parses to zeros.
        self._insert(db, "bad-level", "bad-hci", "")
        # None cause likewise; valid hci at level 2.
        self._insert(db, 2, 0.8, None)
        # Real markers at level 2: corr3, 1 of 2 tools ok -> 1 error.
        self._insert(db, 2, None, "auto-turn: 1/2 tools ok (corr3/retry0)")
        rep = mastery_report(db)
        self.assertEqual(rep["turns"], 3)
        self.assertEqual(rep["corrections"], 3)
        self.assertEqual(rep["tool_errors"], 1)
        self.assertEqual(rep["tool_calls_total"], 2)
        self.assertEqual(rep["tool_turns"], 1)
        self.assertEqual(rep["hci_turns"], 1)
        self.assertAlmostEqual(rep["hci_mean"], 0.8, places=12)
        self.assertEqual(rep["by_level"][1]["turns"], 1)
        self.assertEqual(rep["by_level"][1]["corrections"], 0)
        self.assertEqual(rep["by_level"][2]["turns"], 2)
        self.assertEqual(rep["by_level"][2]["corrections"], 3)
        self.assertEqual(rep["by_level"][2]["tool_errors"], 1)


if __name__ == "__main__":
    unittest.main()
