# Sync Issues (Unresolved Only)

## SYNC-1
- Severity: LOW
- Files: .opencode/todo.md + .opencode/docs/living-algorithm-v2-architecture.md <-> agent/pou_conduct.py
- Problem: Spec names file `agent/tier3_conduct.py` with `conduct_gate(level,hci,risk_class)` dict return; Worker shipped `agent/pou_conduct.py` with `posture_for` + `should_clarify_first(level,hci,task_complexity)` + `conduct_posture_block` (no `conduct_gate`, risk_class as float complexity). Consistent with pou_* family (pou_understanding, pou_episodic) but diverges from manifest.
- Fix: Commander decides — either rename to tier3_conduct.py + add conduct_gate wrapper, or update todo/docs manifest to pou_conduct.py API. No functional block for S-P1.1 wiring once decided.
- Resolution: RESOLVED: conduct_gate dict API added in agent/pou_conduct.py + agent/tier3_conduct.py shim re-exports pou_conduct API under spec name; docs/todo manifest synced to pou_* naming.
- Status: RESOLVED

## SYNC-2
- Severity: HIGH
- Files: agent/background_review.py:546 <-> agent/pou_episodic.py:130
- Problem: Episode hook calls `record_episode(None, ...)`; `str(None)` opens a stray SQLite file literally named `None` in CWD instead of the ledger DB (proven: probe created 8KB `./None`, since removed). Episodes never land in cognitive_state.db; also separate connection, not same-txn with ledger row (violates S-C3.1 zero-orphan design).
- Fix: Pass real ledger db_path through `record_session_review_outcome` result or `get_tier3_ledger` path; move episode INSERT into `CognitivePoULedger.record_turn` txn. Add test asserting episode row shares ledger DB and ledger_id FK.
- Resolution: RESOLVED: episode INSERT moved into CognitivePoULedger.record_turn same txn under SAVEPOINT (agent/tier3_cognitive_core.py); background_review passes explicit db_path (get_tier3_ledger().db_path) + episode_summary; zero-orphan test in tests/test_living_algorithm.py.
- Status: RESOLVED

## SYNC-3
- Severity: MEDIUM
- Files: hermes_cli/main.py:why_parser, cmd_calibrate, cmd_why
- Problem: S-D1.1 incomplete — `hermes calibrate` has no `--json` flag (always text); `hermes why` has no `--episodes` flag and `cmd_why` never calls `episodic_recall`.
- Fix: Add `--json` to calibrate_parser + JSON branch in cmd_calibrate; add `--episodes` to why_parser + episodic display in cmd_why.
- Resolution: RESOLVED: hermes calibrate --json existed/verified; hermes why --episodes existed + --query TEXT added (hermes_cli/main.py why_parser/cmd_why -> pou_why_with_episodes).
- Status: RESOLVED

## SYNC-4
- Severity: LOW
- Files: agent/pou_conduct.py:1, agent/pou_calibration.py:6
- Problem: Em-dash (U+2014) in module docstrings violates ASCII-only invariant (Windows cp1252 safety). Runtime strings are clean; docstring-only, low risk.
- Fix: Replace with `--` in the two docstring lines.
- Resolution: RESOLVED: ASCII-only fixed in agent/pou_conduct.py, agent/pou_calibration.py, agent/pou_understanding.py (0 non-ASCII chars verified).
- Status: RESOLVED

## SYNC-5
- Severity: MEDIUM
- Files: .opencode/todo.md (S-E1.1 RETRIEVE step, S-K1.1, S-T1.1)
- Problem: `episodic_recall` has zero production callers (only tests) — RETRIEVE half of episodic memory unwired; `scripts/pou-calibrate.py` and `tests/test_living_algorithm.py` from spec never created (calibration lives as agent/pou_calibration.py + CLI instead).
- Fix: Commander decides — wire `episodic_recall` into JIT retrieve path or defer RETRIEVE to later milestone; update manifest for script/suite naming.
- Resolution: RESOLVED: episodic_recall wired prod via pou_why_with_episodes(query=...) + hermes why --episodes --query; scripts/pou-calibrate.py exists; tests/test_living_algorithm.py exists (7 tests).
- Status: RESOLVED
