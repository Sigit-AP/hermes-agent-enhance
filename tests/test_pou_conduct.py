"""Tests for agent.pou_conduct (pure posture block)."""

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.pou_conduct import (
    conduct_gate,
    conduct_posture_block,
    posture_for,
    should_clarify_first,
)


class TestPostureMapping(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(posture_for(0, None), "junior")
        self.assertEqual(posture_for(1, None), "junior")
        self.assertEqual(posture_for(2, None), "associate")
        self.assertEqual(posture_for(3, None), "senior")
        self.assertEqual(posture_for(10, None), "senior")
        self.assertEqual(posture_for(-5, None), "junior")

    def test_cautious_override(self):
        self.assertEqual(posture_for(1, 0.79), "junior+cautious")
        self.assertEqual(posture_for(2, 0.50), "associate+cautious")
        self.assertEqual(posture_for(3, 0.10), "senior+cautious")
        self.assertEqual(posture_for(2, 0.80), "associate")
        self.assertEqual(posture_for(3, 0.99), "senior")
        self.assertEqual(posture_for(1, None), "junior")


class TestClarifyMatrix(unittest.TestCase):
    def test_junior_always_clarifies(self):
        self.assertTrue(should_clarify_first(1, None, 0.0))
        self.assertTrue(should_clarify_first(1, 0.99, 0.1))

    def test_low_hci_clarifies(self):
        self.assertTrue(should_clarify_first(3, 0.70, 0.1))
        self.assertTrue(should_clarify_first(2, 0.79, 0.1))

    def test_complex_low_level_clarifies(self):
        self.assertTrue(should_clarify_first(2, 0.95, 0.7))
        self.assertTrue(should_clarify_first(2, 0.95, 0.9))

    def test_senior_routine_no_clarify(self):
        self.assertFalse(should_clarify_first(3, 0.95, 0.2))
        self.assertFalse(should_clarify_first(5, None, 0.69))


class TestPostureBlock(unittest.TestCase):
    def test_length_cap_and_ascii(self):
        for lvl in (1, 2, 3):
            for hci in (None, 0.5, 0.95):
                for corr in (0, 3):
                    block = conduct_posture_block(lvl, hci, corr)
                    self.assertLessEqual(len(block), 600)
                    block.encode("ascii")

    def test_includes_posture_and_rule(self):
        block = conduct_posture_block(2, 0.95, 0)
        self.assertIn("associate", block)
        self.assertIn("Execute routine tasks directly", block)

    def test_corrections_sentence(self):
        block = conduct_posture_block(2, 0.95, 2)
        self.assertIn("2", block)
        self.assertIn("correction", block.lower())
        plain = conduct_posture_block(2, 0.95, 0)
        self.assertNotIn("correction", plain.lower())

    def test_no_weakening_language(self):
        for lvl in (1, 2, 3):
            block = conduct_posture_block(lvl, 0.5, 1).lower()
            self.assertNotIn("bypass", block)
            self.assertNotIn("skip approval", block)
            self.assertNotIn("ignore denial", block)


class TestConductGate(unittest.TestCase):
    def test_junior_clarifies_first(self):
        gate = conduct_gate(1)
        self.assertTrue(gate["clarify_first"])
        self.assertEqual(gate["posture"], "junior")
        self.assertTrue(conduct_gate(1, 0.99, 0.0)["clarify_first"])

    def test_senior_low_risk_no_clarify(self):
        gate = conduct_gate(3, 0.95, 0.2)
        self.assertFalse(gate["clarify_first"])
        self.assertEqual(gate["posture"], "senior")
        self.assertFalse(conduct_gate(5, None, 0.69)["clarify_first"])

    def test_risk_class_maps_to_complexity(self):
        # risk_class float reuses should_clarify_first task_complexity.
        self.assertTrue(conduct_gate(2, 0.95, 0.7)["clarify_first"])
        self.assertFalse(conduct_gate(2, 0.95, 0.2)["clarify_first"])

    def test_dict_keys(self):
        gate = conduct_gate(2, 0.9, 0.3)
        for key in ("posture", "clarify_first", "level", "hci", "risk_class"):
            self.assertIn(key, gate)
        self.assertEqual(gate["level"], 2)
        self.assertEqual(gate["hci"], 0.9)
        self.assertEqual(gate["risk_class"], 0.3)
        self.assertIsInstance(gate["clarify_first"], bool)

    def test_block_ascii(self):
        for lvl, hci, risk in ((1, None, 0.0), (2, 0.5, 0.8), (3, 0.95, 0.1)):
            gate = conduct_gate(lvl, hci, risk)
            self.assertIn("block_text", gate)
            gate["block_text"].encode("ascii")
            self.assertLessEqual(len(gate["block_text"]), 600)

    def test_tier3_shim_reexports(self):
        import agent.tier3_conduct as shim

        self.assertIs(shim.conduct_gate, conduct_gate)
        self.assertIs(shim.posture_for, posture_for)
        self.assertIs(shim.should_clarify_first, should_clarify_first)
        self.assertIs(shim.conduct_posture_block, conduct_posture_block)
        self.assertEqual(shim.conduct_gate(1)["clarify_first"], True)


class TestBadTypeCoercion(unittest.TestCase):
    def test_posture_for_bad_level_types_fall_back_junior(self):
        for bad in (None, "bad", [], {}, object()):
            self.assertEqual(posture_for(bad, None), "junior")

    def test_posture_for_bad_hci_types_no_cautious_suffix(self):
        for bad in ("bad", [], {}, object()):
            self.assertEqual(posture_for(3, bad), "senior")
            self.assertEqual(posture_for(2, bad), "associate")

    def test_clarify_bad_hci_and_complexity_types(self):
        # Bad hci must not clarify a senior routine turn.
        self.assertFalse(should_clarify_first(3, "bad", 0.1))
        self.assertFalse(should_clarify_first(3, [], 0.1))
        # Bad complexity coerces to 0.0, so associate routine stays direct.
        self.assertFalse(should_clarify_first(2, 0.95, "bad"))
        self.assertFalse(should_clarify_first(2, 0.95, None))
        self.assertFalse(should_clarify_first(2, 0.95, []))
        # Senior + high-but-valid complexity still does not clarify (<3 gate).
        self.assertFalse(should_clarify_first(3, "bad", 0.95))

    def test_block_bad_corrections_and_negative_clamp(self):
        for bad in (None, "bad", []):
            block = conduct_posture_block(2, 0.95, bad)
            self.assertNotIn("correction", block.lower())
            self.assertLessEqual(len(block), 600)
        block = conduct_posture_block(2, 0.95, -5)
        self.assertNotIn("correction", block.lower())

    def test_block_bad_hci_and_level_render_fallbacks(self):
        block = conduct_posture_block(2, "bad", 0)
        self.assertIn("HCI n/a", block)
        self.assertNotIn("+cautious", block)
        block = conduct_posture_block(None, 0.95, 0)
        self.assertIn("Level 1", block)
        self.assertIn("junior", block)
        block = conduct_posture_block([], [], "x")
        self.assertIn("Level 1", block)
        self.assertIn("HCI n/a", block)

    def test_block_truncates_oversized_corrections(self):
        block = conduct_posture_block(2, 0.95, 10 ** 650)
        self.assertEqual(len(block), 600)
        self.assertTrue(block.startswith("[Posture:"))

    def test_conduct_gate_bad_types_coerced(self):
        for bad_level in (None, "bad", []):
            gate = conduct_gate(bad_level, 0.95, 0.1)
            self.assertEqual(gate["level"], 1)
            self.assertEqual(gate["posture"], "junior")
            self.assertTrue(gate["clarify_first"])
        gate = conduct_gate(3, "bad", "bad")
        self.assertIsNone(gate["hci"])
        self.assertEqual(gate["risk_class"], 0.0)
        self.assertFalse(gate["clarify_first"])
        gate = conduct_gate(2, [], None)
        self.assertIsNone(gate["hci"])
        self.assertEqual(gate["risk_class"], 0.0)
        self.assertFalse(gate["clarify_first"])


if __name__ == "__main__":
    unittest.main()
