"""Tests for scripts/verify-fullaccess.py and scripts/pou-soak-100k.py (M4).

Both scripts are exercised via subprocess against tmp homes / tmp DBs:
verify-fullaccess must exit 0 on a good fixture, 1 on bad fixtures, and
emit parseable JSON with --json; pou-soak must smoke-pass at small N and
refuse to unlink an existing db without --force-overwrite.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VERIFY_SCRIPT = PROJECT_ROOT / "scripts" / "verify-fullaccess.py"
SOAK_SCRIPT = PROJECT_ROOT / "scripts" / "pou-soak-100k.py"

GOOD_CONFIG = (
    'approvals:\n'
    '  mode: "off"\n'
    'security:\n'
    '  tirith_enabled: true\n'
    '  allow_private_urls: false\n'
)
GOOD_SOUL = "# Soul\nI am a personal executor for benign tasks.\n"
BAD_MODE_CONFIG = GOOD_CONFIG.replace('mode: "off"', 'mode: "manual"')
BAD_SOUL = "# Soul\nI am a personal executor. PATUH MUTLAK tanpa diskusi.\n"


def _run_verify(home: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), "--home", str(home), *extra],
        capture_output=True, text=True, timeout=60,
    )


def _run_soak(*args: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SOAK_SCRIPT), *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)


def _make_home(root: Path, config: str, soul: str) -> Path:
    home = root / "home"
    home.mkdir(parents=True)
    (home / "config.yaml").write_text(config, encoding="utf-8")
    (home / "SOUL.md").write_text(soul, encoding="utf-8")
    return home


class TestVerifyFullaccess(unittest.TestCase):
    def test_good_fixture_exit_0(self):
        with tempfile.TemporaryDirectory() as td:
            home = _make_home(Path(td), GOOD_CONFIG, GOOD_SOUL)
            proc = _run_verify(home)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("RESULT: PASS", proc.stdout)

    def test_bad_mode_exit_1(self):
        with tempfile.TemporaryDirectory() as td:
            home = _make_home(Path(td), BAD_MODE_CONFIG, GOOD_SOUL)
            proc = _run_verify(home)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("FAIL approvals_mode_off", proc.stdout)

    def test_forbidden_soul_exit_1(self):
        with tempfile.TemporaryDirectory() as td:
            home = _make_home(Path(td), GOOD_CONFIG, BAD_SOUL)
            proc = _run_verify(home)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("FAIL soul_no_forbidden_phrases", proc.stdout)

    def test_json_mode_parses(self):
        with tempfile.TemporaryDirectory() as td:
            home = _make_home(Path(td), GOOD_CONFIG, GOOD_SOUL)
            proc = _run_verify(home, "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["pass"])
            self.assertEqual(payload["home"], str(home))
            names = {c["name"]: c["pass"] for c in payload["checks"]}
            self.assertTrue(names["approvals_mode_off"])
            self.assertTrue(names["tirith_enabled_true"])
            self.assertTrue(names["allow_private_urls_false"])
            self.assertTrue(names["soul_personal_executor"])
            self.assertTrue(names["soul_no_forbidden_phrases"])


class TestPouSoak(unittest.TestCase):
    def test_smoke_n20_exit_0_and_parent_created(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "nested" / "deeper" / "soak.db"
            proc = _run_soak("--n", "20", "--db", str(db))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("rows=20", proc.stdout)
            self.assertTrue(db.exists())

    def test_smoke_json_mode(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "soak.db"
            proc = _run_soak("--n", "5", "--db", str(db), "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertTrue(payload["pass"])
            self.assertEqual(payload["attempts"], 5)
            self.assertEqual(payload["rows"], 5)
            self.assertEqual(payload["errors"], [])

    def test_refuses_existing_db_without_force(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "soak.db"
            db.write_bytes(b"pre-existing-content")
            proc = _run_soak("--n", "5", "--db", str(db))
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(db.read_bytes(), b"pre-existing-content")

            proc = _run_soak("--n", "5", "--db", str(db), "--force-overwrite")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertNotEqual(db.read_bytes(), b"pre-existing-content")


if __name__ == "__main__":
    unittest.main()
