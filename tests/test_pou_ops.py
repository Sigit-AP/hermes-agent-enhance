"""Tests for agent.pou_ops.ops_check (read-only D8 SLO/alerts).

Fixtures are temp ledgers built via CognitivePoULedger with rows whose
timestamps are crafted directly in SQL (record_turn always stamps
time.time(), so old-timestamp fixtures need direct INSERT).
"""

import gc
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.pou_ops import DB_SIZE_ALERT_BYTES, SILENCE_ALERT_DAYS, ops_check
from agent.tier3_cognitive_core import CognitivePoULedger, PoUInteractionMetrics


def _good() -> PoUInteractionMetrics:
    return PoUInteractionMetrics(
        task_complexity=0.8, master_comprehension=0.95, soul_assimilation=0.9,
        execution_precision=1.0, master_satisfaction=0.8,
    )


def _insert_row(db, ts, cause="run", level=1):
    with sqlite3.connect(str(db), timeout=30.0) as conn:
        conn.execute(
            "INSERT INTO pou_ledger (timestamp, session_key, complexity,"
            " comprehension, soul_assimilation, precision, satisfaction,"
            " energy_delta, cumulative_energy, current_level,"
            " state_hash, cause, hci)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, "s", 0.5, 0.8, 0.8, 0.9, 0.4, 50.0, 100.0, level,
             "tier3-verified", cause, 0.8),
        )
        conn.commit()


class TestPouOps(unittest.TestCase):
    def _new_db(self, name="cog.db"):
        tmp = tempfile.mkdtemp(prefix="pou_ops_")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(gc.collect)
        return Path(tmp) / name

    def test_no_alert_recent_turn(self):
        db = self._new_db()
        ledger = CognitivePoULedger(db)
        ledger.record_turn("s0", _good(), cause="run 0")
        rep = ops_check(db)
        self.assertEqual(rep["turns"], 1)
        self.assertEqual(rep["write_success_rate"], 1.0)
        self.assertIn("no attempts counter", rep["write_success_rate_basis"])
        self.assertGreater(rep["db_size_bytes"], 0)
        self.assertLessEqual(rep["db_size_bytes"], DB_SIZE_ALERT_BYTES)
        self.assertIsNotNone(rep["ledger_silence_days"])
        self.assertLess(rep["ledger_silence_days"], SILENCE_ALERT_DAYS)
        self.assertEqual(rep["alerts"], [])

    def test_silence_alert_fires_old_timestamps(self):
        db = self._new_db()
        CognitivePoULedger(db)
        now = time.time()
        _insert_row(db, now - 8 * 86400.0)
        _insert_row(db, now - 30 * 86400.0)
        rep = ops_check(db, now=now)
        self.assertEqual(rep["turns"], 2)
        # Silence is from the LAST timestamp: 8 days ago.
        self.assertAlmostEqual(rep["ledger_silence_days"], 8.0, places=6)
        self.assertTrue(any("silence" in a for a in rep["alerts"]), rep["alerts"])
        for a in rep["alerts"]:
            a.encode("ascii")

    def test_no_silence_alert_just_under_threshold(self):
        db = self._new_db()
        CognitivePoULedger(db)
        now = 1_700_000_000.0
        _insert_row(db, now - 6 * 86400.0)
        rep = ops_check(db, now=now)
        self.assertAlmostEqual(rep["ledger_silence_days"], 6.0, places=6)
        self.assertEqual(rep["alerts"], [])

    def test_db_size_alert_configurable_threshold(self):
        db = self._new_db()
        CognitivePoULedger(db)
        _insert_row(db, time.time())
        size = db.stat().st_size
        self.assertGreater(size, 0)
        # Threshold below actual size -> alert; default threshold -> none.
        rep = ops_check(db, db_size_threshold_bytes=size - 1)
        self.assertTrue(any("db size" in a for a in rep["alerts"]), rep["alerts"])
        rep2 = ops_check(db)  # default 100 MiB
        self.assertFalse(any("db size" in a for a in rep2["alerts"]))

    def test_silence_threshold_configurable(self):
        db = self._new_db()
        CognitivePoULedger(db)
        now = 1_700_000_000.0
        _insert_row(db, now - 2 * 86400.0)
        rep = ops_check(db, now=now, silence_threshold_days=1.0)
        self.assertTrue(any("silence" in a for a in rep["alerts"]))
        rep2 = ops_check(db, now=now, silence_threshold_days=7.0)
        self.assertEqual(rep2["alerts"], [])

    def test_missing_and_none(self):
        rep = ops_check(self._new_db("nope.db"))
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["write_success_rate"], 0.0)
        self.assertIsNone(rep["ledger_silence_days"])
        self.assertTrue(rep["alerts"])  # missing fires an alert

        rep = ops_check(None)
        self.assertEqual(rep["turns"], 0)
        self.assertTrue(rep["alerts"])

    def test_empty_ledger_no_silence_alert(self):
        db = self._new_db()
        CognitivePoULedger(db)  # schema only, zero turns
        rep = ops_check(db)
        self.assertEqual(rep["turns"], 0)
        self.assertIsNone(rep["ledger_silence_days"])
        self.assertEqual(rep["alerts"], [])

    def test_read_only(self):
        db = self._new_db()
        CognitivePoULedger(db)
        _insert_row(db, time.time())

        def snapshot():
            with sqlite3.connect(str(db), timeout=30.0) as conn:
                return conn.execute(
                    "SELECT id, timestamp, cause FROM pou_ledger ORDER BY id"
                ).fetchall()

        before = snapshot()
        ops_check(db)
        self.assertEqual(snapshot(), before)


class TestPouOpsDefensiveBranches(unittest.TestCase):
    def _new_db(self, name="cog.db"):
        tmp = tempfile.mkdtemp(prefix="pou_ops_")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(gc.collect)
        return Path(tmp) / name

    def test_bad_threshold_types_fall_back_to_defaults(self):
        for bad in ("bad", None, [], {}):
            rep = ops_check(None, silence_threshold_days=bad)
            self.assertEqual(rep["silence_threshold_days"], SILENCE_ALERT_DAYS)
            rep = ops_check(None, db_size_threshold_bytes=bad)
            self.assertEqual(rep["db_size_threshold_bytes"], DB_SIZE_ALERT_BYTES)

    def test_bad_silence_threshold_still_alerts_at_default(self):
        db = self._new_db()
        CognitivePoULedger(db)
        now = 1_700_000_000.0
        _insert_row(db, now - 8 * 86400.0)
        rep = ops_check(db, now=now, silence_threshold_days="bad")
        self.assertTrue(any("silence" in a for a in rep["alerts"]), rep["alerts"])

    def test_directory_db_path_is_unreadable_not_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            rep = ops_check(tmp)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["write_success_rate"], 0.0)
        self.assertTrue(
            any("unreadable" in a for a in rep["alerts"]), rep["alerts"]
        )

    def test_wrong_schema_ledger_counts_zero_turns(self):
        db = self._new_db("wrong.db")
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute("CREATE TABLE pou_ledger (id INTEGER PRIMARY KEY)")
            conn.commit()
        gc.collect()
        rep = ops_check(db)
        self.assertEqual(rep["turns"], 0)
        self.assertIsNone(rep["last_timestamp"])
        self.assertIsNone(rep["ledger_silence_days"])
        self.assertEqual(rep["alerts"], [])

    def test_exact_threshold_boundaries_do_not_alert(self):
        db = self._new_db()
        CognitivePoULedger(db)
        now = 1_700_000_000.0
        _insert_row(db, now - 7 * 86400.0)  # silence exactly 7.0d, not > 7.0
        size = db.stat().st_size
        rep = ops_check(db, now=now, db_size_threshold_bytes=size)
        self.assertAlmostEqual(rep["ledger_silence_days"], 7.0, places=6)
        self.assertEqual(rep["alerts"], [])
        # One second past the silence threshold fires the alert.
        rep = ops_check(db, now=now + 1.0)
        self.assertTrue(any("silence" in a for a in rep["alerts"]), rep["alerts"])

    def test_empty_string_db_path_is_unreadable(self):
        rep = ops_check("")
        self.assertEqual(rep["turns"], 0)
        self.assertTrue(rep["alerts"])


if __name__ == "__main__":
    unittest.main()
