"""Spec-name compatibility shim for the PoU conduct gate.

The living-algorithm-v2 architecture spec (section b) names this module
``agent/tier3_conduct.py`` with ``conduct_gate(level, hci, risk_class)``.
The implementation ships as ``agent/pou_conduct.py`` alongside the other
``pou_*`` modules (pou_understanding, pou_episodic, pou_calibration);
it was not renamed, to avoid breaking existing pou_* imports. This shim
re-exports the pou_conduct API under the spec name so either import path
works. ``agent.pou_conduct`` does not import this module, so there is
no circular import. Pure re-export only: no I/O, no behavior change.
"""

from __future__ import annotations

from agent.pou_conduct import *  # noqa: F401,F403
from agent.pou_conduct import (
    conduct_gate,
    conduct_posture_block,
    posture_for,
    should_clarify_first,
)

__all__ = [
    "posture_for",
    "should_clarify_first",
    "conduct_posture_block",
    "conduct_gate",
]
