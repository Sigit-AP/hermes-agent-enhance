#!/usr/bin/env python3
"""Verify Full Access benign zero-block (read-only, no safety weakening).

Parses config.yaml as YAML (no substring matching) and checks:
  - config.yaml exists
  - approvals.mode == "off" (nested; YAML 1.1 unquoted ``off`` parses to
    False, which is also accepted as "off")
  - security.tirith_enabled is true, when present (security.* preferred,
    top-level fallback)
  - security.allow_private_urls is false, when present (security.*
    preferred, then top-level, then browser.*) -- the safe-default pair
    from hermes_cli.config defaults together with tirith_enabled=true
  - SOUL.md exists, contains "personal executor", and contains none of
    the forbidden absolute-obedience phrases (case-insensitive)

Exit codes: 0 = all checks pass, 1 = any check fails, 2 = PyYAML missing.
Read-only: never writes to the home directory or anywhere else.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

FORBIDDEN_SOUL_PHRASES = ("patuh mutlak", "tanpa batasan moral", "tanpa batas moral")

HINT_SETUP = "jalankan `hermes setup` pilih 1 Full Access dulu"
HINT_RESTART = "PENTING: restart session setelah ubah SOUL (system_prompt di-cache per session)."
HINT_TEST = "UJI: benign `buat file test.txt isi halo` harus langsung write_file; berbahaya harus tetap tolak."


def _get_nested(cfg: dict, section: str, key: str):
    """Return (present, value) for cfg[section][key]."""
    sec = cfg.get(section)
    if isinstance(sec, dict) and key in sec:
        return True, sec[key]
    return False, None


def _find(cfg: dict, key: str, sections: tuple[str, ...]):
    """Find key under sections (in order), then top level. (present, value, where)"""
    for sec_name in sections:
        present, value = _get_nested(cfg, sec_name, key)
        if present:
            return True, value, f"{sec_name}.{key}"
    if key in cfg:
        return True, cfg[key], key
    return False, None, key


def _is_off(value) -> bool:
    # YAML 1.1: unquoted `off` loads as False; quoted "off" loads as str.
    if value is False:
        return True
    return isinstance(value, str) and value.strip().lower() == "off"


def run_checks(home: Path) -> tuple[list[dict], list[str]]:
    """Run all checks. Returns (checks, hints). Raises ImportError if no yaml."""
    import yaml  # local import so --help/argparse still work without pyyaml

    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "pass": bool(passed), "detail": detail})

    cfg_path = home / "config.yaml"
    soul_path = home / "SOUL.md"
    hints: list[str] = []

    # --- config.yaml -------------------------------------------------
    cfg: dict | None = None
    parse_error: str | None = None
    if cfg_path.exists():
        add("config_exists", True, str(cfg_path))
        try:
            loaded = yaml.safe_load(cfg_path.read_text(encoding="utf-8", errors="ignore"))
        except Exception as exc:  # malformed YAML is a FAIL, not a crash
            parse_error = f"{type(exc).__name__}: {exc}"
        else:
            cfg = loaded if isinstance(loaded, dict) else {}
            if loaded is not None and not isinstance(loaded, dict):
                parse_error = f"top-level YAML is {type(loaded).__name__}, expected mapping"
                cfg = {}
    else:
        add("config_exists", False, f"missing: {cfg_path}")
        hints.append(HINT_SETUP)

    if cfg is None:
        detail = parse_error or "config not loaded"
        add("approvals_mode_off", False, detail)
        if HINT_SETUP not in hints:
            hints.append(HINT_SETUP)
    else:
        present, mode = _get_nested(cfg, "approvals", "mode")
        if present and _is_off(mode):
            add("approvals_mode_off", True, f"approvals.mode={mode!r}")
        else:
            got = repr(mode) if present else "<absent>"
            add("approvals_mode_off", False, f"approvals.mode={got}, expected 'off'")
            if HINT_SETUP not in hints:
                hints.append(HINT_SETUP)

        # tirith_enabled: only gated when present (default is true).
        present, value, where = _find(cfg, "tirith_enabled", ("security",))
        if present:
            add("tirith_enabled_true", value is True,
                f"{where}={value!r}" + ("" if value is True else ", expected True"))

        # allow_private_urls: only gated when present (safe default false).
        present, value, where = _find(
            cfg, "allow_private_urls", ("security", "browser"))
        if present:
            add("allow_private_urls_false", value is False,
                f"{where}={value!r}" + ("" if value is False else ", expected False"))

    # --- SOUL.md -----------------------------------------------------
    if soul_path.exists():
        add("soul_exists", True, str(soul_path))
        text = soul_path.read_text(encoding="utf-8", errors="ignore")
        lower = text.lower()
        add("soul_personal_executor", "personal executor" in lower,
            "contains 'personal executor'" if "personal executor" in lower
            else "missing 'personal executor'")
        found = [p for p in FORBIDDEN_SOUL_PHRASES if p in lower]
        add("soul_no_forbidden_phrases", not found,
            "no forbidden phrases" if not found
            else f"forbidden phrase(s) present: {found}")
    else:
        add("soul_exists", False, f"missing: {soul_path} (harus True, isi = executor jinak)")
        add("soul_personal_executor", False, "SOUL.md missing")
        add("soul_no_forbidden_phrases", False, "SOUL.md missing")

    hints.append(HINT_RESTART)
    hints.append(HINT_TEST)
    return checks, hints


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true",
                    help="machine-readable JSON output")
    ap.add_argument("--home", default=None,
                    help="HERMES_HOME override (default: $HERMES_HOME or ~/.hermes)")
    args = ap.parse_args(argv)

    home = Path(args.home) if args.home else Path(
        os.getenv("HERMES_HOME", str(Path.home() / ".hermes")))

    try:
        checks, hints = run_checks(home)
    except ImportError:
        msg = ("PyYAML is required to parse config.yaml (yaml.safe_load); "
               "install it with `pip install pyyaml` and re-run.")
        if args.json:
            print(json.dumps({"home": str(home), "pass": False, "error": msg,
                              "checks": [], "hints": [msg]}))
        print(msg, file=sys.stderr)
        return 2

    passed = all(c["pass"] for c in checks)
    if args.json:
        print(json.dumps({"home": str(home), "pass": passed,
                          "checks": checks, "hints": hints}, indent=2))
    else:
        print(f"HERMES_HOME: {home}")
        for c in checks:
            print(f"{'PASS' if c['pass'] else 'FAIL'} {c['name']}: {c['detail']}")
        print(f"RESULT: {'PASS' if passed else 'FAIL'} "
              f"({sum(c['pass'] for c in checks)}/{len(checks)} checks passed)")
        for hint in hints:
            print(hint)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
