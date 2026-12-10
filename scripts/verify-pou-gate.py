#!/usr/bin/env python3
"""PoU one-command gate (D7): compile + unittest suites + ASCII scan.

Runs, sequentially, with a clear PASS/FAIL summary and aggregate exit:
  1. py_compile over the pou_* modules (+ tier3_conduct, tier3 core).
  2. unittest suites for the PoU surface (each as a subprocess with a
     per-suite timeout; test_hermes_audit only when present).
  3. ASCII scan of agent/pou_*.py + agent/tier3_conduct.py.
  4. Coverage of the pou_* modules over the fast PoU suites
     (skipped with --no-cov); PASS iff the suites pass and TOTAL
     coverage >= COVERAGE_THRESHOLD percent.
  5. Optional (--collect): pytest --collect-only over the suite files.

Exit codes: 0 = every step passes, 1 = any step fails.
--json prints only the machine-readable summary to stdout.
ASCII-only output (Windows cp1252 consoles).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SUITES = [
    "test_pou_understanding",
    "test_pou_conduct",
    "test_pou_calibration",
    "test_pou_episodic",
    "test_living_algorithm",
    "test_tier3_high_assurance",
    "test_pou_redteam",
    "test_pou_antigaming",
    "test_pou_mastery",
    "test_pou_ops",
    "test_scripts_fullaccess",
    "test_hermes_audit",  # included only if the file exists
]
OPTIONAL_SUITES = {"test_hermes_audit"}
SUITE_TIMEOUTS = {"test_pou_antigaming": 900}
DEFAULT_SUITE_TIMEOUT = 600

# Coverage step (after ascii_scan): fast subset re-run under coverage.
# The full gate already runs every suite above; this subset is the
# measured pou-module surface and completes in a few seconds.
COVERAGE_SOURCE = (
    "agent.pou_understanding,agent.pou_conduct,agent.pou_calibration,"
    "agent.pou_episodic,agent.pou_mastery,agent.pou_ops,agent.tier3_conduct"
)
COVERAGE_SUITES = [
    "test_pou_understanding",
    "test_pou_conduct",
    "test_pou_calibration",
    "test_pou_episodic",
    "test_pou_mastery",
    "test_pou_ops",
    "test_living_algorithm",
]
COVERAGE_THRESHOLD = 90.0
COVERAGE_TIMEOUT = 300


def _env() -> dict:
    env = dict(os.environ)
    # Suites must never call real APIs (mirrors .github/workflows/tests.yml).
    env["OPENROUTER_API_KEY"] = ""
    env["OPENAI_API_KEY"] = ""
    env["NOUS_API_KEY"] = ""
    return env


def _tail(text: str, lines: int = 3) -> str:
    rows = [r.strip() for r in (text or "").strip().splitlines() if r.strip()]
    return " | ".join(rows[-lines:])[:300]


def _run(cmd, timeout):
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            cwd=str(ROOT), env=_env(),
        )
        dur = round(time.monotonic() - start, 1)
        return proc.returncode, dur, (proc.stderr or "") + (proc.stdout or "")
    except subprocess.TimeoutExpired as exc:
        dur = round(time.monotonic() - start, 1)
        out = exc.stdout.decode("utf-8", "ignore") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return None, dur, "TIMEOUT after %ss. %s" % (timeout, _tail(out))


def _step(name, passed, detail, duration=None, returncode=None):
    return {
        "name": name,
        "pass": bool(passed),
        "detail": detail,
        "duration_s": duration,
        "returncode": returncode,
    }


def _coverage_step() -> dict:
    """Run the fast PoU suites under coverage; PASS iff suites pass
    and TOTAL percent_covered >= COVERAGE_THRESHOLD."""
    start = time.monotonic()
    rc, _dur, out = _run(
        [sys.executable, "-m", "coverage", "run",
         "--source=" + COVERAGE_SOURCE,
         "-m", "unittest"] + ["tests." + s for s in COVERAGE_SUITES],
        timeout=COVERAGE_TIMEOUT,
    )
    if rc != 0:
        return _step(
            "coverage:pou_modules", False,
            "coverage run failed: " + (_tail(out) or "suite failed"),
            duration=round(time.monotonic() - start, 1), returncode=rc,
        )
    json_path = ROOT / ".pou-coverage.json"
    try:
        rc2, _dur2, out2 = _run(
            [sys.executable, "-m", "coverage", "json", "-o", str(json_path)],
            timeout=120,
        )
        if rc2 != 0:
            return _step(
                "coverage:pou_modules", False,
                "coverage json failed: " + (_tail(out2) or "no report"),
                duration=round(time.monotonic() - start, 1), returncode=rc2,
            )
        data = json.loads(json_path.read_text(encoding="utf-8"))
        pct = float(data["totals"]["percent_covered"])
    except Exception as exc:
        return _step(
            "coverage:pou_modules", False,
            "coverage report unreadable: %s" % exc,
            duration=round(time.monotonic() - start, 1), returncode=rc,
        )
    finally:
        try:
            json_path.unlink(missing_ok=True)
        except Exception:
            pass
    passed = pct >= COVERAGE_THRESHOLD
    return _step(
        "coverage:pou_modules", passed,
        ("OK: TOTAL coverage %.2f%% >= %.0f%% (suites pass)" % (pct, COVERAGE_THRESHOLD))
        if passed else
        ("FAIL: TOTAL coverage %.2f%% < %.0f%% (suites pass)" % (pct, COVERAGE_THRESHOLD)),
        duration=round(time.monotonic() - start, 1), returncode=rc,
    )


def run_gate(suite_timeout: int, collect: bool, no_cov: bool = False) -> list[dict]:
    steps: list[dict] = []

    # 1. py_compile over pou modules.
    modules = sorted((ROOT / "agent").glob("pou_*.py"))
    for extra in ("tier3_cognitive_core.py", "tier3_conduct.py"):
        p = ROOT / "agent" / extra
        if p.exists():
            modules.append(p)
    names = [p.name for p in modules]
    if modules:
        start = time.monotonic()
        rc, _dur, out = _run(
            [sys.executable, "-m", "py_compile"] + [str(p) for p in modules],
            timeout=120,
        )
        steps.append(_step(
            "py_compile", rc == 0,
            ("OK: " + ", ".join(names)) if rc == 0 else _tail(out) or "py_compile failed",
            duration=round(time.monotonic() - start, 1), returncode=rc,
        ))
    else:
        steps.append(_step("py_compile", False, "no pou modules found"))

    # 2. unittest suites.
    for suite in SUITES:
        path = ROOT / "tests" / (suite + ".py")
        if not path.exists():
            if suite in OPTIONAL_SUITES:
                steps.append(_step("unittest:" + suite, True, "SKIP: file not present"))
            else:
                steps.append(_step("unittest:" + suite, False, "MISSING: tests/%s.py" % suite))
            continue
        timeout = SUITE_TIMEOUTS.get(suite, suite_timeout)
        rc, dur, out = _run(
            [sys.executable, "-m", "unittest", "tests." + suite],
            timeout=timeout,
        )
        ok = rc == 0
        steps.append(_step(
            "unittest:" + suite, ok,
            ("OK" if ok else (_tail(out) or "suite failed")),
            duration=dur, returncode=rc,
        ))

    # 3. ASCII scan of agent/pou_*.py + tier3_conduct.py + tier3_cognitive_core.py.
    scan_files = sorted((ROOT / "agent").glob("pou_*.py"))
    for extra in ("tier3_conduct.py", "tier3_cognitive_core.py"):
        p = ROOT / "agent" / extra
        if p.exists():
            scan_files.append(p)
    offenders = []
    for p in scan_files:
        try:
            data = p.read_bytes()
        except Exception as exc:
            offenders.append("%s: unreadable (%s)" % (p.name, exc))
            continue
        for lineno, line in enumerate(data.splitlines(), 1):
            if any(b > 127 for b in line):
                offenders.append("%s:%d non-ASCII" % (p.name, lineno))
                break
    steps.append(_step(
        "ascii_scan", not offenders,
        ("OK: %d files ASCII-clean" % len(scan_files)) if not offenders
        else "; ".join(offenders[:10]),
    ))

    # 4. Coverage of pou_* modules over the fast suites (unless --no-cov).
    if not no_cov:
        steps.append(_coverage_step())

    # 5. Optional pytest collect-only.
    if collect:
        files = [str(ROOT / "tests" / (s + ".py")) for s in SUITES
                 if (ROOT / "tests" / (s + ".py")).exists()]
        rc, dur, out = _run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q"] + files,
            timeout=300,
        )
        steps.append(_step(
            "pytest_collect", rc == 0,
            ("OK" if rc == 0 else (_tail(out) or "collect failed")),
            duration=dur, returncode=rc,
        ))

    return steps


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true",
                    help="machine-readable JSON summary only")
    ap.add_argument("--collect", action="store_true",
                    help="also run pytest --collect-only over the suite files")
    ap.add_argument("--no-cov", action="store_true",
                    help="skip the pou coverage step (for slow envs)")
    ap.add_argument("--timeout", type=int, default=DEFAULT_SUITE_TIMEOUT,
                    help="per-suite timeout seconds (default: %(default)s)")
    args = ap.parse_args(argv)

    steps = run_gate(max(1, int(args.timeout)), bool(args.collect),
                     bool(args.no_cov))
    passed = all(s["pass"] for s in steps) if steps else False
    n_pass = sum(1 for s in steps if s["pass"])

    if args.json:
        print(json.dumps({
            "pass": passed,
            "passed": n_pass,
            "total": len(steps),
            "steps": steps,
        }, indent=2))
    else:
        print("PoU gate (root: %s)" % ROOT)
        for s in steps:
            dur = (" [%ss]" % s["duration_s"]) if s["duration_s"] is not None else ""
            print("%s %s%s: %s" % (
                "PASS" if s["pass"] else "FAIL", s["name"], dur, s["detail"]))
        print("RESULT: %s (%d/%d steps passed)" % (
            "PASS" if passed else "FAIL", n_pass, len(steps)))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
