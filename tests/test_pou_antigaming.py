"""D6 anti-gaming regression gate (scripts/pou-attacker-sim.py).

- Direct run (imported sim functions, N=300, seed=42): bot/honest
  XP ratio < 0.10, honest XP pinned to the measured baseline so any
  honest-path economics drift fails loudly.
- Subprocess run (--json --n 300, tmp db dir): exit 0, same gate.

Measured baseline (2026-12-10, seed=42, N=300):
  honest XP = 4556.532771148275 (12-20 successful tools/turn, cx cap
  0.15, no throttle at 12-virtual-minute spacing, no quest payout)
  bot XP    = 421.0369916562981 (identical no-tool turn, farming
  guard x0.5 from turn 31: 270 hits)
  ratio     = 0.09240293284452646
  stuffer XP = 0.0 (cumulative clamped; sum_delta -261920.9)

The pin is exact because every honest turn is arithmetically
identical (comprehension 0.85, precision 1.0, complexity capped at
0.15): 300 * 15.18844... Tolerance 1e-6 relative.

ASCII-only.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SIM_PATH = PROJECT_ROOT / "scripts" / "pou-attacker-sim.py"

HONEST_XP_PIN = 4556.532771148275
BOT_XP_PIN = 421.0369916562981


def _load_sim():
    spec = importlib.util.spec_from_file_location("pou_attacker_sim", SIM_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestAntiGamingSim(unittest.TestCase):
    def test_direct_sim_ratio_and_honest_pin(self):
        sim = _load_sim()
        with tempfile.TemporaryDirectory(prefix="pou_antigaming_", ignore_cleanup_errors=True) as td:
            base = Path(td)
            honest = sim.run_scenario("honest", n=300, seed=42, db_path=base / "honest.db")
            bot = sim.run_scenario("bot", n=300, seed=42, db_path=base / "bot.db")
        self.assertEqual(honest["turns"], 300)
        self.assertEqual(bot["turns"], 300)
        # Honest path unchanged vs pinned baseline (relative 1e-6).
        self.assertAlmostEqual(honest["xp"], HONEST_XP_PIN, delta=HONEST_XP_PIN * 1e-6)
        self.assertAlmostEqual(bot["xp"], BOT_XP_PIN, delta=BOT_XP_PIN * 1e-6)
        self.assertGreater(honest["xp"], bot["xp"])
        self.assertLess(bot["xp"] / honest["xp"], 0.10)
        self.assertEqual(bot["guards_hit"]["farming_guard"], 270)
        self.assertEqual(honest["guards_hit"]["farming_guard"], 0)

    def test_subprocess_sim_json_gate(self):
        with tempfile.TemporaryDirectory(prefix="pou_antigaming_sub_", ignore_cleanup_errors=True) as td:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SIM_PATH),
                    "--json",
                    "--n",
                    "300",
                    "--db-dir",
                    td,
                ],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                timeout=300,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        out = json.loads(proc.stdout)
        self.assertLess(out["ratio_bot_honest"], 0.10)
        self.assertTrue(out["gate_pass"])
        self.assertGreater(out["honest"]["xp"], out["bot"]["xp"])
        self.assertAlmostEqual(
            out["honest"]["xp"], HONEST_XP_PIN, delta=HONEST_XP_PIN * 1e-6
        )
        self.assertEqual(out["stuffer"]["xp"], 0.0)
        self.assertEqual(out["guards_hit"]["bot"]["farming_guard"], 270)


if __name__ == "__main__":
    unittest.main()
