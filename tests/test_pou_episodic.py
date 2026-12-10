"""Tests for agent.pou_episodic (episodic WHY-memory)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from unittest import mock

from agent.pou_episodic import (
    _ascii,
    _first_user_text,
    _resolve_db,
    episodic_recall,
    get_episode,
    record_episode,
    summarize_turn,
)


def _is_ascii(s):
    try:
        s.encode("ascii")
        return True
    except Exception:
        return False


class TestSummarizeTurn(unittest.TestCase):
    def test_shape_contains_parts(self):
        msgs = [{"role": "user", "content": "fix login bug please"}]
        s = summarize_turn(msgs, "done patching auth")
        self.assertIn("fix login bug", s)
        self.assertIn("tools", s)
        self.assertIn("done patching", s)
        self.assertTrue(_is_ascii(s))

    def test_truncation(self):
        msgs = [{"role": "user", "content": "x" * 500}]
        s = summarize_turn(msgs, "y" * 500, max_chars=300)
        self.assertLessEqual(len(s), 300)
        self.assertTrue(_is_ascii(s))

    def test_fallback_on_empty(self):
        s = summarize_turn([], "")
        self.assertEqual(s, "quiet turn")

    def test_ascii_only_unicode(self):
        msgs = [{"role": "user", "content": "caf\u00e9 \u0394 \U0001f600 hello"}]
        s = summarize_turn(msgs, "r\u00e9ponse \U0001f680 ok")
        self.assertTrue(_is_ascii(s))
        self.assertTrue(len(s) > 0)

    def test_non_string_messages(self):
        s = summarize_turn([None, "x", 42], "ok")
        self.assertTrue(_is_ascii(s))
        self.assertTrue(len(s) > 0)


class TestRecordRecall(unittest.TestCase):
    def test_roundtrip(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            msgs = [{"role": "user", "content": "deploy checklist review"}]
            rid = record_episode(
                path, 7, "s1", msgs, "shipped ok", 2, 3, True
            )
            self.assertEqual(rid, 7)
            hits = episodic_recall(path, "deploy")
            self.assertEqual(len(hits), 1)
            self.assertIn("[turn #7]", hits[0])
            # case-insensitive
            hits2 = episodic_recall(path, "DEPLOY")
            self.assertEqual(len(hits2), 1)
        finally:
            try:
                os.unlink(path)
            except Exception:
                pass

    def test_recall_limit(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            for i in range(1, 6):
                record_episode(
                    path, i, "s",
                    [{"role": "user", "content": "common topic run"}],
                    "final %d" % i, 1, 1, True,
                )
            hits = episodic_recall(path, "common", limit=2)
            self.assertEqual(len(hits), 2)
        finally:
            try:
                os.unlink(path)
            except Exception:
                pass

    def test_no_match_and_empty_query(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            record_episode(
                path, 1, "s",
                [{"role": "user", "content": "alpha beta"}],
                "done", 0, 0, True,
            )
            self.assertEqual(episodic_recall(path, "zzz-nope"), [])
            self.assertEqual(episodic_recall(path, ""), [])
            self.assertEqual(episodic_recall(path, "   "), [])
        finally:
            try:
                os.unlink(path)
            except Exception:
                pass

    def test_bad_ledger_id_returns_none(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            self.assertIsNone(
                record_episode(path, "bad", "s", [], "x", 0, 0, False)
            )
        finally:
            try:
                os.unlink(path)
            except Exception:
                pass


class _ExplodingStr:
    def __str__(self):
        raise RuntimeError("boom")


class _ExplodingIterable:
    def __bool__(self):
        return True

    def __iter__(self):
        raise RuntimeError("cannot iterate")


class TestDefensiveBranches(unittest.TestCase):
    def _db(self):
        import gc

        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)

        def _cleanup(p=path):
            gc.collect()  # release sqlite handles (with-connect does not close)
            try:
                if os.path.exists(p):
                    os.unlink(p)
            except Exception:
                pass

        self.addCleanup(_cleanup)
        return path

    def test_resolve_db_none_uses_hermes_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "hermes-home"
            with mock.patch.dict(os.environ, {"HERMES_HOME": str(home)}):
                resolved = _resolve_db(None)
            self.assertEqual(resolved, home / "cognitive_state.db")
            self.assertTrue(home.is_dir())
        self.assertEqual(_resolve_db("some.db"), Path("some.db"))

    def test_none_db_roundtrip_via_hermes_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"HERMES_HOME": tmp}):
                rid = record_episode(
                    None, 11, "s",
                    [{"role": "user", "content": "home db topic"}],
                    "done home", 1, 1, True,
                )
                self.assertEqual(rid, 11)
                self.assertIn("home db topic", get_episode(None, 11))
                self.assertEqual(len(episodic_recall(None, "home db")), 1)
                import gc

                gc.collect()  # release sqlite handles before dir cleanup

    def test_get_episode_bad_id_and_missing_row(self):
        path = self._db()
        for bad in ("bad", None, [], object()):
            self.assertIsNone(get_episode(path, bad))
        self.assertIsNone(get_episode(path, 999))

    def test_get_episode_unopenable_db_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(get_episode(tmp, 1))  # directory, not a db file

    def test_ascii_bad_inputs(self):
        self.assertEqual(_ascii(None), "")
        self.assertEqual(_ascii(123), "123")
        self.assertEqual(_ascii(_ExplodingStr()), "")

    def test_first_user_text_non_iterable(self):
        self.assertEqual(_first_user_text(42), "")
        self.assertEqual(_first_user_text(_ExplodingIterable()), "")

    def test_first_user_text_skips_non_user_and_non_dict(self):
        msgs = [
            None,
            "junk",
            {"role": "assistant", "content": "not user"},
            {"content": "no role"},
            {"role": "user", "content": "  first real user  "},
        ]
        self.assertEqual(_first_user_text(msgs), "first real user")

    def test_first_user_text_list_content_parts(self):
        msgs = [
            {"role": "user", "content": [
                "junk-part",
                {"type": "image"},
                {"text": "   "},
                {"text": "  hello from list  "},
                {"text": "later part"},
            ]},
        ]
        self.assertEqual(_first_user_text(msgs), "hello from list")

    def test_first_user_text_list_without_text_falls_through(self):
        msgs = [
            {"role": "user", "content": [{"type": "image"}, {"text": " "}]},
            {"role": "user", "content": "second user text"},
        ]
        self.assertEqual(_first_user_text(msgs), "second user text")

    def test_summarize_bad_max_chars_defaults_300(self):
        msgs = [{"role": "user", "content": "topic"}]
        expected = summarize_turn(msgs, "resp")
        for bad in (None, "bad", []):
            self.assertEqual(summarize_turn(msgs, "resp", max_chars=bad), expected)

    def test_summarize_uniterable_messages_still_summarizes_response(self):
        s = summarize_turn(_ExplodingIterable(), "hello response")
        self.assertIn("tools 0/0", s)
        self.assertIn("hello response", s)

    def test_summarize_counts_tool_ok_vs_error(self):
        msgs = [
            {"role": "user", "content": "do thing"},
            {"role": "tool", "content": "all good"},
            {"role": "tool", "content": "Error: exploded"},
            {"role": "tool", "content": 42},
            {"role": "assistant", "content": "ignore"},
        ]
        s = summarize_turn(msgs, "finished")
        self.assertIn("tools 1/3", s)

    def test_record_bad_tool_counts_clamped_to_zero(self):
        import sqlite3

        path = self._db()
        msgs = [{"role": "user", "content": "count topic"}]
        rid = record_episode(path, 5, "s", msgs, "done", "bad", None, True)
        self.assertEqual(rid, 5)
        with sqlite3.connect(path) as conn:
            row = conn.execute(
                "SELECT tools_ok, tools_total, completed FROM turn_episodes "
                "WHERE ledger_id = 5"
            ).fetchone()
        self.assertEqual(row, (0, 0, 1))
        rid = record_episode(path, 6, "s", msgs, "done", -3, -1, False)
        self.assertEqual(rid, 6)
        with sqlite3.connect(path) as conn:
            row = conn.execute(
                "SELECT tools_ok, tools_total, completed FROM turn_episodes "
                "WHERE ledger_id = 6"
            ).fetchone()
        self.assertEqual(row, (0, 0, 0))

    def test_record_unopenable_db_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(
                record_episode(tmp, 1, "s",
                               [{"role": "user", "content": "x topic"}],
                               "done", 0, 0, True)
            )
            blocker = Path(tmp) / "blocker"
            blocker.write_text("not a dir")
            self.assertIsNone(
                record_episode(str(blocker / "sub.db"), 1, "s",
                               [{"role": "user", "content": "x topic"}],
                               "done", 0, 0, True)
            )

    def test_recall_bad_limit_defaults_three(self):
        path = self._db()
        for i in range(1, 6):
            record_episode(path, i, "s",
                           [{"role": "user", "content": "common topic run"}],
                           "final %d" % i, 1, 1, True)
        for bad in ("bad", None, []):
            self.assertEqual(len(episodic_recall(path, "common", limit=bad)), 3)

    def test_recall_unopenable_db_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(episodic_recall(tmp, "anything"), [])


if __name__ == "__main__":
    unittest.main()
