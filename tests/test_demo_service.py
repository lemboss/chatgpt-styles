import tempfile
import unittest
import asyncio
from typing import final
from uuid import uuid4

from workflow.demo_rules import decide, empty
from workflow.demo_service import DemoService, MockTools, grounded, linked
from workflow.clarifications import reason
from workflow.demo_storage import Conflict, FileDrafts


class ReplyDialog:
    async def generate_title(self, text):
        return "Витрина заказов"

    async def generate_reply(self, state):
        return "Из каких таблиц будем брать данные?"


class Dialog(ReplyDialog):
    """Возвращает известное предложение вместо сетевого вызова модели."""

    async def interpret(self, text, state):
        return {"description": text, "facts": [{"kind": "table", "table": "orders", "name": "", "value": ""}], "intent": ""}


class FlakyDialog(ReplyDialog):
    """Сначала возвращает ошибку, затем распознаёт то же сообщение."""

    def __init__(self):
        self.calls = 0

    async def interpret(self, text, state):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("Network unavailable")
        return {"description": text, "facts": [], "intent": ""}


class MissingKeyDialog:
    """Сообщает об отсутствии настроенного доступа к модели."""

    async def interpret(self, text, state):
        raise RuntimeError("GigaChat authorization key is missing")


@final
class UnavailableDialog:
    """Временно теряет доступ к модели во время разбора сообщения."""

    def __init__(self, failures, pause=False):
        self.failures = failures
        self.calls = 0
        self.started = asyncio.Event()
        self.resume = asyncio.Event()
        if not pause:
            self.resume.set()

    async def interpret(self, text, state):
        self.calls += 1
        if self.calls <= self.failures:
            raise ConnectionError("Component unavailable")
        if not self.resume.is_set():
            self.started.set()
            await self.resume.wait()
        return {"description": text, "facts": [], "intent": ""}


class ConflictOnceDrafts(FileDrafts):
    """Имитирует одну конкурентную запись при запуске задания."""

    def __init__(self, path):
        super().__init__(path)
        self.failed = False

    async def commit(self, identifier, expected, state, records, receipt="", fingerprint="", journal=()):
        if not self.failed and any(record["type"] == "job_progress" for record in records):
            self.failed = True
            raise Conflict("Concurrent change")
        return await super().commit(identifier, expected, state, records, receipt, fingerprint, journal)


def facts():
    return [
        {"kind": "table", "table": "orders", "name": "", "value": ""},
        {"kind": "schema", "table": "orders", "name": "", "value": "sales"},
        {"kind": "attribute", "table": "orders", "name": "id", "value": "bigint"},
        {"kind": "key", "table": "orders", "name": "id", "value": "ключ"},
        {"kind": "partition", "table": "orders", "name": "", "value": "нет"},
        {"kind": "subscription", "table": "orders", "name": "", "value": "orders_feed"},
    ]


async def ready(service, identifier, name):
    for _ in range(100):
        saved = await service.snapshot(identifier)
        if saved["state"][name] and not any(turn["status"] == "active" for turn in saved["state"]["turns"].values()):
            return saved
        await asyncio.sleep(0.02)
    raise AssertionError(f"{name} cannot become ready")


async def changed(service, identifier, previous):
    for _ in range(100):
        saved = await service.snapshot(identifier)
        if saved["state"]["prototype"] and saved["state"]["prototype"]["id"] != previous and not any(turn["status"] == "active" for turn in saved["state"]["turns"].values()):
            return saved
        await asyncio.sleep(0.02)
    raise AssertionError("prototype cannot change")


async def finalized(service, identifier, saved):
    turn = str(uuid4())
    await service.command(identifier, turn, saved["version"], {"target": "mart_orders"})
    saved = await ready(service, identifier, "result")
    version = saved["version"]
    await service.command(identifier, turn, 0, {"target": "mart_orders"})
    return await service.snapshot(identifier), version


class DemoServiceTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет вопрос после разбора первого сообщения."""

    async def test_first_message_cannot_invent_source_tables(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина заказов")
            await service.interpret(draft["id"], "turn-8")
            saved = await service.snapshot(draft["id"])
            self.assertEqual((saved["state"]["tables"], saved["state"]["question"]), ({}, "Из каких таблиц будем брать данные?"))

    async def test_missing_source_answer_explains_next_step(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина транзакций и платежей")
            await service.interpret(draft["id"], "turn-8")
            saved = await service.snapshot(draft["id"])
            self.assertEqual(saved["state"]["messages"][-1]["text"], "Из каких таблиц будем брать данные?")
            self.assertEqual(saved["state"]["clarification"]["reasons"], [reason("MISSING_TABLE")])

    async def test_first_message_cannot_become_target_name(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина транзакций и платежей")
            saved = await service.snapshot(draft["id"])
            self.assertEqual(saved["state"]["title"], "Новая витрина")

    async def test_received_message_names_active_interpretation(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина заказов")
            saved = await service.snapshot(draft["id"])
            self.assertEqual(saved["state"]["activity"], "Разбираю сообщение")

    async def test_received_action_belongs_to_its_message(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина заказов")
            saved = await service.snapshot(draft["id"])
            self.assertEqual(saved["state"]["progress"][-1]["turn"], "turn-8")

    async def test_confirmation_message_keeps_source_snapshot(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            draft = await service.create()
            facts = [
                {"kind": "schema", "table": "orders", "name": "", "value": "sales"},
                {"kind": "attribute", "table": "orders", "name": "id", "value": "BIGINT"},
                {"kind": "key", "table": "orders", "name": "id", "value": "ключ"},
                {"kind": "partition", "table": "orders", "name": "", "value": "нет"},
                {"kind": "subscription", "table": "orders", "name": "", "value": "orders_feed"},
            ]
            await service.command(draft["id"], "turn-8", 0, {"description": "Витрина заказов", "facts": facts})
            saved = await ready(service, draft["id"], "question")
            self.assertEqual(saved["state"]["messages"][-1]["sources"]["orders"]["schema"], "sales")


class DemoAnswerTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет пояснения и связь ответов с сообщениями."""

    def test_old_question_action_returns_to_its_message(self):
        state = empty("draft-7")
        state["messages"].append({"id": "turn-8", "role": "user", "text": "Заказы", "status": "done"})
        state["progress"].append({"stage": "sources", "text": "Укажите схему таблицы orders"})
        document = {"state": state, "events": [{"type": "question", "data": {"text": "Укажите схему таблицы orders", "turn": "turn-8"}}]}
        self.assertEqual(linked(document)["state"]["progress"][-1], {"stage": "sources", "text": "Уточняю сведения", "turn": "turn-8"})

    def test_unrelated_question_cannot_replace_saved_description(self):
        state = empty("draft-7")
        state["task"] = "Витрина транзакций и платежей"
        proposal = grounded({"description": "Уточните противоречия", "facts": []}, "Что значит уточните?", state)
        self.assertEqual(proposal["description"], "")

    def test_first_description_keeps_user_words(self):
        state = empty("draft-7")
        proposal = grounded({"description": "Для витрины требуется ключ GigaChat", "facts": []}, "витрина платежей и транзакций", state)
        self.assertEqual(proposal["description"], "витрина платежей и транзакций")

    def test_retry_request_cannot_become_task(self):
        state = empty("draft-7")
        proposal = grounded({"description": "Ещё раз", "facts": []}, "еще раз", state)
        self.assertEqual(proposal["description"], "")

    def test_unrelated_question_cannot_add_source_facts(self):
        state = empty("draft-7")
        state["tables"]["transactions"] = {"schema": "", "subscription": "", "attributes": {}, "keys": [], "partition": "", "relations": {}}
        proposal = grounded({"facts": [{"kind": "schema", "table": "transactions", "name": "", "value": "default"}]}, "Что значит уточните?", state)
        self.assertEqual(proposal["facts"], [])

    def test_grounding_uses_reason_not_wording_for_table_response(self):
        state = empty("draft-7")
        state["task"] = "Витрина"
        state["question"] = "Откуда возьмём данные?"
        state["clarification"] = {"turn": "previous", "reasons": [reason("MISSING_TABLE")]}
        proposed = {"facts": [{"kind": "table", "table": "transactions", "name": "", "value": ""}]}
        self.assertEqual(grounded(proposed, "transactions", state)["facts"], proposed["facts"])


class DemoFlowTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет выполнение этапов и восстановление после ошибок."""

    async def test_confirmed_sources_reach_one_final_result(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            draft = await service.create()
            turn = str(uuid4())
            await service.command(draft["id"], turn, 0, {"description": "Витрина заказов", "facts": facts(), "intent": "confirm_sources"})
            saved = await ready(service, draft["id"], "profile")
            await service.command(draft["id"], str(uuid4()), saved["version"], {"intent": "continue_profile", "artifact_id": saved["state"]["profile"]["id"]})
            saved = await ready(service, draft["id"], "prototype")
            previous = saved["state"]["prototype"]["id"]
            report = saved["state"]["profile"]["id"]
            await service.command(draft["id"], str(uuid4()), saved["version"], {"intent": "revise_algorithm", "artifact_id": previous, "revision": "Считать только оплаченные заказы"})
            saved = await changed(service, draft["id"], previous)
            await service.command(draft["id"], str(uuid4()), saved["version"], {"intent": "accept_algorithm", "artifact_id": saved["state"]["prototype"]["id"]})
            saved = await ready(service, draft["id"], "physical")
            saved, previous_version = await finalized(service, draft["id"], saved)
            started = next(entry for entry in saved["journal"] if entry["kind"] == "tool_started")
            self.assertEqual((saved["state"]["phase"], saved["state"]["result"]["target"], started["turn"], saved["state"]["profile"]["id"], "Считать только оплаченные заказы" in saved["state"]["prototype"]["algorithm"], saved["version"]), ("complete", "mart_orders", turn, report, True, previous_version))

    async def test_restart_launches_saved_pending_action(self):
        with tempfile.TemporaryDirectory() as path:
            drafts = FileDrafts(path)
            state = empty("draft-7")
            state["task"] = "Витрина заказов"
            state["tables"]["orders"] = {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}
            draft = await drafts.create("draft-7", state)
            decision = decide(draft["state"], {"intent": "confirm_sources"}, "turn-8")
            await drafts.commit("draft-7", 0, decision["state"], decision["events"])
            service = DemoService(FileDrafts(path), Dialog(), MockTools())
            await service.recover()
            for _ in range(100):
                saved = await service.snapshot("draft-7")
                if saved["state"]["profile"] and saved["state"]["question"]:
                    break
                await asyncio.sleep(0.02)
            self.assertEqual(saved["state"]["profile"]["id"], decision["action"]["id"])

    async def test_model_failure_keeps_message_for_same_identifier_retry(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), FlakyDialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина заказов")
            await service.interpret(draft["id"], "turn-8")
            await service.receive(draft["id"], "turn-8", 0, "Витрина заказов")
            await service.interpret(draft["id"], "turn-8")
            saved = await service.snapshot(draft["id"])
            self.assertEqual([(item["id"], item["status"]) for item in saved["state"]["messages"] if item["role"] == "user"], [("turn-8", "done")])

    async def test_unavailable_model_shows_the_current_attempt(self):
        with tempfile.TemporaryDirectory() as path:
            dialog = UnavailableDialog(1, pause=True)
            service = DemoService(FileDrafts(path), dialog, MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина заказов")
            task = asyncio.create_task(service.interpret(draft["id"], "turn-8"))
            await asyncio.wait_for(dialog.started.wait(), 2)
            saved = await service.snapshot(draft["id"])
            dialog.resume.set()
            await asyncio.wait_for(task, 2)
            self.assertTrue(any("Попытка 2 из 3" in item["text"] for item in saved["state"]["progress"]))

    async def test_unavailable_model_reports_exhausted_attempts(self):
        with tempfile.TemporaryDirectory() as path:
            dialog = UnavailableDialog(3)
            service = DemoService(FileDrafts(path), dialog, MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина заказов")
            await asyncio.wait_for(service.interpret(draft["id"], "turn-8"), 2)
            saved = await service.snapshot(draft["id"])
            self.assertIn("3 попыток", saved["state"]["messages"][-1]["text"])

    async def test_missing_model_key_names_actual_reason(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), MissingKeyDialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина платежей")
            await service.interpret(draft["id"], "turn-8")
            saved = await service.snapshot(draft["id"])
            self.assertIn("ключ GigaChat", saved["state"]["messages"][-1]["text"])

    async def test_model_failure_explains_itself_in_chat(self):
        with tempfile.TemporaryDirectory() as path:
            service = DemoService(FileDrafts(path), MissingKeyDialog(), MockTools())
            draft = await service.create()
            await service.receive(draft["id"], "turn-8", 0, "Витрина платежей")
            await service.interpret(draft["id"], "turn-8")
            saved = await service.snapshot(draft["id"])
            self.assertEqual(saved["state"]["messages"][-1]["role"], "assistant")

    async def test_job_start_retries_a_concurrent_store_conflict(self):
        with tempfile.TemporaryDirectory() as path:
            drafts = ConflictOnceDrafts(path)
            state = empty("draft-7")
            state["task"] = "Витрина"
            state["tables"]["orders"] = {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}
            state["confirmed"] = True
            await drafts.create("draft-7", state)
            decision = decide(state, {}, "turn-8")
            await drafts.commit("draft-7", 0, decision["state"], decision["events"])
            service = DemoService(drafts, Dialog(), MockTools())
            await service.run("draft-7", decision["action"])
            saved = await service.snapshot("draft-7")
            self.assertEqual(saved["state"]["profile"]["id"], decision["action"]["id"])
