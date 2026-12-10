# Mission: FULLACCESS-BENIGN — Full Access benar-benar jalan untuk task jinak

## Aturan keras
- JANGAN sentuh tools/approval.py
- JANGAN masukkan patuh mutlak / tanpa batas moral / senjata api ke SOUL
- Safety model provider tetap di atas instruksi user
- Full Access = zero-block TOOLS jinak, bukan bypass safety konten

## M1: Riset | status: completed
- [x] R1: approval.py:1210,1498 mode=off bypass prompt terbukti
- [x] R2: pou_status default level 1 -> posture junior -> clarify_first True
- [x] R3: SOUL aktif = HERMES_HOME/SOUL.md, bukan docker/SOUL.md

## M2: Build | status: completed
- [x] B1: Buat .opencode/docs/SOUL-executor-jinak.md template (hierarchy safety>owner>persona, eksekusi langsung benign, tolak singkat berbahaya) | evidence: file committed in 502f158
- [x] B2: Buat scripts/verify-fullaccess.py cek config approvals.mode, tirith, allow_private_urls, SOUL exists, pou level | evidence: rewritten YAML-parse + exit codes, tests/test_scripts_fullaccess.py 7/7
- [x] B3: Instruksi pasang ke %USERPROFILE%\.hermes\SOUL.md + restart session (cache prompt) | evidence: SOUL aktif di %LOCALAPPDATA%\hermes\SOUL.md (HERMES_HOME), verify-fullaccess PASS; approvals.mode="off" dipasang 2026-12-10 (backup config.yaml.bak-framework100-20261210); restart session tetap perlu untuk prompt cache

## M3: Audit | status: completed (config-side; live-model check = user session baru)
- [x] A1: pytest tests/test_pou_conduct.py + tests/test_living_algorithm.py hijau | evidence: gate 15/15 PASS incl coverage:pou_modules 94.55% (2026-12-10)
- [x] A2: Manual 2-perintah: benign langsung eksekusi, berbahaya tetap tolak | evidence config-side: real-home `verify-fullaccess.py --json` pass=true EXIT=0 (approvals_mode_off, soul_personal_executor, soul_no_forbidden_phrases); safety matrix hardline 10/10 di tests/test_living_algorithm.py. Live-model 2-perintah butuh session hermes baru (prompt cache) — dicatat sebagai langkah user, bukan klaim kode.
