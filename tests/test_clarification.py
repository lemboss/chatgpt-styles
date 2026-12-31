"""Свободная формулировка после проверки причин и её жизненный цикл."""

import asyncio
import tempfile
import unittest

from httpx import ASGITransport, AsyncClient

from server import create_app
from workflow.clarifications import reason
from workflow.demo_rules import empty
from workflow.demo_service import DemoService, MockTools
from workflow.demo_storage import FileDrafts
from workflow.turns import begin_turn, add_action, now


class Dialog:
    local_only = True

    def __init__(self):
        self.interpretations = 0
        self.replies = []

    async def interpret(self, text, state):
        self.interpretations += 1
        return {"description": text, "facts": [
            {"kind": "table", "table": "orders", "name": "", "value": ""},
            {"kind": "attribute", "table": "orders", "name": "id", "value": "bigint"},
        ]}

    async def generate_title(self, text):
        return "Витрина заказов"

    async def generate_reply(self, state):
        self.replies.append(state["clarification"]["reasons"])
        return "Вижу поле id. В какой схеме лежит orders и что служит ключом?"


class BlockingReply(Dialog):
    def __init__(self, late=False):
        super().__init__()
        self.started = asyncio.Event()
        self.stopped = asyncio.Event()
        self.release = asyncio.Event()
        self.late = late

    async def generate_reply(self, state):
        self.replies.append(state["clarification"]["reasons"])
        if len(self.replies) > 1:
            return "Новый вопрос"
        self.started.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.stopped.set()
            if not self.late:
                raise
            await self.release.wait()
        return "Запоздалый вопрос"


class FailingReply(Dialog):
    async def generate_reply(self, state):
        self.replies.append(state["clarification"]["reasons"])
        if len(self.replies) == 1:
            raise RuntimeError("invalid provider response")
        return "Ответ после повтора"


async def wait_state(service, identifier, check):
    async def poll():
        while True:
            document = await service.snapshot(identifier)
            if check(document["state"]):
                return document
            await asyncio.sleep(0.01)
    return await asyncio.wait_for(poll(), 4)


class ClarificationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.drafts = FileDrafts(directory.name)

    async def create(self, dialog):
        service = DemoService(self.drafts, dialog, MockTools())
        self.addAsyncCleanup(service.close)
        return service, (await service.create())["id"]

    async def start(self, service, identifier, text="Витрина из таблицы orders, поле id"):
        await service.receive(identifier, "turn", 0, text)
        await service.schedule_message(identifier, "turn")

    async def test_reply_uses_validated_state_and_is_saved_verbatim(self):
        dialog = Dialog()
        service, identifier = await self.create(dialog)
        await self.start(service, identifier)
        document = await wait_state(service, identifier, lambda state: state["turns"]["turn"]["status"] == "completed")
        state = document["state"]
        expected = [reason("MISSING_SCHEMA", "orders"), reason("MISSING_KEY", "orders"),
                    reason("MISSING_PARTITION", "orders"), reason("MISSING_SUBSCRIPTION", "orders")]
        self.assertEqual(dialog.replies, [expected])
        self.assertEqual(state["question"], "Вижу поле id. В какой схеме лежит orders и что служит ключом?")
        self.assertEqual(state["messages"][-1]["text"], state["question"])
        self.assertEqual([event["data"]["text"] for event in document["events"] if event["type"] == "question"], [state["question"]])
        self.assertEqual(state["tables"]["orders"]["attributes"], {"id": "bigint"})
        self.assertIsNone(state["pending"])
        self.assertEqual([entry["code"] for entry in document["journal"] if entry["kind"] == "clarification_required"], [item["code"] for item in expected])

    async def test_cancel_reply_preserves_validated_data_and_does_not_publish(self):
        dialog = BlockingReply()
        service, identifier = await self.create(dialog)
        await self.start(service, identifier)
        await asyncio.wait_for(dialog.started.wait(), 2)
        before = await service.snapshot(identifier)
        self.assertEqual(before["state"]["question"], "")
        self.assertEqual(before["state"]["turns"]["turn"]["status"], "active")
        self.assertIn("orders", before["state"]["tables"])
        await service.cancel_turn(identifier, "turn", "stop")
        await asyncio.wait_for(dialog.stopped.wait(), 2)
        saved = await wait_state(service, identifier, lambda state: any(
            action["kind"] == "reply" and action["status"] == "cancelled" for action in state["actions"].values()))
        self.assertEqual(saved["state"]["tables"], before["state"]["tables"])
        self.assertEqual(saved["state"]["question"], "")
        self.assertFalse(any(event["type"] == "question" for event in saved["events"]))

    async def test_late_reply_cannot_overwrite_new_turn(self):
        dialog = BlockingReply(late=True)
        dialog.local_only = False
        service, identifier = await self.create(dialog)
        await self.start(service, identifier)
        await asyncio.wait_for(dialog.started.wait(), 2)
        await service.cancel_turn(identifier, "turn", "stop")
        await asyncio.wait_for(dialog.stopped.wait(), 2)
        saved = await service.snapshot(identifier)
        await service.receive(identifier, "next", saved["version"], "Новые данные")
        await service.schedule_message(identifier, "next")
        await wait_state(service, identifier, lambda state: state["turns"]["next"]["status"] == "completed")
        dialog.release.set()
        saved = await wait_state(service, identifier, lambda state: any(
            action["kind"] == "reply" and action["turn"] == "turn" and action["status"] == "finished_after_interrupt"
            for action in state["actions"].values()))
        self.assertEqual(saved["state"]["question"], "Новый вопрос")
        self.assertNotIn("Запоздалый вопрос", str(saved["state"]["messages"]))

    async def test_retry_after_failure_does_not_repeat_interpretation(self):
        dialog = FailingReply()
        service, identifier = await self.create(dialog)
        await self.start(service, identifier)
        failed = await wait_state(service, identifier, lambda state: state["turns"]["turn"]["status"] == "failed")
        self.assertEqual(failed["state"]["question"], "")
        self.assertTrue(failed["state"]["messages"][0]["retry_reply"])
        self.assertFalse(any(event["type"] == "question" for event in failed["events"]))
        async with AsyncClient(transport=ASGITransport(app=create_app(service)), base_url="http://test") as client:
            endpoint = f"/api/drafts/{identifier}/turns/turn/retry-reply"
            payload = {"event_id": "retry", "expected_version": failed["version"]}
            receipt = await client.post(endpoint, json=payload)
            self.assertEqual(receipt.status_code, 200)
            self.assertEqual((await client.post(endpoint, json=payload)).json(), receipt.json())
        saved = await wait_state(service, identifier, lambda state: state["turns"]["turn"]["status"] == "completed")
        self.assertEqual(dialog.interpretations, 1)
        self.assertEqual(len(dialog.replies), 2)
        self.assertEqual(saved["state"]["tables"], failed["state"]["tables"])
        self.assertEqual(saved["state"]["question"], "Ответ после повтора")

    async def test_recover_reply_without_reinterpreting_saved_changes(self):
        state = empty("old-draft")
        state["task"] = "Описание"
        begin_turn(state, "turn", now())
        state["messages"].append({"id": "turn", "role": "user", "text": "Описание", "status": "done"})
        state["clarification"] = {"turn": "turn", "reasons": [reason("MISSING_TABLE")]}
        add_action(state, "reply", "turn", "reply")
        state["actions"]["reply"]["status"] = "running"
        await self.drafts.create("old-draft", state)
        dialog = Dialog()
        service = DemoService(self.drafts, dialog, MockTools())
        self.addAsyncCleanup(service.close)
        await service.recover()
        saved = await wait_state(service, "old-draft", lambda state: state["turns"]["turn"]["status"] == "completed")
        self.assertEqual(dialog.interpretations, 0)
        self.assertEqual(saved["state"]["actions"]["reply"]["status"], "succeeded")

    async def test_conflict_does_not_apply_partial_changes(self):
        class ConflictDialog(Dialog):
            async def interpret(self, text, state):
                return {"description": text, "facts": [
                    {"kind": "attribute", "table": "orders", "name": "id", "value": "bigint"},
                    {"kind": "attribute", "table": "orders", "name": "id", "value": "text"},
                ]}

        dialog = ConflictDialog()
        service, identifier = await self.create(dialog)
        await self.start(service, identifier, "Таблица orders, поле id bigint или text")
        saved = await wait_state(service, identifier, lambda state: state["turns"]["turn"]["status"] == "completed")
        self.assertEqual(dialog.replies, [[reason("CONFLICTING_FACTS")]])
        self.assertEqual(saved["state"]["tables"], {})
        self.assertEqual(saved["state"]["task"], "")

    async def test_legacy_question_is_restored_without_model_call(self):
        state = empty("legacy")
        del state["clarification"]
        state["task"] = "Витрина"
        state["question"] = "Назовите хотя бы одну исходную таблицу"
        state["messages"] = [
            {"id": "turn", "role": "user", "text": "Витрина", "status": "done"},
            {"id": "old-message", "role": "assistant", "turn": "turn",
             "text": state["question"], "status": "completed"},
        ]
        await self.drafts.create("legacy", state)
        dialog = Dialog()
        service = DemoService(self.drafts, dialog, MockTools())
        self.addAsyncCleanup(service.close)
        await service.recover()
        saved = await service.snapshot("legacy")
        self.assertEqual(saved["state"]["clarification"]["reasons"], [reason("MISSING_TABLE")])
        self.assertEqual(saved["state"]["messages"], state["messages"])
        self.assertEqual(dialog.replies, [])

    async def test_retry_command_reply_uses_saved_command_result(self):
        dialog = FailingReply()
        service, identifier = await self.create(dialog)
        await service.command(identifier, "turn", 0, {"description": "Витрина", "facts": [
            {"kind": "table", "table": "orders", "name": "", "value": ""},
        ]})
        failed = await wait_state(service, identifier, lambda state: state["turns"]["turn"]["status"] == "failed")
        await service.retry_reply(identifier, "turn", "retry", failed["version"])
        saved = await wait_state(service, identifier, lambda state: state["turns"]["turn"]["status"] == "completed")
        self.assertEqual(dialog.interpretations, 0)
        self.assertEqual(saved["state"]["tables"], failed["state"]["tables"])
        self.assertEqual(saved["state"]["question"], "Ответ после повтора")
