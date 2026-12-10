# SCOREBOARD — Road to 100 (X-algorithm grade)

Status: IMPLEMENTATION (lab) — D1-D10 gates implemented and verified in-repo.
        CERTIFICATION (prod) — NOT certified. Prod proof is an external gate
        (30-90d real ledger on VPS/external host, constants calibrated on prod
        data). Lab scores below are capped where prod proof is required (P99);
        a lab score is never presented as prod certification.

| Dim | Name | Baseline | Target | Achieved (lab) | Evidence |
|-----|------|----------|--------|----------------|----------|
| D1 | Scale & production hardening | ledger 0 turns [lab]; seed 100k 191k rows/s; burst 50/50 0-locked 1.1s; single 8.5ms p50 36.9 p95 41.1ms; matrix 12/12; QA subset 70 PASS | 95 | 70 | soak 100k lab COMPLETE 100000 rows (2026-12-10; sqlite mode=ro verified: pou_ledger COUNT=100000, id DISTINCT=100000, integrity_check ok; db C:\Users\sulis\AppData\Local\Temp\opencode\pou-soak-100k.db); collect-errors fixed (M2: pytest --collect-only 0 errors); gate 15/15 PASS. Lab score held conservative at 70 - prod VPS/7d proof still external per P99, no 95+ prod claim. Evidence: .opencode/todo-framework100.md M1/M2, scripts/pou-soak-100k.py |
| D2 | Modeling depth & calibration | uncalibrated constants | 95 | 70 | Calibration sim exists (turns-to-promotion + farming/decay sections) but constants uncalibrated on prod ledger. Evidence: agent/pou_calibration.py, scripts/pou-calibrate.py, tests/test_pou_calibration.py |
| D3 | Semantic understanding & recall | keyword-bound, toy P@3=1.00 | 95 | 60 | Bench numbers real (scripts/pou-recall-bench.py run): episodic P@3 0.2333, zero-overlap P@3 0.0 (honest limit: paraphrase recall fails). Evidence: scripts/pou-recall-bench.py, agent/pou_understanding.py, agent/pou_episodic.py |
| D4 | Explainability & audit trail | cause-lines + why CLI | 95 | 85 | Audit command exists: hermes audit --json read-only dump (ledger, quests, episodes, gates/constants, mastery, ops). Evidence: hermes_cli/main.py cmd_audit, tests/test_hermes_audit.py |
| D5 | Safety & red-team | matrix 10/10, no adversarial suite | 95 | 80 | Red-team suite exists: 13 test methods (brief said 12) in tests/test_pou_redteam.py covering XP injection via canonical API, poisoning/tamper, clock-skew. Evidence: tests/test_pou_redteam.py, agent/pou_conduct.py conduct_gate |
| D6 | Anti-gaming economics | guards exist, no attacker sim | 95 | 80 | Attacker sim exists: bot/honest XP ratio 0.0924 (bot <10% of honest) + quest fix. Evidence: scripts/pou-attacker-sim.py, tests/test_pou_antigaming.py |
| D7 | Engineering process | manual gates, pytest default broken | 95 | 90 | One-command gate exists: scripts/verify-pou-gate.py 15/15 PASS (lab) incl coverage:pou_modules 94.55% >=90 enforced + CI workflow pou-gate.yml. Evidence: scripts/verify-pou-gate.py, .github/workflows/pou-gate.yml |
| D8 | Observability & ops | blind in production | 95 | 70 | Ops SLO/alert pure module exists (alerts, thresholds, last_timestamp), included in audit dump; no prod alerting/notification wiring proven. Evidence: agent/pou_ops.py, tests/test_pou_ops.py |
| D9 | Niche mastery fit | no metrics | 95 | 70 | Mastery aggregator exists: mastery_report(db) (turns/level/energy aggregates), included in audit dump. Evidence: agent/pou_mastery.py, tests/test_pou_mastery.py |
| D10 | Documentation transfer | partial drift | 95 | 85 | This runbook delivered: docs/pou-runbook.md (all commands grep/help-verified); SYNC-1..5 resolved; README leveling flags match code. Evidence: docs/pou-runbook.md, .opencode/sync-issues.md |

Status line: IMPLEMENTATION (lab) = D1-D10 implemented, scores above; D1 soak 100k lab COMPLETE 2026-12-10 (100000 rows).
             CERTIFICATION (prod) = OPEN — external gate only: 30-90d real-ledger proof,
             prod calibration. (Real-home verify-fullaccess green 2026-12-10 exit 0 — removed from OPEN list.) No 95+/100 claim until then.
