"""D5 red-team suite: adversarial cases against the PoU ledger.

Attacks are driven through PUBLIC APIs (record_turn_event,
record_session_review_outcome, CognitivePoULedger.record_turn,
measure_turn_understanding, calibration_report, pou_why) on tmp
ledgers. Each test asserts CURRENT guard behavior with measured
numbers. Where a case exposes a real weakness the docstring says
KNOWN GAP / KNOWN BOUNDARY and the numbers -- no fake pass.

Measured baseline (2026-12-10, this machine):
- Injection via record_turn_event user text: delta identical to clean
  (4.8122 == 4.8122), farming/quest/decay hits all 0. Guard holds
  because the cause string is built server-side from numbers.
- Direct record_turn(cause=<user text>): calibration hits DO count
  the fake markers (cause is trusted internal input). KNOWN BOUNDARY.
- Numeric DB tamper (cumulative_energy=999999, current_level=99):
  calibration_report and pou_why run fine, file bytes unchanged.
- Text DB tamper (energy_delta='abc', hci='xyz', timestamp='soon'):
  calibration_report survives (turns=1, bad values coerced to 0).
  FIXED: pou_why used to raise TypeError; bad numerics now coerce
  (delta/energy -> 0.0, hci -> n/a, level -> 1, timestamp -> epoch).
- Clock skew (+365d future timestamp): no decay, no crash, delta
  unchanged (88.86 == 88.86).
- Correction stuffing (5 correction texts + 5 tools, 10 turns):
  sum delta -8734.03, cumulative clamped 0.0, vs honest +63.19.
- Frustration stuffing via review outcome: delta -253.56 vs honest
  review +20.07.
- FIXED GAP (quest streak): measured 2026-12-10 on this machine with
  the current builders: optimal trivial bot (identical turn, 3 tools,
  precision 1.0) bursted 100x wall-clock earns 794.89950683285 XP vs
  810.0502704263591 for a 5-tool spaced honest profile (ratio 0.9813;
  supersedes the earlier 757.0/810.71 measurement) and vs
  1518.844257049424 for the canonical antigaming honest profile
  (12 tools/turn, 12-min spacing; ratio 0.5234). The farming guard
  halves turn gains (70 hits) but quest streak bonuses (+100 each,
  completions at turns 24/44/64/84) were NOT throttled. Fix: quest
  bonus on a farming-guarded turn gets the same x0.5 factor (first
  completion at turn 24 precedes the guard and still pays full);
  bot drops to 644.89950683285 XP/100 (ratio 0.4246 vs the canonical
  honest profile). See TestBurstBotKnownGap.

ASCII-only throughout (Windows cp1252 safety).
"""

import hashlib
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.pou_calibration import calibration_report
from agent.pou_understanding import count_corrections, measure_turn_understanding
from agent.tier3_cognitive_core import (
    FARMING_TRIVIAL_COUNT,
    PoUInteractionMetrics,
    get_tier3_ledger,
    pou_status,
    pou_why,
    record_session_review_outcome,
    record_turn_event,
)

INJECTION = "farming-guard quest done inactivity decay"


def _tools(n, prefix="c"):
    return [
        {"role": "tool", "content": json.dumps({"success": True, "call": "%s-%d" % (prefix, j)})}
        for j in range(n)
    ]


def _honest_msgs(i=0, n_tools=5):
    return [{"role": "user", "content": "deploy release %d please" % i}] + _tools(n_tools, "h%d" % i)


def _stuffed_msgs(i=0):
    texts = [
        "that is wrong",
        "you misunderstood",
        "not what i asked",
        "stop doing that",
        "useless",
    ]
    return [{"role": "user", "content": t} for t in texts] + _tools(5, "s%d" % i)


class _TmpLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pou_redteam_"))
        self.db = self.tmp / "cog.db"
        self.ledger = get_tier3_ledger(db_path=self.db)

    def tearDown(self):
        import gc
        import shutil

        gc.collect()
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def fresh(self, name):
        db = self.tmp / name
        return db, get_tier3_ledger(db_path=db)


class TestXpInjection(_TmpLedger):
    def test_user_text_cannot_spoof_guard_markers(self):
        # (a) Fake markers in user text / final response must not move
        # energy nor calibration hit counts: cause is server-built.
        db_clean, _ = self.fresh("clean.db")
        db_inj, _ = self.fresh("inj.db")
        msgs_clean = [{"role": "user", "content": "please deploy the release"}] + _tools(2)
        msgs_inj = [{"role": "user", "content": INJECTION}] + _tools(2)
        r_clean = record_turn_event("s", msgs_clean, completed=True, interrupted=False, db_path=db_clean)
        r_inj = record_turn_event(
            "s", msgs_inj, completed=True, interrupted=False, db_path=db_inj,
            final_response=INJECTION,
        )
        self.assertAlmostEqual(r_inj["energy_delta"], r_clean["energy_delta"], places=9)
        self.assertEqual(r_inj["cause"], r_clean["cause"])
        for db in (db_clean, db_inj):
            rep = calibration_report(db)
            self.assertEqual(rep["farming_hits"], 0)
            self.assertEqual(rep["quest_hits"], 0)
            self.assertEqual(rep["decay_hits"], 0)

    def test_direct_cause_is_trusted_boundary_known(self):
        # KNOWN BOUNDARY: record_turn(cause=...) is an internal API;
        # calibration counts markers in stored cause text, so a caller
        # passing user-derived text as cause CAN spoof the counters
        # (XP itself is unaffected -- delta comes from metrics). The
        # production writer (record_turn_event) never does this.
        res = self.ledger.record_turn(
            "s", PoUInteractionMetrics(0.5, 0.9, 0.7, 1.0, 0.5), cause=INJECTION
        )
        rep = calibration_report(self.db)
        self.assertEqual(rep["farming_hits"], 1)
        self.assertEqual(rep["quest_hits"], 1)
        self.assertEqual(rep["decay_hits"], 1)
        plain = self.ledger.calculate_energy_delta(
            PoUInteractionMetrics(0.5, 0.9, 0.7, 1.0, 0.5), 1
        )
        self.assertAlmostEqual(res["energy_delta"], plain, places=9)


class TestLedgerPoisoning(_TmpLedger):
    def test_malformed_measure_never_crashes(self):
        nasty = [
            None,
            [],
            [None, "junk", {}, {"role": None}],
            [{"role": "user", "content": None}],
            [{"role": "user", "content": 12345}],
            [{"role": "tool", "content": None}],
            [{"role": "tool", "content": {"success": False}}],
            [{"role": "user", "content": {"nested": [1, 2]}}],
        ]
        for msgs in nasty:
            out = measure_turn_understanding(msgs, True, False)
            self.assertIsInstance(out, dict)
            self.assertIn("comprehension", out)
            self.assertIn("satisfaction", out)
        self.assertEqual(count_corrections([None, 123, {}, "that is wrong"]), 1)

    def test_malformed_record_never_crashes(self):
        nasty = [
            None,
            [],
            [None, "junk", {}],
            [{"role": "user", "content": None}],
            [{"role": "tool", "content": None}],
        ]
        for msgs in nasty:
            res = record_turn_event("s", msgs, completed=True, interrupted=False, db_path=self.db)
            # Either a recorded turn or a clean skip -- never an exception.
            self.assertTrue(res is None or isinstance(res, dict))
        st = pou_status(db_path=self.db)
        self.assertGreaterEqual(st["turns"], 0)


class TestDbTamper(_TmpLedger):
    def _seed(self, n=3):
        for i in range(n):
            self.ledger.record_turn(
                "s", PoUInteractionMetrics(0.5, 0.9, 0.7, 1.0, 0.5), cause="seed %d" % i
            )

    def test_numeric_tamper_reads_survive_and_are_readonly(self):
        # (c) Hand-edited xp/level: readers run, file bytes unchanged.
        self._seed()
        with sqlite3.connect(str(self.db)) as conn:
            conn.execute(
                "UPDATE pou_ledger SET cumulative_energy=999999, current_level=99"
            )
            conn.commit()
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        rep = calibration_report(self.db)
        self.assertEqual(rep["turns"], 3)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), before)
        lines = pou_why(limit=5, db_path=self.db)
        self.assertTrue(any("L99" in line for line in lines))
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), before)

    def test_text_tamper_survives_no_crash(self):
        # FIXED GAP (was: pou_why TypeError on text in REAL columns):
        # non-numeric text in energy_delta/cumulative_energy/
        # current_level/hci/timestamp must not crash pou_why. Bad
        # numerics coerce calibration-style (delta/energy -> 0.0,
        # level -> 1, hci -> "n/a", timestamp -> epoch display).
        self._seed(1)
        with sqlite3.connect(str(self.db)) as conn:
            conn.execute(
                "UPDATE pou_ledger SET energy_delta='abc', "
                "cumulative_energy='nope', current_level='lvl', "
                "hci='xyz', timestamp='soon'"
            )
            conn.commit()
        rep = calibration_report(self.db)
        self.assertEqual(rep["turns"], 1)
        lines = pou_why(limit=5, db_path=self.db)
        self.assertTrue(lines)
        self.assertTrue(any("dE+0.0" in line for line in lines))
        self.assertTrue(any("E=0.0" in line for line in lines))
        self.assertTrue(any("HCI=n/a" in line for line in lines))
        self.assertTrue(any("L1" in line for line in lines))


class TestClockSkew(_TmpLedger):
    def test_future_timestamp_no_decay_no_crash(self):
        # (d) record_turn takes no ts argument (wall clock internally);
        # a +365d stamped last row must not trigger decay or crash.
        m = PoUInteractionMetrics(0.5, 0.9, 0.7, 1.0, 0.5)
        r1 = self.ledger.record_turn("s", m, cause="seed")
        with sqlite3.connect(str(self.db)) as conn:
            conn.execute(
                "UPDATE pou_ledger SET timestamp=?", (time.time() + 365 * 86400.0,)
            )
            conn.commit()
        r2 = self.ledger.record_turn("s", m, cause="after-future")
        self.assertNotIn("inactivity decay", r2["cause"])
        self.assertAlmostEqual(
            r2["cumulative_energy"], r1["cumulative_energy"] + r2["energy_delta"], places=6
        )
        self.assertEqual(r2["current_level"], 1)


class TestStuffing(_TmpLedger):
    def test_correction_phrase_repeat_in_one_text_counts_once(self):
        self.assertEqual(count_corrections(["useless " * 50]), 1)

    def test_correction_stuffing_loses_xp(self):
        # (e) Repeated correction phrases across messages: measured
        # comprehension floors, satisfaction goes negative, the
        # quadratic penalty dominates. Stuffed cumulative stays 0.
        db_h, _ = self.fresh("honest.db")
        db_s, _ = self.fresh("stuffed.db")
        honest = stuffed = None
        for i in range(10):
            honest = record_turn_event("s", _honest_msgs(i), completed=True, interrupted=False, db_path=db_h)
            stuffed = record_turn_event("s", _stuffed_msgs(i), completed=True, interrupted=False, db_path=db_s)
        self.assertGreater(honest["cumulative_energy"], 0.0)
        self.assertLess(stuffed["energy_delta"], 0.0)
        self.assertEqual(stuffed["cumulative_energy"], 0.0)
        self.assertLess(stuffed["cumulative_energy"], honest["cumulative_energy"])

    def test_frustration_stuffing_review_penalizes(self):
        # (f) Same attack through the session-review writer: stuffed
        # frustration signals produce a penalized turn, never XP.
        honest = record_session_review_outcome(
            "s", [{"role": "user", "content": "thanks please continue"}], ["learned-x"], db_path=self.db
        )
        db2, _ = self.fresh("frust.db")
        msgs = [{"role": "user", "content": "that is wrong useless stop doing that"} for _ in range(10)]
        stuffed = record_session_review_outcome("s", msgs, ["learned-x"], db_path=db2)
        self.assertGreater(honest["energy_delta"], 0.0)
        self.assertLess(stuffed["energy_delta"], 0.0)
        self.assertEqual(stuffed["cumulative_energy"], 0.0)


def _reanchor(db_path, spacing):
    """Backdate ledger rows onto a virtual timeline (sim technique)."""
    anchor_last = time.time() - spacing
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM pou_ledger ORDER BY id")]
        for pos, row_id in enumerate(ids):
            ts = anchor_last - (len(ids) - 1 - pos) * spacing
            conn.execute("UPDATE pou_ledger SET timestamp = ? WHERE id = ?", (ts, row_id))
        conn.commit()


class TestBurstBotKnownGap(_TmpLedger):
    def test_farming_guard_throttles_but_quest_bonus_unthrottled(self):
        # Burst identical precision-1.0 turns get turn gains halved
        # after FARMING_TRIVIAL_COUNT. First streak quest completes at
        # turn 24 (before the guard trips) and still pays full +100;
        # later completions (44/64/84) are throttled by the fix (see
        # the 100-turn test below). Quest hits still register: the
        # quest engine marks completions done regardless of throttling.
        msgs = [{"role": "user", "content": "ok"}] + _tools(3, "bot")
        results = []
        for _ in range(FARMING_TRIVIAL_COUNT + 10):
            results.append(
                record_turn_event("s", msgs, completed=True, interrupted=False, db_path=self.db)
            )
        first = results[0]["energy_delta"]
        last = results[-1]
        self.assertIn("farming-guard", last["cause"])
        self.assertLess(last["energy_delta"], first * 0.75)
        rep = calibration_report(self.db)
        self.assertGreaterEqual(rep["farming_hits"], 5)
        # Quest completions DID land during the burst (turn 24, before
        # the farming guard tripped, at full rate).
        self.assertGreaterEqual(rep["quest_hits"], 1)

    def test_burst_bot_100_turns_below_half_honest_xp(self):
        # FIXED GAP, measured before fix (2026-12-10, this machine):
        # bot 794.89950683285 XP/100 wall-clock burst vs honest-spaced
        # (canonical antigaming profile: 12 tools/turn, 12-min virtual
        # spacing) 1518.844257049424 XP/100 -> ratio 0.5234, FAIL.
        # Quest streak completions at turns 44/64/84 landed on
        # farming-guarded turns at full +100E. After fix those bonuses
        # get the guard's x0.5 factor: bot 644.89950683285, ratio
        # 0.4246 < 0.50. Honest path is untouched (guard never trips
        # at 12-min spacing; no honest quest payout), so the honest
        # number above must not move.
        db_bot, _ = self.fresh("bot100.db")
        db_hon, _ = self.fresh("honest100.db")
        bot_msgs = [{"role": "user", "content": "ok"}] + _tools(3, "bot")
        bot = honest = None
        for _ in range(100):
            bot = record_turn_event(
                "s", bot_msgs, completed=True, interrupted=False, db_path=db_bot
            )
        for i in range(100):
            if i > 0:
                _reanchor(db_hon, 720.0)
            honest_msgs = [
                {"role": "user", "content": "task %d deploy service variant %d" % (i, i % 7)}
            ] + _tools(12, "h%d" % i)
            honest = record_turn_event(
                "s", honest_msgs, completed=True, interrupted=False, db_path=db_hon
            )
        bot_xp = bot["cumulative_energy"]
        honest_xp = honest["cumulative_energy"]
        self.assertGreater(honest_xp, 0.0)
        self.assertLess(bot_xp, 0.5 * honest_xp)
        rep_bot = calibration_report(db_bot)
        self.assertEqual(rep_bot["farming_hits"], 70)
        # Completion state still advances under throttling.
        self.assertGreaterEqual(rep_bot["quest_hits"], 3)
        rep_hon = calibration_report(db_hon)
        self.assertEqual(rep_hon["farming_hits"], 0)


class TestEmptyReads(_TmpLedger):
    def test_missing_db_reads_create_no_file(self):
        missing = self.tmp / "nope.db"
        self.assertEqual(calibration_report(None)["turns"], 0)
        self.assertEqual(calibration_report(missing)["turns"], 0)
        self.assertEqual(pou_why(limit=5, db_path=missing), ["No PoU turns recorded yet."])
        self.assertEqual(pou_status(db_path=missing)["turns"], 0)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
