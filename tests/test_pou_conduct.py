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


if __name__ == "__main__":
    unittest.main()
