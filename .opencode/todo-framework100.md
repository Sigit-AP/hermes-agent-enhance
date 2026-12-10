# Mission: FRAMEWORK-100 — implementasi framework skill (PCO + P00-P10/R01-R03 + Living-Algorithm) ke hermes-agent-main, stabil+optimal, anti-slop

## Aturan main (R02 anti-curang, dari framework sendiri)
- Angka tanpa output tempelan = GAGAL. Test dilemahkan = GAGAL. Klaim 100 tanpa bukti = GAGAL.
- JANGAN sentuh tools/approval.py. Conduct hanya tambah caution (volatile tier).
- Lab cap: bukti prod 30-90d (VPS/external) = external gate, dicatat apa adanya, TIDAK dipalsukan.
- Verdict 100 in-session = semua gate implementasi dalam codebase hijau terverifikasi Reviewer independen.
- Baseline-before-change: pou suites 52 unittest OK (2026-12-10, commander run); pytest default RED (SIGALRM win32).

## M1 Audit (selesai) | status: completed
- [x] S1.1 SYNC-1 OPEN, SYNC-2 PARTIAL (None fixed, same-txn belum), SYNC-3 FIXED, SYNC-4 OPEN (emdash), SYNC-5 PARTIAL (recall 0 prod caller)
- [x] S1.2 pytest RED win32 --timeout-method=signal; 12 collect-err reproduced (9 acp missing, 1 _curses, 1 mcp_tool, 1 which/rg)
- [x] S1.3 D1=70 lab; D2-D10 gaps mapped (sim absent, mastery absent, SLO absent, audit absent, gate absent, embeddings absent)

## M2 Test-infra stabil (pytest win32 + 12 collect-err) | agent:Worker | status: completed
- [x] S2.1 pyproject pytest timeout-method thread (cross-platform) + komentar alasan; scripts/run_tests_parallel konsisten (no timeout-method/signal refs; only platform-guarded SIGKILL pgid handling)
- [x] S2.2 tests/acp (7) + tests/acp_adapter (2): importorskip("acp") bila extra absent
- [x] S2.3 _curses guard; mcp_tool fallback binding CreateMessageResultWithTools (+sampling siblings); test_search_hidden_dirs shutil.which+skip
- [x] S2.4 Bukti: pytest --collect-only exit 0 (27373/27430 collected, 0 errors, 50.75s) + pou suites via pytest default hijau (58 passed in 8.13s)

## M3 SYNC-1/4/5-txn inti | agent:Worker | status: completed
- [x] S3.1 pou_conduct: ASCII-only + conduct_gate() dict API (spec docs) + agent/tier3_conduct.py shim re-export; pou_calibration ASCII
- [x] S3.2 SYNC-2 same-txn: episode INSERT di dalam CognitivePoULedger.record_turn txn yg sama (zero-orphan); background_review pass db_path eksplisit + episode summary
- [x] S3.3 SYNC-5: episodic_recall wired prod (pou_why_with_episodes query + hermes why --episodes --query)
- [x] S3.4 Manifest docs/todo disinkron pou_* naming; test baru conduct_gate + same-txn FK assert

## M4 Scripts anti-slop | agent:Worker | status: completed
- [x] S4.1 verify-fullaccess.py: parse YAML beneran (yaml.safe_load, exit 2 bila pyyaml absen), exit 1 bila FAIL, --json, --home override, tetap read-only | evidence: tests/test_scripts_fullaccess.py 7/7 OK (unittest+pytest); real home --json exit 1 (approvals.mode absent, jujur)
- [x] S4.2 pou-soak-100k.py: guard unlink (--force-overwrite, exit 2), mkdir parent, attempts aktual, --n, --json beneran (default human); uji smoke N kecil di tmp | evidence: soak smoke n=20 + refusal test hijau di suite yg sama

## M5 Dimensi lab-gates D2-D9 | agent:Worker | status: completed
- [x] S5.1 D6 attacker sim (scripts/pou-attacker-sim.py + test): bot XP/hr <10% honest, honest path unchanged
- [x] S5.2 D5 red-team suite (poisoning, tamper, clock-skew, XP injection via canonical API)
- [x] S5.3 D9 pou_mastery.py aggregator + test; D8 pou_ops SLO/alert pure + pou-measure --json extend + test
- [x] S5.4 D3 recall bench 200/50 incl zero-overlap (angka jujur) ; D2 turns-to-promotion sim + scripts/pou-calibrate.py wrapper
- [x] S5.5 D4 hermes audit --json read-only dump; D7 scripts/verify-pou-gate.py one-command + workflow pou-gate.yml

## M6 Verdict 100 | agent:Reviewer | depends:M2,M3,M4,M5
- [x] S6.1 Full verification independen: pou suites + new suites + collect-only 0 err + gate script exit 0 + py_compile (LSP tool unavailable in Reviewer session, disclosed) | evidence: verify-pou-gate 14/14 PASS exit 0; pytest --collect-only 27417/27474 exit 0 0 errors; approval.py diff empty. Exception: tier3_cognitive_core.py 79 pre-existing non-ASCII bytes (HEAD-identical, outside gate ASCII scope) — see verdict.
- [x] S6.2 SCOREBOARD update skor per-dim jujur + sync-issues cleared/resolved + context update | evidence: soak 100k lab COMPLETE 2026-12-10 (sqlite mode=ro: pou_ledger COUNT=100000, id DISTINCT=100000, integrity_check ok; db C:\Users\sulis\AppData\Local\Temp\opencode\pou-soak-100k.db); gate 15/15 PASS exit 0; D1 lab held 70 (prod VPS/7d still external per P99). See .opencode/prompts/SCOREBOARD.md D1 + .opencode/docs/framework100-verdict.md addendum 2026-12-10.
- [x] S6.3 Verdict tertulis: IMPLEMENTATION (lab) PASS-WITH-EXCEPTION / prod-proof external gates listed; tanpa itu klaim dibatalkan | evidence: .opencode/docs/framework100-verdict.md (per-gate PASS/FAIL table, lab scores, 7 prod certification gates remaining). Klaim 100 bersih DIBATALKAN krn ASCII-core exception.

<!-- D10 sync (2026-12-10): M3 verified conduct_gate+shim/SAVEPOINT same-txn/why --episodes --query; M5 verified attacker-sim/redteam/mastery+ops/recall-bench/audit+gate+workflow. Evidence in .opencode/prompts/SCOREBOARD.md + docs/pou-runbook.md. M6 left for Reviewer. -->
<!-- M6 Reviewer (2026-12-10): independent re-run — gate 14/14 exit0, collect-only 0 err exit0, approval.py untouched, SYNC-1/2/5+audit verified in code, fullaccess honest exit1, soak 25254/100k STILL RUNNING (D1 stays 70, S6.2 left open), ASCII tier3_cognitive_core 79B pre-existing FAIL (gate scope PASS). Verdict: .opencode/docs/framework100-verdict.md. -->
<!-- M6 close-out (2026-12-10): ASCII tier3_cognitive_core CLEARED (0 non-ASCII, gate includes core, 15/15 PASS exit0 commander+reviewer); soak 100k lab COMPLETE verified sqlite mode=ro pou_ledger=100000 integrity ok (tracker stdout lost at 20m timeout, rows exact); S6.2 [x]; D1 lab stays 70 (prod VPS external P99); IMPLEMENTATION (lab) PASS, CERTIFICATION (prod) still OPEN. -->
