import tempfile
import unittest

from workflow.demo_rules import empty
from workflow.demo_storage import Conflict, FileDrafts


class FileDraftsTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет версию и восстановление файлового черновика."""

    async def test_old_version_cannot_replace_newer_state(self):
        with tempfile.TemporaryDirectory() as path:
            drafts = FileDrafts(path)
            await drafts.create("draft-7", empty("draft-7"))
            await drafts.commit("draft-7", 0, empty("draft-7"), [])
            try:
                await drafts.commit("draft-7", 0, empty("draft-7"), [])
                outcome = "accepted"
            except Conflict:
                outcome = "conflict"
            self.assertEqual(outcome, "conflict")

    async def test_restart_recovers_saved_events(self):
        with tempfile.TemporaryDirectory() as path:
            drafts = FileDrafts(path)
            await drafts.create("draft-7", empty("draft-7"))
            await drafts.commit("draft-7", 0, empty("draft-7"), [{"type": "question", "data": {"text": "Схема?"}}])
            saved = await FileDrafts(path).load("draft-7")
            self.assertEqual(saved["events"][0]["data"]["text"], "Схема?")

    async def test_reused_turn_with_different_content_is_rejected(self):
        with tempfile.TemporaryDirectory() as path:
            drafts = FileDrafts(path)
            await drafts.create("draft-7", empty("draft-7"))
            await drafts.commit("draft-7", 0, empty("draft-7"), [], "turn-8", "first")
            try:
                await drafts.commit("draft-7", 0, empty("draft-7"), [], "turn-8", "second")
                outcome = "accepted"
            except Conflict:
                outcome = "conflict"
            self.assertEqual(outcome, "conflict")
