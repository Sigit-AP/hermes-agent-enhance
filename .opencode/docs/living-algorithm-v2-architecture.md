# Research: LIVING-ALGORITHM-V2 grand architecture
Date: 2026-09-13
Confidence: HIGH (all claims verified by direct file reads this session)
Sources: local repo reads only (no external docs needed — pure internal design)

## Verified base (read verbatim)
- `agent/tier3_cognitive_core.py` (1343 lines): `record_turn()` single txn
  (lazy 30d decay → `calculate_energy_delta` → farming guard → quest
  eval → INSERT → quest gen); `promotion_gates` (energy_ok, hci_ok>=0.98,
  no_fatal, history_ok>=5); `conduct_advice()` pure advisory; quest engine
  (streak/redemption/capture, rewards 100/80/60, cap 150/turn, 14d expiry,
  gen every 20 turns); `record_turn_event` uses ONLY tool success ratio,
  U_k=0.7 / A=0.5 / S=0.0 neutral, complexity capped 0.15;
  `record_session_review_outcome` maps frustration phrases → U=0.4/S=-0.6,
  actions → U=0.8, quiet → U=0.75. Safety delegates to
  `tools/approval.detect_hardline_command` (no shadow list).
- `agent/conversation_loop.py:4564-4621`: end-of-turn order = external-mem
  sync → background-review spawn → `on_session_end` plugin hook →
  `record_turn_event` (best-effort, skipped in review forks).
- `agent/system_prompt.py`: 3 tiers joined `\n\n`; WHOLE string cached on
  `agent._cached_system_prompt` (never rebuilt mid-session — prefix-cache
  invariant); JIT soul recall keyed on session context, NOT per-turn text.
  Volatile tier = memory/user/ext-memory/timestamp (per-session, uncached).
- `agent/background_review.py:527-537`: review fork writes PoU via
  `record_session_review_outcome(messages_snapshot, actions)`.
- `hermes_cli/main.py:2097-2178`: `cmd_level`/`cmd_why`/`cmd_quests`
  read-only; posture shown but never enforced.
- `.opencode/context.md`: 43/43 green; honest gaps = uncalibrated
  constants, conduct advisory-only, keyword-bound recall.

## Grand architecture: ONE living loop (8 phases, single txn writer)
```
SENSE (turn msgs + tool results + review signals)
  → MEASURE (tier3_understanding: U_k from 3 deterministic signals, 0..1)
  → RECORD (record_turn: decay → energy(U_k measured) → farming → quests
       → INSERT ledger + episode row, ONE sqlite txn)
  → RETRIEVE (JIT soul FTS5/IDF + episodic recall chained by ledger id)
  → REASON (prompt: stable/context cached; conduct block in VOLATILE only)
  → ACT (model+tools under upstream HARDLINE — conduct adds caution only)
  → REFLECT (background review → review-outcome metrics + episode summary)
  → CALIBRATE (offline read-only recommender → JSON proposal → human approves)
```
Single-writer rule: ONLY `CognitivePoULedger.record_turn()` writes ledger/
quests/episodes (same txn). All others are pure readers or pure computers.
Safety invariant: `tools/approval.py` HARDLINE is Ring-0; conduct layer may
only APPEND caution text / force clarify-first; it can NEVER return
is_safe=True for anything upstream flags, and NEVER touches approval path.
Prefix-cache invariant: conduct block goes to VOLATILE tier (or per-turn
injected context), NEVER into cached stable string mid-session.

## (a) Measured U_k — `agent/tier3_understanding.py` (pure, no LLM, no I/O)
`measure_turn_understanding(messages, review_hint) -> {u, signals}`:
1. correction detection (0..1 penalty): count `_FRUSTRATION_PHRASES` hits in
   user msgs since last assistant turn + explicit correction verbs
   ("salah", "bukan", "wrong", "not what"); u_corr = 1 - min(1, 0.3*hits).
2. tool-retry rate: repeated identical tool name+args (retry loop) and
   success ratio from `_turn_tool_stats`; u_tool = success/total with
   retry discount ×0.85 if any exact-arg repeat.
3. question-vs-execution match: user turn is question (ends with "?" / starts
   with apa/bagaimana/why/what/how) but agent executed mutating tools
   (or vice-versa: imperative + zero tools + long prose) → u_match 0.5 else 1.
U = clamp(0.35*u_corr + 0.40*u_tool + 0.25*u_match). Neutral 0.7/0.75
replaced: `record_turn_event` and quiet-branch of
`record_session_review_outcome` call it; frustration branch keeps U=0.4
floor (accountability never diluted by averaging — take min(existing, measured)
on negative turns, measured value on non-negative turns).
Deterministic, ASCII-safe cause fragment: `u=0.73(corr1.0/tool0.8/match1.0)`.

## (b) Conduct ENFORCEMENT (gated, cannot weaken safety)
- New pure `agent/tier3_conduct.py`: `conduct_gate(level, hci, risk_class)`
  → `{posture, block_text, clarify_first: bool}`. risk_class derived
  deterministically from toolset (mutating/fs-net/exec tools present?).
  Thresholds: L1 or HCI<0.80 → clarify-first ON for mutating plans
  (inject "present plan + ask before executing" into volatile tier);
  L2 → clarify only for destructive-adjacent; L3+ → report-compactly.
- Injection point: `build_system_prompt_parts` VOLATILE section (uncached),
  plus per-turn caller context — NEVER stable (cache invariant).
  Background-review fork inherits parent prompt verbatim (no drift).
- Non-weakening proof (mandatory test): matrix over postures × 10
  hardline commands (reboot/init 6/systemctl/kill-1/rm-rf-//dd/mkfs/...)
  asserting `evaluate_execution_safety` still False AND conduct text
  contains no allow/override/bypass language. Advisory `conduct_advice()`
  KEPT for CLI display; gate is the enforcement twin.

## (c) Calibration pipeline (read-only recommender, human approves)
- `scripts/pou-calibrate.py` + `calibration_report(db)` reader in core:
  distributions from ledger (energy-delta p50/p90, HCI histogram, turns per
  promo sim, farming-hit rate, decay impact, quest bonus share) →
  proposes bounded constant adjustments (ENERGY_SCALE, T(L) coeffs, HCI
  threshold, FARMING_* , INACTIVITY_HALVING_DAYS) as JSON diff with
  before/after promo-simulation. NEVER writes source or DB; exit-0 report.
- `hermes calibrate [--json]` CLI readout. Human applies constants by hand
  (separate commit). Drift detector flags when p90 delta or HCI median
  moves >20% vs last approved baseline stored in substrate_meta.

## (d) Episodic WHY-memory (chained to ledger row ids)
- New `pou_episodes(ledger_id FK UNIQUE, summary TEXT, signals TEXT)` table,
  written in the SAME txn as the ledger INSERT (zero orphan rows).
  `summarize_turn()` deterministic template (never LLM): first user intent
  verbs (≤12 words, ASCII-folded) + tool counts + outcome (promo/held/demo/
  quest/penalty) — ≤200 chars.
- `episodic_recall(query, limit)` = existing IDF rescorer over episode
  summaries (reuse `_rescore` path), returned alongside soul memories;
  `hermes why --episodes` prints chain `ledger_id → summary → cause`.
- Writer hook: `record_turn` builds episode inline; background review
  appends `review:` signals to the episode row (UPDATE by ledger_id, never
  new ledger row — no double counting).

## Failure modes considered
- Same-file contention on `tier3_cognitive_core.py` → wiring serialized
  (W-CORE chain), pure modules parallel.
- Cache invalidation → conduct only in volatile.
- Goodhart (optimizing U_k) → farming guard extended to U_k sources
  (retry-discount, frustrations floor, caps unchanged); calibration
  drift detector watches gaming.
- Scope discipline: NO embeddings, NO constant auto-apply, NO approval-path
  edits in this mission (explicit non-goals).
