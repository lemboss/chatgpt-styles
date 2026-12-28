import asyncio
import tempfile
import unittest

from httpx import ASGITransport, AsyncClient

from server import create_app, matches, stream_events
from workflow.demo_service import DemoService, MockTools
from workflow.demo_storage import FileDrafts


class Dialog:
    """Возвращает предсказуемые сведения для проверки HTTP хода."""

    async def generate_title(self, text):
        return "Витрина заказов"

    async def generate_reply(self, state):
        return "Из какой таблицы нужны данные?"

    async def interpret(self, text, state):
        return {"description": text, "facts": [{"kind": "table", "table": "orders", "name": "", "value": ""}], "intent": ""}


class DemoApiTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет получение уточняющего вопроса после HTTP сообщения."""

    async def test_message_updates_server_draft_after_receipt(self):
        with tempfile.TemporaryDirectory() as path:
            app = create_app(DemoService(FileDrafts(path), Dialog(), MockTools()))
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                draft = (await client.post("/api/drafts")).json()
                await client.post(f"/api/drafts/{draft['id']}/messages", json={"event_id": "turn-8", "expected_version": 0, "text": "Витрина заказов"})
                for _ in range(20):
                    saved = (await client.get(f"/api/drafts/{draft['id']}")).json()
                    if saved["state"]["question"] == "Из какой таблицы нужны данные?":
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(saved["state"]["question"], "Из какой таблицы нужны данные?")

    async def test_reconnect_replays_event_after_last_identifier(self):
        with tempfile.TemporaryDirectory() as path:
            drafts = FileDrafts(path)
            service = DemoService(drafts, Dialog(), MockTools())
            draft = await service.create()
            await drafts.commit(draft["id"], 0, draft["state"], [{"type": "question", "data": {"text": "Первый"}}, {"type": "question", "data": {"text": "Второй"}}])
            stream = stream_events(service, draft["id"], 1, await service.snapshot(draft["id"]))
            event = await asyncio.wait_for(anext(stream), 1)
            await stream.aclose()
            self.assertEqual(event.split("\n", 1)[0], "id: 2")

    def test_journal_filter_excludes_older_events(self):
        entry = {"turn": "turn-8", "stage": "sources", "tool": "", "kind": "message", "outcome": "saved", "time": "2026-12-27T09:00:00+00:00"}
        filters = {"turn": "turn-8", "stage": "", "tool": "", "kind": "", "outcome": "", "since": "2026-12-28T00:00:00+00:00", "until": ""}
        self.assertFalse(matches(entry, filters))
