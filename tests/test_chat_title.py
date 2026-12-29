"""Название черновика не зависит от предметного процесса и его результатов."""

import asyncio
import json
import tempfile
import unittest

from server import stream_drafts
from workflow.demo_service import DemoService, MockTools
from workflow.demo_storage import FileDrafts


class Dialog:
    local_only = True

    def __init__(self):
        self.titles = []
        self.title_started = asyncio.Event()
        self.title_release = asyncio.Event()
        self.interpret_started = asyncio.Event()
        self.interpret_release = asyncio.Event()
        self.title_stopped = asyncio.Event()
        self.title_error = False

    async def generate_title(self, text):
        self.titles.append(text)
        self.title_started.set()
        try:
            await self.title_release.wait()
        finally:
            self.title_stopped.set()
        if self.title_error:
            raise TimeoutError()
        return "Аналитика розничных продаж"

    async def interpret(self, text, state):
        self.interpret_started.set()
        await self.interpret_release.wait()
        return {"description": text, "facts": []}

    async def generate_reply(self, state):
        return "Какие источники использовать?"


def title_action(state):
    return next(action for action in state["actions"].values() if action["kind"] == "title")


class ChatTitleTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.drafts = FileDrafts(directory.name)
        self.dialog = Dialog()
        self.service = DemoService(self.drafts, self.dialog, MockTools())
        self.addAsyncCleanup(self.service.close)
        self.identifier = (await self.service.create())["id"]

    async def wait_state(self, check):
        async def poll():
            while True:
                document = await self.service.snapshot(self.identifier)
                if check(document["state"]):
                    return document
                await asyncio.sleep(0.01)
        return await asyncio.wait_for(poll(), 3)

    async def start(self):
        text = "Хочу сравнивать продажи по торговым точкам за каждый месяц"
        await self.service.receive(self.identifier, "first", 0, text)
        await self.service.schedule_message(self.identifier, "first")
        await asyncio.wait_for(self.dialog.title_started.wait(), 2)
        await asyncio.wait_for(self.dialog.interpret_started.wait(), 2)
        return text

    async def test_title_visible_before_interpretation_and_persisted(self):
        text = await self.start()
        self.dialog.title_release.set()
        result = await self.wait_state(lambda state: title_action(state)["status"] == "succeeded")
        self.assertEqual(self.dialog.titles, [text])
        self.assertEqual(result["state"]["turns"]["first"]["status"], "active")
        self.assertEqual(result["state"]["target"], "")
        self.assertEqual(result["state"]["title"], "Аналитика розничных продаж")
        self.assertIn("title_updated", [item["type"] for item in result["events"]])
        self.assertEqual((await self.drafts.load(self.identifier))["state"]["title"], result["state"]["title"])
        self.assertEqual((await self.service.list())[0]["title"], result["state"]["title"])
        # Повторный запуск и следующее сообщение не переименовывают диалог.
        await self.service.schedule_message(self.identifier, "first")
        self.dialog.interpret_release.set()
        result = await self.wait_state(lambda state: state["turns"]["first"]["status"] == "completed")
        await self.service.receive(self.identifier, "next", result["version"], "Ещё нужна выручка")
        await self.service.schedule_message(self.identifier, "next")
        result = await self.wait_state(lambda state: state["turns"]["next"]["status"] == "completed")
        self.assertEqual(self.dialog.titles, [text])
        self.assertEqual(result["state"]["title"], "Аналитика розничных продаж")

    async def test_late_title_does_not_block_reply_or_next_message(self):
        await self.start()
        self.dialog.interpret_release.set()
        before = await self.wait_state(lambda state: state["turns"]["first"]["status"] == "completed")
        self.assertEqual(before["state"]["title"], "Новая витрина")
        self.dialog.title_release.set()
        await self.wait_state(lambda state: title_action(state)["status"] == "succeeded")
        # Клиент ещё не обработал служебное обновление версии.
        await self.service.receive(self.identifier, "next", before["version"], "Продолжить")
        self.assertEqual((await self.service.list())[0]["title"], "Аналитика розничных продаж")

    async def test_unfinished_title_recovers_after_main_reply(self):
        text = await self.start()
        self.dialog.interpret_release.set()
        await self.wait_state(lambda state: state["turns"]["first"]["status"] == "completed")
        await self.service.close()
        recovered_dialog = Dialog()
        recovered_dialog.title_release.set()
        self.service = DemoService(self.drafts, recovered_dialog, MockTools())
        self.addAsyncCleanup(self.service.close)
        await self.service.recover()
        result = await self.wait_state(lambda state: title_action(state)["status"] == "succeeded")
        self.assertEqual(recovered_dialog.titles, [text])
        self.assertFalse(recovered_dialog.interpret_started.is_set())
        self.assertEqual(result["state"]["title"], "Аналитика розничных продаж")

    async def test_cancel_stops_title_of_interrupted_turn(self):
        await self.start()
        await self.service.cancel_turn(self.identifier, "first", "stop")
        await asyncio.wait_for(self.dialog.title_stopped.wait(), 2)
        result = await self.wait_state(lambda state: title_action(state)["status"] == "cancelled")
        self.assertEqual(result["state"]["title"], "Новая витрина")
        self.assertNotIn("title_updated", [item["type"] for item in result["events"]])

    async def test_title_error_does_not_fail_dialog(self):
        await self.start()
        self.dialog.title_error = True
        self.dialog.title_release.set()
        self.dialog.interpret_release.set()
        result = await self.wait_state(lambda state: title_action(state)["status"] == "failed" and state["turns"]["first"]["status"] == "completed")
        self.assertEqual(result["state"]["title"], "Новая витрина")
        self.assertEqual(result["state"]["question"], "Какие источники использовать?")

    async def test_sidebar_stream_updates_when_title_is_ready(self):
        await self.start()
        stream = stream_drafts(self.service)
        first = json.loads((await asyncio.wait_for(anext(stream), 1)).removeprefix("data: "))
        self.assertEqual(first[0]["title"], "Новая витрина")
        self.dialog.title_release.set()
        await self.wait_state(lambda state: title_action(state)["status"] == "succeeded")
        updated = json.loads((await asyncio.wait_for(anext(stream), 2)).removeprefix("data: "))
        self.assertEqual(updated[0]["title"], "Аналитика розничных продаж")
        await stream.aclose()

    async def test_sidebar_stream_tracks_reply_even_when_title_does_not_change(self):
        stream = stream_drafts(self.service)
        initial = json.loads((await asyncio.wait_for(anext(stream), 1)).removeprefix("data: "))[0]
        self.assertIsNone(initial["active_turn_id"])
        self.assertIsNone(initial["last_response_id"])
        await self.start()
        running = json.loads((await asyncio.wait_for(anext(stream), 2)).removeprefix("data: "))[0]
        self.assertEqual(running["active_turn_id"], "first")
        self.assertEqual(running["title"], initial["title"])
        self.assertIsNone(running["last_response_id"])
        self.dialog.interpret_release.set()
        result = await self.wait_state(lambda state: state["turns"]["first"]["status"] == "completed")
        finished = json.loads((await asyncio.wait_for(anext(stream), 2)).removeprefix("data: "))[0]
        self.assertIsNone(finished["active_turn_id"])
        self.assertEqual(finished["last_response_id"], result["state"]["messages"][-1]["id"])
        self.assertEqual(finished["title"], initial["title"])
        self.assertEqual(title_action(result["state"])["status"], "running")
        await stream.aclose()

    async def test_sidebar_does_not_report_success_for_interrupted_turn(self):
        await self.start()
        await self.service.cancel_turn(self.identifier, "first", "stop")
        summary = (await self.service.list())[0]
        self.assertIsNone(summary["active_turn_id"])
        self.assertIsNone(summary["last_response_id"])
