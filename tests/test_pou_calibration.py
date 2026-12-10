"""Tests for agent.pou_calibration.calibration_report (read-only).

Builds temp DBs via agent.tier3_cognitive_core.CognitivePoULedger;
direct SQL is used only to craft deterministic level/cause patterns
the live dynamics cannot produce (demotions can never exceed
promotions from level 1 since the floor is L1).
"""

import gc
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.pou_calibration import (
    BOT_PROFILE,
    HONEST_PROFILE,
    calibration_report,
    farming_profitability,
    simulate_turns_to_promotion,
)
from agent.tier3_cognitive_core import (
    AUTO_TURN_MAX_COMPLEXITY,
    ENERGY_SCALE,
    FARMING_GAIN_FACTOR,
    FARMING_TRIVIAL_COUNT,
    MIN_TURNS_FOR_PROMOTION,
    CognitivePoULedger,
    PoUInteractionMetrics,
)


def _good(complexity=0.8) -> PoUInteractionMetrics:
    return PoUInteractionMetrics(
        task_complexity=complexity,
        master_comprehension=0.95,
        soul_assimilation=0.9,
        execution_precision=1.0,
        master_satisfaction=0.8,
    )


def _bad() -> PoUInteractionMetrics:
    return PoUInteractionMetrics(
        task_complexity=0.7,
        master_comprehension=0.2,
        soul_assimilation=0.3,
        execution_precision=0.4,
        master_satisfaction=-1.0,
    )


def _weak() -> PoUInteractionMetrics:
    return PoUInteractionMetrics(
        task_complexity=0.03,
        master_comprehension=0.5,
        soul_assimilation=0.5,
        execution_precision=0.5,
        master_satisfaction=0.0,
    )


def _snapshot(db_path: Path):
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        try:
            rows = conn.execute(
                "SELECT energy_delta, current_level, hci, cause, timestamp "
                "FROM pou_ledger ORDER BY id"
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
        return rows


class TestPouCalibration(unittest.TestCase):
    def _new_db(self, name="cog.db"):
        # Repo convention (test_tier3_high_assurance): mkdtemp + rmtree
        # ignore_errors; gc.collect() first releases SQLite traceback
        # cycles that otherwise lock the file on Windows.
        tmp = tempfile.mkdtemp(prefix="pou_cal_")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(gc.collect)
        return Path(tmp) / name

    def test_empty_db(self):
        db = self._new_db()
        CognitivePoULedger(db)
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["recommendations"], [])

    def test_missing_table(self):
        db = self._new_db("bare.db")
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute("CREATE TABLE other (id INTEGER PRIMARY KEY)")
            conn.commit()
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["recommendations"], [])

    def test_missing_file(self):
        db = self._new_db("nope.db")
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["recommendations"], [])

    def test_small_db_collect_more_data(self):
        db = self._new_db()
        ledger = CognitivePoULedger(db)
        for i in range(5):
            ledger.record_turn(f"s{i}", _good(), cause=f"run {i}")
        before = _snapshot(db)
        rep = calibration_report(db)
        after = _snapshot(db)
        self.assertEqual(rep["turns"], 5)
        self.assertEqual(before, after)  # read-only: rows untouched
        recs = rep["recommendations"]
        self.assertIn("collect more data: 5/50 turns", recs)
        self.assertTrue(any(r.startswith("constants: ") for r in recs))
        for r in recs:
            r.encode("ascii")  # ASCII-only
        self.assertEqual(sum(rep["level_histogram"].values()), 5)
        self.assertGreaterEqual(rep["mean_hci"], 0.0)
        self.assertGreaterEqual(rep["days_span"], 0.0)

    def test_mean_nonpositive_rule(self):
        db = self._new_db()
        ledger = CognitivePoULedger(db)
        for i in range(25):
            ledger.record_turn(f"s{i}", _bad(), cause=f"bad {i}")
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 25)
        self.assertLessEqual(rep["mean_delta"], 0)
        self.assertIn(
            "energy mean non-positive: consider raising ENERGY_SCALE",
            rep["recommendations"],
        )

    def test_no_promotions_100_rule(self):
        db = self._new_db()
        ledger = CognitivePoULedger(db)
        for i in range(105):
            ledger.record_turn(f"s{i}", _weak(), cause=f"weak {i}")
        rep = calibration_report(db)
        self.assertGreaterEqual(rep["turns"], 100)
        self.assertEqual(rep["promotions"], 0)
        self.assertIn(
            "no promotions in 100+ turns: review T0/curve",
            rep["recommendations"],
        )

    def test_demotions_exceed_rule(self):
        db = self._new_db()
        CognitivePoULedger(db)  # ensures schema only
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            for i in range(35):
                lvl = 2 if i == 0 else 1  # one demotion, zero promotions
                conn.execute(
                    "INSERT INTO pou_ledger (timestamp, session_key, complexity,"
                    " comprehension, soul_assimilation, precision, satisfaction,"
                    " energy_delta, cumulative_energy, current_level,"
                    " state_hash, cause, hci)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (1700000000.0 + i, f"s{i}", 0.5, 0.5, 0.5, 0.5, 0.0,
                     10.0, 100.0 + i, lvl, "tier3-verified",
                     f"craft {i}", 0.5),
                )
            conn.commit()
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 35)
        self.assertEqual(rep["promotions"], 0)
        self.assertEqual(rep["demotions"], 1)
        self.assertIn(
            "demotions exceed promotions: check penalty kappa",
            rep["recommendations"],
        )

    def test_cause_marker_counts(self):
        db = self._new_db()
        CognitivePoULedger(db)
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            markers = [
                "run 0 | farming-guard x0.5 (30 trivial turns/h)",
                "run 1 | inactivity decay x0.50 (30.0d idle)",
                'run 2 | quest done: "Precision streak" +100E',
                "run 3 | farming-guard x0.5 (31 trivial turns/h)",
                "run 4",
            ]
            for i, cause in enumerate(markers):
                conn.execute(
                    "INSERT INTO pou_ledger (timestamp, session_key, complexity,"
                    " comprehension, soul_assimilation, precision, satisfaction,"
                    " energy_delta, cumulative_energy, current_level,"
                    " state_hash, cause, hci)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (1700000000.0 + i * 10, f"s{i}", 0.5, 0.8, 0.8, 0.9,
                     0.5, 50.0, 100.0 + i * 50, 1, "tier3-verified",
                     cause, 0.8),
                )
            conn.commit()
        rep = calibration_report(db)
        self.assertEqual(rep["farming_hits"], 2)
        self.assertEqual(rep["decay_hits"], 1)
        self.assertEqual(rep["quest_hits"], 1)
        self.assertIn("farming guard active (2 hits): healthy",
                      rep["recommendations"])
        self.assertAlmostEqual(rep["days_span"], 40.0 / 86400.0, places=9)

    def test_read_only_and_constants_intact(self):
        db = self._new_db()
        ledger = CognitivePoULedger(db)
        for i in range(3):
            ledger.record_turn(f"s{i}", _good(), cause=f"run {i}")
        before = _snapshot(db)
        calibration_report(db)
        self.assertEqual(_snapshot(db), before)
        self.assertEqual(ENERGY_SCALE, 100.0)  # never mutated
        rep = calibration_report(db)
        self.assertIn("ENERGY_SCALE=100.0", rep["recommendations"][-1])


class TestPouCalibrationSimulation(unittest.TestCase):
    """D2 lab helpers: energy-gate simulation + farming profitability."""

    def test_simulate_honest_turns_exact(self):
        import math

        sim = simulate_turns_to_promotion(0.0, 1)
        target = CognitivePoULedger.difficulty_target(2)
        expected_delta = CognitivePoULedger.calculate_energy_delta(_good(), 1)
        self.assertAlmostEqual(sim["per_turn_delta"], expected_delta, places=9)
        self.assertAlmostEqual(sim["energy_target_next_level"], target, places=9)
        self.assertEqual(
            sim["turns_to_energy_target"], math.ceil(target / expected_delta)
        )
        self.assertTrue(sim["reachable_within_max_turns"])
        self.assertTrue(sim["energy_gate_only"])
        self.assertEqual(
            sim["turns_lower_bound_with_history_gate"],
            max(sim["turns_to_energy_target"], MIN_TURNS_FOR_PROMOTION),
        )
        # Honest fixture is the _good() profile from this test module.
        self.assertEqual(sim["profile"]["task_complexity"], 0.8)

    def test_simulate_explicit_delta_and_partial_energy(self):
        sim = simulate_turns_to_promotion(1000.0, 1, per_turn_delta=100.0)
        target = CognitivePoULedger.difficulty_target(2)
        import math

        self.assertEqual(
            sim["turns_to_energy_target"],
            math.ceil((target - 1000.0) / 100.0),
        )

    def test_simulate_nonpositive_delta_unreachable(self):
        sim = simulate_turns_to_promotion(0.0, 1, per_turn_delta=0.0)
        self.assertIsNone(sim["turns_to_energy_target"])
        self.assertFalse(sim["reachable_within_max_turns"])
        self.assertIsNone(sim["turns_lower_bound_with_history_gate"])

    def test_simulate_already_at_target_zero_turns(self):
        target = CognitivePoULedger.difficulty_target(2)
        sim = simulate_turns_to_promotion(target, 1, per_turn_delta=10.0)
        self.assertEqual(sim["turns_to_energy_target"], 0)
        self.assertEqual(sim["energy_remaining"], 0.0)

    def test_farming_bot_unprofitable_under_defaults(self):
        farm = farming_profitability()
        # Bot profile is the capped neutral auto-turn profile.
        self.assertEqual(
            BOT_PROFILE["task_complexity"], float(AUTO_TURN_MAX_COMPLEXITY)
        )
        self.assertAlmostEqual(
            farm["bot_per_turn_after_guard"],
            farm["bot_per_turn_before_guard"] * float(FARMING_GAIN_FACTOR),
            places=9,
        )
        self.assertEqual(
            farm["bot_full_rate_turns_per_hour"], int(FARMING_TRIVIAL_COUNT)
        )
        self.assertEqual(farm["bot_throttled_turns_per_hour"], 60 - int(FARMING_TRIVIAL_COUNT))
        expected_bot_xp = (
            farm["bot_full_rate_turns_per_hour"] * farm["bot_per_turn_before_guard"]
            + farm["bot_throttled_turns_per_hour"] * farm["bot_per_turn_after_guard"]
        )
        self.assertAlmostEqual(farm["bot_xp_per_hour"], expected_bot_xp, places=9)
        self.assertAlmostEqual(
            farm["honest_xp_per_hour"], 20 * farm["honest_per_turn"], places=9
        )
        # The D2 claim: optimal trivial-turn bot earns < honest path.
        self.assertLess(farm["bot_over_honest_ratio"], 1.0)
        self.assertLess(farm["bot_over_honest_ratio"], 0.10)
        self.assertFalse(farm["bot_profitable"])
        self.assertGreater(
            farm["bot_turns_to_energy_target_guarded_rate"],
            farm["honest_turns_to_energy_target"],
        )
        self.assertEqual(ENERGY_SCALE, 100.0)  # constants never mutated

    def test_farming_no_throttle_under_count(self):
        farm = farming_profitability(bot_turns_per_hour=10, honest_turns_per_hour=20)
        self.assertEqual(farm["bot_throttled_turns_per_hour"], 0)
        self.assertAlmostEqual(
            farm["bot_xp_per_hour"], 10 * farm["bot_per_turn_before_guard"], places=9
        )

    def test_helpers_ascii_and_pure(self):
        sim = simulate_turns_to_promotion(0.0, 2)
        farm = farming_profitability()
        self.assertTrue(sim["note"].encode("ascii"))
        self.assertTrue(farm["note"].encode("ascii"))
        # Pure: repeated calls agree, profiles are copies not aliases.
        self.assertEqual(sim["per_turn_delta"], simulate_turns_to_promotion(0.0, 2)["per_turn_delta"])
        farm["honest_profile"]["task_complexity"] = -1.0
        self.assertEqual(HONEST_PROFILE["task_complexity"], 0.8)


class TestPouCalibrationDefensiveBranches(unittest.TestCase):
    def _new_db(self, name="cog.db"):
        tmp = tempfile.mkdtemp(prefix="pou_cal_")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(gc.collect)
        return Path(tmp) / name

    def _insert(self, db, ts, delta, lvl, hci, cause):
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute(
                "INSERT INTO pou_ledger (timestamp, session_key, complexity,"
                " comprehension, soul_assimilation, precision, satisfaction,"
                " energy_delta, cumulative_energy, current_level,"
                " state_hash, cause, hci)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ts, "s", 0.5, 0.5, 0.5, 0.5, 0.0, delta, 100.0, lvl,
                 "tier3-verified", cause, hci),
            )
            conn.commit()

    def test_none_db_path_returns_empty_report(self):
        rep = calibration_report(None)
        self.assertEqual(rep, {"turns": 0, "recommendations": []})

    def test_corrupt_db_file_returns_empty_report(self):
        db = self._new_db("corrupt.db")
        db.write_bytes(b"this is not a sqlite database at all")
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["recommendations"], [])

    def test_wrong_schema_ledger_returns_empty_report(self):
        db = self._new_db("wrong.db")
        with sqlite3.connect(str(db), timeout=30.0) as conn:
            conn.execute("CREATE TABLE pou_ledger (id INTEGER PRIMARY KEY)")
            conn.commit()
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 0)
        self.assertEqual(rep["recommendations"], [])

    def test_bad_typed_cells_coerce_and_skip(self):
        db = self._new_db()
        CognitivePoULedger(db)  # schema only
        # Non-numeric text stored verbatim in loosely-typed columns.
        self._insert(db, "bad-ts", "bad-delta", "bad-level", "bad-hci", None)
        self._insert(db, 1700000000.0, 10.0, 2, 0.5, "run ok")
        self._insert(db, None, "bad-delta", "bad-level", None, "")
        rep = calibration_report(db)
        self.assertEqual(rep["turns"], 3)
        # Both bad levels fall back to 1; good row stays level 2.
        self.assertEqual(rep["level_histogram"], {1: 2, 2: 1})
        # Bad deltas count as 0.0: (0 + 10 + 0) / 3.
        self.assertAlmostEqual(rep["mean_delta"], 10.0 / 3.0, places=12)
        # Only the one parseable hci counts; bad/None are skipped.
        self.assertAlmostEqual(rep["mean_hci"], 0.5, places=12)
        # Only one parseable timestamp: no span.
        self.assertEqual(rep["days_span"], 0.0)

    def test_simulate_profile_override_partial(self):
        sim = simulate_turns_to_promotion(
            0.0, 1, profile={"task_complexity": 0.5}
        )
        self.assertEqual(sim["profile"]["task_complexity"], 0.5)
        # Untouched honest defaults remain.
        self.assertEqual(sim["profile"]["master_comprehension"], 0.95)
        expected = CognitivePoULedger.calculate_energy_delta(
            PoUInteractionMetrics(
                task_complexity=0.5, master_comprehension=0.95,
                soul_assimilation=0.9, execution_precision=1.0,
                master_satisfaction=0.8,
            ),
            1,
        )
        self.assertAlmostEqual(sim["per_turn_delta"], float(expected), places=9)

    def test_farming_zero_and_negative_rates(self):
        for bot, honest in ((0, 0), (-5, -1)):
            farm = farming_profitability(
                bot_turns_per_hour=bot, honest_turns_per_hour=honest
            )
            self.assertEqual(farm["bot_xp_per_hour"], 0.0)
            self.assertEqual(farm["honest_xp_per_hour"], 0.0)
            self.assertIsNone(farm["bot_over_honest_ratio"])
            self.assertFalse(farm["bot_profitable"])


if __name__ == "__main__":
    unittest.main()
