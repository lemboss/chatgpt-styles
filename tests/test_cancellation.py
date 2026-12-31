import asyncio
import json
import tempfile
import unittest

from httpx import ASGITransport, AsyncClient

from server import create_app, stream_events
from workflow.demo_rules import empty
from workflow.demo_service import DemoService, MockTools
from workflow.demo_storage import Conflict, FileDrafts
from workflow.operation_runner import CancellationReport
from workflow.turns import interrupt, now


FACTS = [
    {"kind": "table", "table": "orders", "name": "", "value": ""},
    {"kind": "schema", "table": "orders", "name": "", "value": "sales"},
    {"kind": "attribute", "table": "orders", "name": "id", "value": "bigint"},
    {"kind": "key", "table": "orders", "name": "id", "value": "ключ"},
    {"kind": "partition", "table": "orders", "name": "", "value": "нет"},
    {"kind": "subscription", "table": "orders", "name": "", "value": "feed"},
]
CONFIRM = {"description": "Витрина заказов", "facts": FACTS, "intent": "confirm_sources"}


class BlockingDialog:
    local_only = True

    def __init__(self):
        self.started = asyncio.Event()
        self.stopped = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0

    async def generate_title(self, text):
        return "Витрина заказов"

    async def generate_reply(self, state):
        return "Какие сведения добавим?"

    async def interpret(self, text, state):
        self.calls += 1
        self.started.set()
        try:
            await self.release.wait()
        finally:
            self.stopped.set()
        return {"description": text, "facts": [], "intent": ""}


class LateDialog(BlockingDialog):
    local_only = False

    async def interpret(self, text, state):
        self.calls += 1
        if self.calls == 1:
            self.started.set()
            try:
                await self.release.wait()
            except asyncio.CancelledError:
                self.stopped.set()
                await self.release.wait()
        return {"description": text, "facts": [], "intent": ""}


class BlockingTools:
    local_only = True

    def __init__(self):
        self.started = asyncio.Event()
        self.stopped = asyncio.Event()
        self.calls = []

    async def run(self, action, state):
        self.calls.append(action["id"])
        self.started.set()
        try:
            await asyncio.Event().wait()
        finally:
            self.stopped.set()


class RemoteTools:
    """Идентификатор задания становится известен уже после запроса отмены."""

    def __init__(self):
        self.started = asyncio.Event()
        self.allow_external = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = []
        self.cancellations = []

    async def start(self, action, state, report_started):
        self.calls.append(action["id"])
        self.started.set()
        try:
            await self.allow_external.wait()
        except asyncio.CancelledError:
            await self.allow_external.wait()
        await report_started("external-secret")
        await self.release.wait()
        return {"id": action["id"], "summary": "Поздний отчёт"}

    async def cancel(self, action_id, external_id):
        self.cancellations.append((action_id, external_id))
        if external_id is None:
            self.allow_external.set()
            return CancellationReport("cancel_requested")
        self.release.set()
        return CancellationReport("cancelled")

    async def status(self, action_id, external_id):
        return CancellationReport("cancel_requested")


class UnstoppableTools:
    def __init__(self):
        self.started = asyncio.Event()
        self.calls = 0

    async def run(self, action, state):
        self.calls += 1
        self.started.set()
        await asyncio.Event().wait()


async def wait_state(service, identifier, check):
    async def poll():
        while True:
            document = await service.snapshot(identifier)
            if check(document["state"]):
                return document
            await asyncio.sleep(0.01)
    return await asyncio.wait_for(poll(), 4)


def operation(state, turn, kind):
    return next(item for item in state["actions"].values() if item["turn"] == turn and item["kind"] == kind)


class CancellationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.drafts = FileDrafts(self.directory.name)

    async def make_service(self, dialog=None, tools=None):
        service = DemoService(self.drafts, dialog or BlockingDialog(), tools or MockTools())
        self.addAsyncCleanup(service.close)
        draft = await service.create()
        return service, draft["id"]

    async def test_cancel_before_model_starts_and_duplicate_message_does_not_restart(self):
        dialog = BlockingDialog()
        service, identifier = await self.make_service(dialog)
        await service.receive(identifier, "turn", 0, "Описание")
        receipt = await service.cancel_turn(identifier, "turn", "stop")
        repeated = await service.cancel_turn(identifier, "turn", "stop")
        self.assertEqual(receipt, repeated)
        await service.receive(identifier, "turn", 0, "Описание")
        await service.schedule_message(identifier, "turn")
        await service.interpret(identifier, "turn")
        state = (await service.snapshot(identifier))["state"]
        self.assertEqual(dialog.calls, 0)
        self.assertEqual(state["turns"]["turn"]["status"], "interrupted")
        self.assertEqual(operation(state, "turn", "model")["status"], "cancelled")

    async def test_stops_running_model_and_allows_next_message(self):
        dialog = BlockingDialog()
        service, identifier = await self.make_service(dialog)
        await service.receive(identifier, "turn", 0, "Первое")
        await service.schedule_message(identifier, "turn")
        await asyncio.wait_for(dialog.started.wait(), 2)
        await service.cancel_turn(identifier, "turn", "stop")
        await asyncio.wait_for(dialog.stopped.wait(), 2)
        saved = await wait_state(service, identifier, lambda state: operation(state, "turn", "model")["status"] == "cancelled")
        self.assertEqual(saved["state"]["task"], "")
        self.assertEqual(saved["state"]["messages"][0]["status"], "interrupted")
        dialog.release.set()
        await service.receive(identifier, "new", saved["version"], "Второе")
        await service.schedule_message(identifier, "new")
        saved = await wait_state(service, identifier, lambda state: state["turns"]["new"]["status"] == "completed")
        self.assertEqual(saved["state"]["task"], "Второе")

    async def test_followup_steers_active_turn_without_waiting_for_completion(self):
        dialog = BlockingDialog()
        service, identifier = await self.make_service(dialog)
        await service.receive(identifier, "old", 0, "Первое")
        await service.schedule_message(identifier, "old")
        await asyncio.wait_for(dialog.started.wait(), 2)
        saved = await service.snapshot(identifier)
        await service.receive(identifier, "new", saved["version"], "Второе", steer_turn="old")
        state = (await service.snapshot(identifier))["state"]
        self.assertEqual([state["turns"]["old"]["status"], state["turns"]["new"]["status"]], ["steered", "active"])

    async def test_followup_rejects_stale_active_turn(self):
        service, identifier = await self.make_service()
        await service.receive(identifier, "old", 0, "Первое")
        saved = await service.snapshot(identifier)
        with self.assertRaises(Conflict):
            await service.receive(identifier, "new", saved["version"], "Второе", steer_turn="different")

    async def test_followup_stops_previous_model_task(self):
        dialog = BlockingDialog()
        service, identifier = await self.make_service(dialog)
        await service.receive(identifier, "old", 0, "Первое")
        await service.schedule_message(identifier, "old")
        await asyncio.wait_for(dialog.started.wait(), 2)
        saved = await service.snapshot(identifier)
        await service.receive(identifier, "new", saved["version"], "Второе", steer_turn="old")
        await asyncio.wait_for(dialog.stopped.wait(), 2)
        saved = await wait_state(service, identifier, lambda state: operation(state, "old", "model")["status"] == "cancelled")
        self.assertEqual(saved["state"]["turns"]["new"]["status"], "active")

    async def test_late_model_result_cannot_overwrite_new_turn(self):
        dialog = LateDialog()
        service, identifier = await self.make_service(dialog)
        await service.receive(identifier, "old", 0, "Старые сведения")
        await service.schedule_message(identifier, "old")
        await asyncio.wait_for(dialog.started.wait(), 2)
        await service.cancel_turn(identifier, "old", "stop")
        await asyncio.wait_for(dialog.stopped.wait(), 2)
        saved = await wait_state(service, identifier, lambda state: operation(state, "old", "model")["status"] == "cancel_unconfirmed")
        await service.receive(identifier, "new", saved["version"], "Новые сведения")
        await service.schedule_message(identifier, "new")
        await wait_state(service, identifier, lambda state: state["turns"]["new"]["status"] == "completed")
        dialog.release.set()
        saved = await wait_state(service, identifier, lambda state: operation(state, "old", "model")["status"] == "finished_after_interrupt")
        self.assertEqual(saved["state"]["task"], "Новые сведения")
        self.assertFalse(any(message.get("turn") == "old" and message["role"] == "assistant" for message in saved["state"]["messages"]))

    async def test_cancel_tool_after_user_message_is_already_done(self):
        tools = BlockingTools()
        service, identifier = await self.make_service(tools=tools)
        await service.command(identifier, "profile", 0, CONFIRM)
        await asyncio.wait_for(tools.started.wait(), 2)
        before = (await service.snapshot(identifier))["state"]
        self.assertEqual(before["messages"][0]["status"], "done")
        await service.cancel_turn(identifier, "profile", "stop")
        await asyncio.wait_for(tools.stopped.wait(), 2)
        saved = await wait_state(service, identifier, lambda state: operation(state, "profile", "profiling")["status"] == "cancelled")
        self.assertEqual(saved["state"]["tables"], before["tables"])
        self.assertTrue(saved["state"]["confirmed"])
        self.assertIsNone(saved["state"]["pending"])
        self.assertIsNone(saved["state"]["profile"])
        self.assertEqual(len(tools.calls), 1)

    async def test_remote_cancel_before_external_id_is_reported(self):
        tools = RemoteTools()
        service, identifier = await self.make_service(tools=tools)
        await service.command(identifier, "profile", 0, CONFIRM)
        await asyncio.wait_for(tools.started.wait(), 2)
        await service.cancel_turn(identifier, "profile", "stop")
        saved = await wait_state(service, identifier, lambda state: operation(state, "profile", "profiling")["status"] in ("cancelled", "finished_after_interrupt"))
        self.assertIn((tools.calls[0], None), tools.cancellations)
        self.assertIn((tools.calls[0], "external-secret"), tools.cancellations)
        self.assertIsNone(saved["state"]["profile"])
        self.assertEqual(len(tools.calls), 1)
        # Техническая корреляция хранится, но не попадает в снимок или SSE.
        self.assertEqual(operation(saved["state"], "profile", "profiling")["external_id"], "external-secret")
        app = create_app(service)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(f"/api/drafts/{identifier}")
            self.assertNotIn("external-secret", response.text)
        stream = stream_events(service, identifier, None, saved)
        self.assertNotIn("external-secret", await anext(stream))
        await stream.aclose()

    async def test_recover_persisted_cancel_without_restart(self):
        tools = BlockingTools()
        state = empty("old-draft")
        await self.drafts.create("old-draft", state)
        # Сохраняем действие, не передавая его исполнителю.
        service = DemoService(self.drafts, BlockingDialog(), tools)
        await service.receive("old-draft", "turn", 0, "Задача")
        document = await service.snapshot("old-draft")
        state = document["state"]
        operation(state, "turn", "model")["status"] = "running"
        records = interrupt(state, "turn", now())
        await self.drafts.commit("old-draft", document["version"], state, records)
        dialog = BlockingDialog()
        recovered = DemoService(self.drafts, dialog, tools)
        self.addAsyncCleanup(recovered.close)
        await recovered.recover()
        saved = await wait_state(recovered, "old-draft", lambda state: operation(state, "turn", "model")["status"] == "cancelled")
        self.assertEqual(dialog.calls, 0)
        self.assertEqual(saved["state"]["turns"]["turn"]["status"], "interrupted")

    async def test_finished_turn_cancel_is_noop_and_command_id_cannot_be_reused(self):
        dialog = BlockingDialog()
        dialog.release.set()
        service, identifier = await self.make_service(dialog)
        await service.receive(identifier, "done", 0, "Задача")
        await service.interpret(identifier, "done")
        before = await service.snapshot(identifier)
        receipt = await service.cancel_turn(identifier, "done", "cancel-event")
        self.assertEqual(receipt["version"], before["version"])
        saved = await service.snapshot(identifier)
        self.assertEqual(saved["state"], before["state"])
        await service.receive(identifier, "new", saved["version"], "Уточнение")
        with self.assertRaises(Conflict):
            await service.cancel_turn(identifier, "new", "cancel-event")

    async def test_only_target_draft_is_cancelled(self):
        dialog = BlockingDialog()
        service, first = await self.make_service(dialog)
        second = (await service.create())["id"]
        await service.receive(first, "one", 0, "Первое")
        await service.receive(second, "two", 0, "Второе")
        await service.schedule_message(first, "one")
        await service.schedule_message(second, "two")
        await asyncio.wait_for(dialog.started.wait(), 2)
        await service.cancel_turn(first, "one", "stop")
        self.assertEqual((await service.snapshot(second))["state"]["turns"]["two"]["status"], "active")
        dialog.release.set()
        saved = await wait_state(service, second, lambda state: state["turns"]["two"]["status"] == "completed")
        self.assertEqual(saved["state"]["task"], "Второе")

    async def test_unknown_external_cancellation_blocks_conflicting_assembly(self):
        tools = UnstoppableTools()
        service = DemoService(self.drafts, BlockingDialog(), tools)
        self.addAsyncCleanup(service.close)
        state = empty("assembly")
        state.update(task="Витрина", tables={"orders": {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}},
                     confirmed=True, profile={"id": "profile"}, profile_accepted=True,
                     prototype={"id": "proto"}, algorithm_accepted=True, physical={"id": "physical"})
        await self.drafts.create("assembly", state)
        await service.command("assembly", "build", 0, {"target": "mart"})
        await asyncio.wait_for(tools.started.wait(), 2)
        await service.cancel_turn("assembly", "build", "stop")
        saved = await wait_state(service, "assembly", lambda state: operation(state, "build", "assembly")["status"] == "cancel_unconfirmed")
        await service.command("assembly", "retry", saved["version"], {"target": "mart"})
        state = (await service.snapshot("assembly"))["state"]
        self.assertIsNone(state["pending"])
        self.assertEqual(tools.calls, 1)
        self.assertEqual(state["clarification"]["reasons"], [{"code": "ASSEMBLY_CANCELLATION_PENDING"}])

    async def test_http_cancel_and_sse_replay(self):
        dialog = BlockingDialog()
        service, identifier = await self.make_service(dialog)
        app = create_app(service)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(f"/api/drafts/{identifier}/messages", json={"event_id": "turn", "expected_version": 0, "text": "Первая задача"})
            await asyncio.wait_for(dialog.started.wait(), 2)
            before = await wait_state(service, identifier, lambda state: operation(state, "turn", "title")["status"] == "succeeded")
            endpoint = f"/api/drafts/{identifier}/turns/turn/cancel"
            response = await client.post(endpoint, json={"event_id": "stop"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), (await client.post(endpoint, json={"event_id": "stop"})).json())
            self.assertEqual((await client.post(f"/api/drafts/{identifier}/turns/missing/cancel", json={"event_id": "stop2"})).status_code, 404)
            saved = await wait_state(service, identifier, lambda state: operation(state, "turn", "model")["status"] == "cancelled")
            self.assertEqual((await client.get(f"/api/drafts/{identifier}")).json()["state"]["turns"]["turn"]["status"], "interrupted")
            stream = stream_events(service, identifier, len(before["events"]), saved)
            payload = json.loads((await asyncio.wait_for(anext(stream), 1)).split("data: ", 1)[1])
            self.assertEqual(payload["type"], "turn_interrupted")
            await stream.aclose()

    async def test_http_followup_steers_active_turn(self):
        dialog = BlockingDialog()
        service, identifier = await self.make_service(dialog)
        app = create_app(service)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(f"/api/drafts/{identifier}/messages", json={"event_id": "old", "expected_version": 0, "text": "Первое"})
            await asyncio.wait_for(dialog.started.wait(), 2)
            saved = await service.snapshot(identifier)
            response = await client.post(f"/api/drafts/{identifier}/messages", json={"event_id": "new", "expected_version": saved["version"], "text": "Второе", "steer_turn_id": "old"})
            self.assertEqual(response.status_code, 200)

    async def test_recover_remote_cancel_with_persisted_external_identifier(self):
        from workflow.demo_rules import decide
        from workflow.turns import add_tool, begin_turn

        state = empty("external-draft")
        begin_turn(state, "turn", now())
        decision = decide(state, CONFIRM, "turn")
        state = decision["state"]
        pending = decision["action"]
        add_tool(state, pending)
        state["actions"][pending["id"]].update(status="running", external_id="external-secret")
        interrupt(state, "turn", now())
        await self.drafts.create("external-draft", state)
        tools = RemoteTools()
        recovered = DemoService(self.drafts, BlockingDialog(), tools)
        self.addAsyncCleanup(recovered.close)
        await recovered.recover()
        await wait_state(recovered, "external-draft", lambda state: operation(state, "turn", "profiling")["status"] == "cancelled")
        self.assertEqual(tools.calls, [])
        self.assertEqual(tools.cancellations, [(pending["id"], "external-secret")])

    async def test_recheck_turn_when_atomic_commit_loses_race(self):
        class ConcurrentStop(FileDrafts):
            async def commit(self, identifier, expected, state, records, receipt="", fingerprint="", journal=()):
                if state and state.get("task") == "Задача" and any(event["type"] == "clarification_required" for event in records):
                    # Имитация независимой записи между вычислением решения и CAS.
                    current = await self.load(identifier)
                    if current["state"]["turns"]["turn"]["status"] == "active":
                        updated = current["state"]
                        events = interrupt(updated, "turn", now())
                        await super().commit(identifier, expected, updated, events)
                return await super().commit(identifier, expected, state, records, receipt, fingerprint, journal)

        dialog = BlockingDialog()
        dialog.release.set()
        service = DemoService(ConcurrentStop(self.directory.name), dialog, MockTools())
        self.addAsyncCleanup(service.close)
        identifier = (await service.create())["id"]
        await service.receive(identifier, "turn", 0, "Задача")
        await service.interpret(identifier, "turn")
        state = (await service.snapshot(identifier))["state"]
        self.assertEqual(state["turns"]["turn"]["status"], "interrupted")
        self.assertEqual(operation(state, "turn", "model")["status"], "finished_after_interrupt")
        self.assertEqual(state["task"], "")

    async def test_cancel_followup_preserves_committed_parent_result(self):
        class ChainTools(BlockingTools):
            async def run(self, action, state):
                if action["stage"] == "physical":
                    self.calls.append(action["id"])
                    return {"id": action["id"], "input_signature": action["signature"], "summary": "Физическая модель готова"}
                return await super().run(action, state)

        tools = ChainTools()
        service = DemoService(self.drafts, BlockingDialog(), tools)
        self.addAsyncCleanup(service.close)
        state = empty("chain")
        state.update(task="Витрина", tables={"orders": {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}},
                     confirmed=True, profile={"id": "profile"}, profile_accepted=True,
                     prototype={"id": "proto"}, target="mart")
        await self.drafts.create("chain", state)
        await service.command("chain", "turn", 0, {"intent": "accept_algorithm", "artifact_id": "proto"})
        await asyncio.wait_for(tools.started.wait(), 2)
        state = (await service.snapshot("chain"))["state"]
        parent = operation(state, "turn", "physical")
        child = operation(state, "turn", "assembly")
        self.assertEqual(parent["status"], "succeeded")
        self.assertEqual(child["parent_action_id"], parent["id"])
        await service.cancel_turn("chain", "turn", "stop")
        saved = await wait_state(service, "chain", lambda state: operation(state, "turn", "assembly")["status"] == "cancelled")
        self.assertEqual(saved["state"]["physical"]["id"], parent["id"])
        self.assertEqual(operation(saved["state"], "turn", "physical")["status"], "succeeded")
        self.assertIsNone(saved["state"]["result"])
        self.assertEqual(len(tools.calls), 2)
