# PoU Runbook — Proof-of-Understanding leveling system

Local-first mastery ledger at `~/.hermes/cognitive_state.db` (override root with
`HERMES_HOME`). All `hermes ...` commands below are read-only unless stated.
Flag names verified against `hermes_cli/main.py` (`python -m hermes_cli.main <cmd> --help`).

> Honest scope: this runbook proves commands work locally (lab). Production proof
> (30-90 days on a real VPS/ledger, calibrated constants on real data) is an
> external gate — see "Production-proof gate" at the end. Lab pass is not prod proof.

## 1. Install / first setup

```bash
hermes setup            # interactive wizard (model|tts|terminal|gateway|tools|agent)
hermes setup --quick    # only prompt for missing/unset items on existing installs
python -m hermes_cli.main setup --help   # verify flags on this build
```

Optional sections: `hermes setup model|tts|terminal|gateway|tools|agent`,
`--non-interactive`, `--reset`, `--reconfigure`, `--portal`.

## 2. First turns, then read level / evidence / quests

Record a few real turns in a normal `hermes` session first (the ledger only
moves on recorded turns), then:

```bash
hermes level                              # level, energy, progress bar, blocking gates, posture
hermes why -n 10                          # evidence trail: every delta traces to its cause
hermes why --episodes                     # trail + linked episodic turn summaries
hermes why --episodes --query "deploy"    # trail + episodes recall matching TEXT
hermes quests                             # active missions + completion history
```

Verified flags: `level --export FILE | --import FILE`;
`why -n/--limit 1-50 --episodes --query TEXT` (query applies with `--episodes`);
`quests` takes no options. Quests generate automatically every 20 recorded turns.

## 3. Calibration (read-only)

```bash
hermes calibrate --json                   # machine-readable ledger analytics + recommendations
python scripts/pou-calibrate.py           # JSON report incl. D2 simulation (default output is JSON)
python scripts/pou-calibrate.py --db-path ~/.hermes/cognitive_state.db --level 1
```

Note: `scripts/pou-calibrate.py` has no `--json` flag — it always prints JSON.
Its real options are `--db-path` and `--level`. Calibration never writes the DB
or source; a human applies any constant change in a separate commit.

## 4. Audit dump (read-only, third-party review)

```bash
hermes audit --json                       # ledger, quests, episodes, gates/constants, mastery, ops
hermes audit --json --db ~/.hermes/cognitive_state.db -n 50
hermes audit                              # short human summary, then use --json for the dump
```

Verified flags: `audit --json --db PATH -n/--limit 1-200` (default limit 20).

## 5. One-command verification gate

```bash
python scripts/verify-pou-gate.py         # py_compile + PoU unittest suites + ASCII scan
python scripts/verify-pou-gate.py --json  # machine-readable summary only
python scripts/verify-pou-gate.py --collect --timeout 600
```

Exit: `0` all steps pass, `1` any step fails. CI mirror: `.github/workflows/pou-gate.yml`
runs the same script on push/PR to `main`. Last lab result recorded by D10:
15/15 steps PASS (see `.opencode/prompts/SCOREBOARD.md` D7).

## 6. Backup / restore — two distinct mechanisms (do not confuse them)

PoU ledger only (JSON export/import, merge semantics):

```bash
hermes level --export pou-backup.json     # export ledger + substrate + meta
hermes level --import pou-backup.json     # merge a previous export into the local ledger
```

Whole Hermes home (zip of config/skills/sessions/data, excludes codebase):

```bash
hermes backup                             # -> ~/hermes-backup-<timestamp>.zip
hermes backup -o my-backup.zip            # explicit output path
hermes backup -q -l before-upgrade        # quick snapshot: config, state.db, .env, auth, cron
hermes import my-backup.zip               # restore zip into Hermes home
hermes import my-backup.zip --force       # (-f) overwrite without confirmation
```

Verified: `backup -o/--output -q/--quick -l/--label`;
`import [--force/-f] zipfile` (zipfile is positional).

## 7. Access / safety checks

```bash
python scripts/verify-fullaccess.py              # read-only Full-Access benign zero-block check
python scripts/verify-fullaccess.py --json
python scripts/verify-fullaccess.py --home ~/.hermes
```

Exit codes: `0` pass, `1` check fails, `2` PyYAML missing. Parses YAML properly
(no substring matching); never writes to home; never weakens safety.

## 8. Scale soak (lab only, throwaway DB)

```bash
python scripts/pou-soak-100k.py --db /tmp/pou-soak.db --n 100000 --json
python scripts/pou-soak-100k.py --db /tmp/pou-soak.db --force-overwrite   # allow unlinking existing --db
```

`--db` is required; default `--n 100000`; default output is a human summary,
`--json` for structured output. Refuses to unlink an existing DB without
`--force-overwrite` (exit 2). Use a temp path — never point this at a real ledger.

## Production-proof gate (external, honestly open)

Lab gates above do not certify production. Still required before any
"100 / certified" claim (per P99):

- 30-90 days of real turns on a VPS/external host (soak result on real ledger)
- Calibration constants validated on the production ledger (sim exists; prod fit pending)
- Recall quality on real paraphrase distribution (lab zero-overlap P@3 is 0.0 — honest limit)
- `verify-fullaccess.py` green on the real home (lab default home currently fails closed, exit 1)

Record each item as measured, pending, or failed — never invent a number.
