# Project Context — hermes-agent-enhance (Tier-3 + Living Algorithm)

## Repo
- GitHub: `Sigit-AP/hermes-agent-enhance`, branch `main`, HEAD `8b36de0`
- Local: `C:\Build super app\hermes-agent-main` | Upstream base: Hermes Agent v0.15.1 | Python >=3.11

## Commits (ours, newest notable)
- `1a6d8fd` QUEST ENGINE | `41d0c83` living-v2 (understanding/conduct/calibration/episodic wired)
- `eddb269` (q-match/repeat, episode fix, why --episodes, calibrate --json, integration suite)
- `9b158ec` todo sync | `c5dfb2b` README flags | `8b36de0` PROMPT PACK (P00-master, P01-P10 dimensions, P99-certification, SCOREBOARD.md)

## Prompt pack (.opencode/prompts/)
- P00-master: sequential D1..D10, exit gates, honesty laws, commit-per-dimension
- P01 scale | P02 modeling/calibration | P03 understanding/recall | P04 explainability | P05 safety/red-team
- P06 anti-gaming | P07 process/CI | P08 ops/observability | P09 mastery metrics | P10 docs
- P99-certification: all dims >=95 + prod proof + tag release; SCOREBOARD.md = NOT STARTED

## Verified facts
- CommandCode: `.../provider/v1`, x-api-key, 69 models; safety matrix 10/10
- Measured (virtual): pointer-only 189x, realistic 28.3x; recall toy 1.00, scale 1.00
- Sim month: 167 turns L1 (gates hold); E2E promo proven; decay 60d → ×0.25
- Tests: 96 unittest + 10 pytest-restore green at last full run
- X-algo comparison: X ~88 industrial; ours ~58, wins only explainability/auditability
- 500x verdict: NOT achieved (needs provider cache + real cold-turn measure)

## Current Status
- Prompt pack delivered + pushed; user asked execution: work dimensions ONE BY ONE, each must reach score 100 before moving on; demands execution-directive prompt engineering per their planning
- Pending directive to deliver next: per-dimension execution prompt (research→measure→plan→build→audit→QA→score loop with no-advance-below-100 gate + escalation/retry protocol)

## Pending Tasks
- [ ] Deliver execution-directive prompt pack addition (dimension runner + gatekeeper + retry/escalation rules)
- [ ] Await user go to execute D1
- [ ] VPS production measurement / calibration-30d / embeddings / conduct wiring / evolution / dashboard (need prod data or approval)
- [ ] Known limitation: `bash -n install.sh` never run (Windows host)

## Framework-100 (D10 docs sync, 2026-12-10)
- HEAD: bfc19fc (dim(D1): SCORE 70 + Tuan-ordered advance) -- Framework-100 working changes NOT yet committed (git status shows modified/untracked pou_* + scripts + tests + .opencode docs). Commit pending Reviewer M6 verdict.
- Gate evidence (lab): scripts/verify-pou-gate.py 15/15 PASS per D7 worker report; pytest --collect-only 0 errors (27373/27430, M2); pou suites green. Independently re-verified by Reviewer at M6 (S6.1) -- not yet done.
- Docs delivered D10: docs/pou-runbook.md (all commands --help-verified), .opencode/prompts/SCOREBOARD.md rewritten (IMPLEMENTATION lab vs CERTIFICATION prod separated), SYNC-1..5 RESOLVED in .opencode/sync-issues.md, todo-framework100 M3/M5 checked (M6 left for Reviewer).
- Bench (honest lab): episodic P@3 0.2333, zero-overlap P@3 0.0 (scripts/pou-recall-bench.py); attacker sim bot/honest ratio 0.0924 (scripts/pou-attacker-sim.py).
- Remaining external prod gates (do NOT claim until measured):
  - D1 soak result on real-scale ledger (running/pending -- update SCOREBOARD after, no invented number)
  - 30-90d real turns on VPS/external host
  - Calibration constants fitted on prod ledger (sim exists, prod fit pending)
  - Real-home scripts/verify-fullaccess.py green (lab default home exits 1, fail-closed)
  - Recall quality on real paraphrase distribution (zero-overlap 0.0 is the known limit)

