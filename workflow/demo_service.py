"""Приём сообщений и выполнение демонстрационного сценария витрины."""

import asyncio
import json
import logging
import re
import time
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from typing import final
from uuid import uuid4

from workflow.attachments import metadata
from workflow.cancellation_events import OperationCancellationReported
from workflow.clarifications import activity, gaps, reason, requires, restore
from workflow.demo_model import ChatTitle, Reply, structured
from workflow.demo_rules import ask, complete, decide, empty, signature
from workflow.demo_storage import Conflict
from workflow.operation_runner import CancellationReport, OperationRunner
from workflow.turns import (
    CANCELLING, IN_FLIGHT, active, active_turn, add_action, add_tool, begin_turn,
    cancellation_outcome, conversation_status, finish_turn, interrupt, model_action, now, public_state, queued_action, busy_resource,
)


def grounded(proposal, text, state, attachments=()):
    proposal = deepcopy(proposal)
    evidence = "\n".join([text, *(item["text"] for item in attachments)])
    explicit = bool(re.search(r"\b(таблиц\w*|источник\w*|table|tables|source\w*)\b", evidence, re.IGNORECASE)) or requires(state, "MISSING_TABLE")
    literal = structured(text) is not None
    names = set(state["tables"])
    names.update(fact["table"] for fact in proposal.get("facts", []) if explicit and mentioned(evidence, fact["table"]))
    if attachments:
        # Документ — только источник сведений: не может подтвердить этап, удалить факты или запустить команду.
        proposal.update(intent="", target="", depth=None, artifact_id="", revision="")
        proposal["facts"] = [fact for fact in proposal.get("facts", []) if fact.get("operation", "upsert") == "upsert"]
    proposal["facts"] = [fact for fact in proposal.get("facts", []) if allowed(fact, evidence, names, explicit, literal and not attachments)]
    proposal["description"] = description(proposal, text, state, literal)
    return proposal


def description(proposal, text, state, literal):
    if not state["task"] and proposal.get("description"):
        return "" if text.strip().casefold() in ("еще раз", "ещё раз", "повтори", "retry") or literal else text.strip()
    if state["task"] and not re.search(r"\b(измени|поменяй|исправь|обнови)\b.{0,40}\b(описани\w*|задач\w*|витрин\w*)\b", text, re.IGNORECASE):
        return ""
    return proposal.get("description", "")


def mentioned(text, value):
    return bool(value and re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text, re.IGNORECASE))


def allowed(fact, text, names, explicit, literal):
    if fact["table"] not in names:
        return False
    if literal:
        return True
    if fact["kind"] == "table":
        return explicit and mentioned(text, fact["table"])
    if fact["kind"] in ("schema", "subscription", "partition"):
        return mentioned(text, fact["value"])
    return fact["kind"] in ("attribute", "key", "relation") and mentioned(text, fact["name"])


def command_text(proposal):
    if proposal.get("intent"):
        return {"confirm_sources": "Подтвердить источники", "continue_profile": "Продолжить после профилирования", "accept_algorithm": "Принять алгоритм", "revise_algorithm": "Исправить алгоритм"}[proposal["intent"]]
    if proposal.get("target"):
        return "Сохранить имя целевой таблицы"
    if proposal.get("facts"):
        return "Изменить сведения об источниках"
    if proposal.get("description"):
        return "Изменить описание задачи"
    return "Продолжить работу"


def assistant(state, turn, reply, technical=False):
    message = {"id": str(uuid4()), "role": "assistant", "text": reply, "turn": turn, "status": "completed"}
    if technical:
        message["technical"] = True
    elif requires(state, "CONFIRM_SOURCES"):
        message["sources"] = deepcopy(state["tables"])
    state["messages"].append(message)
    return {"type": "assistant_message", "data": {"text": reply, "turn_id": turn}}


def linked(source):
    document = deepcopy(source)
    state = document["state"]
    restore(state)
    state.pop("question_position", None)
    questions = [event for event in document["events"] if event["type"] == "question"]
    users = [message["id"] for message in state["messages"] if message["role"] == "user"]
    index = 0
    for item in state["progress"]:
        if item.get("turn"):
            continue
        if item["text"] == "Разбираю сообщение" and users:
            item["turn"] = users[-1]
            continue
        # Старые записи связываем с сохранённым событием, не разбирая формулировку.
        for offset in range(index, len(questions)):
            event = questions[offset]
            if event["data"].get("text") == item["text"]:
                item["turn"] = event["data"]["turn"]
                item["text"] = "Уточняю сведения"
                index = offset + 1
                break
    return document


def record(draft, turn, stage, kind, outcome, action="", source="process", tool="", duration=0, attempt=0, code=""):
    entry = {"time": datetime.now(timezone.utc).isoformat(), "draft": draft, "turn": turn, "stage": stage, "kind": kind, "outcome": outcome, "action": action, "source": source, "tool": tool, "duration_ms": duration, "attempt": attempt, "code": code}
    logging.getLogger("workflow").info(json.dumps(entry, ensure_ascii=False))
    return entry


def clarification_journal(identifier, state, turn):
    clarification = state.get("clarification")
    if not clarification or clarification["turn"] != turn:
        return []
    return [record(identifier, turn, state["phase"], "clarification_required", "waiting_user", code=item["code"])
            for item in clarification["reasons"]]


def duplicate(document, turn, fingerprint):
    if turn not in document["receipts"]:
        return {}
    if document["receipts"][turn]["fingerprint"] != fingerprint:
        raise Conflict("Turn identifier was reused with different content")
    return document["receipts"][turn]


@final
class MockTools:
    """Возвращает устойчивые демонстрационные результаты для четырёх этапов."""

    local_only = True

    async def run(self, action, state):
        await asyncio.sleep(0.1)
        stage = action["stage"]
        identifier = action["id"]
        if stage == "profiling":
            return {"id": identifier, "input_signature": action["signature"], "summary": "Демонстрационный отчёт: источники доступны"}
        if stage == "prototype":
            algorithm = "Объединить согласованные источники и сформировать витрину"
            if state["revision"]:
                algorithm += f". Учтена правка: {state['revision']}"
            return {"id": identifier, "input_signature": action["signature"], "algorithm": algorithm, "summary": "Демонстрационный прототип готов"}
        if stage == "physical":
            return {"id": identifier, "input_signature": action["signature"], "summary": "Демонстрационная физическая модель готова"}
        return {"id": identifier, "input_signature": action["signature"], "target": state["target"], "summary": "Демонстрационная итоговая запись создана"}


@dataclass
class Change:
    """Решение одного прикладного события; сохраняется единым commit."""

    state: dict | None
    events: list = field(default_factory=list)
    journal: list = field(default_factory=list)
    receipt: str = ""
    fingerprint: str = ""


def user_message(state, turn):
    return next((message for message in state["messages"] if message["id"] == turn and message["role"] == "user"), None)


def state_event(state):
    return {"type": "state", "data": {"state": public_state(state)}}


def queue_reply(state, turn, parent=None):
    add_action(state, str(uuid4()), turn, "reply", parent=parent)
    state["activity"] = "Формулирую ответ"
    state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})


def apply_next(decision, turn, parent=None, summary=""):
    state = decision["state"]
    if decision["action"]:
        add_tool(state, decision["action"], parent)
    elif state.get("clarification") and state["clarification"]["turn"] == turn:
        queue_reply(state, turn, parent)
        return
    else:
        finish_turn(state, turn, "completed", now())
    # Только фактический статус запуска/результат инструмента, не вопрос.
    if summary or decision["action"]:
        decision["events"].append(assistant(state, turn, summary or state["activity"], technical=True))


def rejected_proposal(state, code, turn):
    items = [reason(code)]
    if code == "SOURCES_INCOMPLETE":
        items.extend(gaps(state))
    return ask(state, items, state["phase"], [], turn, code)


def operation_key(draft, action):
    return draft, action["turn"], action["id"]


def current_version(document, expected):
    if document["version"] == expected:
        return True
    if expected > document["version"]:
        return False
    # Параллельное название не меняет ни данные, ни допустимость команды.
    title_events = {"title_started", "title_updated", "title_failed"}
    revisions = {}
    for event in document["events"]:
        if event["version"] > expected:
            revisions.setdefault(event["version"], set()).add(event["type"])
    return len(revisions) == document["version"] - expected and all(
        kinds <= title_events | {"state"} and bool(kinds & title_events)
        for kinds in revisions.values()
    )


def action_allowed(state, item):
    if item["kind"] == "title":
        # Служебное название не удерживает основной ход в active.
        return state["turns"].get(item["turn"], {}).get("status") in ("active", "completed", "failed")
    return active(state, item["turn"])


def model_context_signature(state):
    keys = ("phase", "question", "clarification", "task", "tables", "confirmed", "depth", "target",
            "profile", "profile_accepted", "prototype", "algorithm_accepted", "physical", "result", "revision")
    context = {key: state[key] for key in keys}
    if requires(state, "ASSEMBLY_CANCELLATION_PENDING") or requires(state, "ASSEMBLY_RETRY_AVAILABLE"):
        context["assembly_busy"] = busy_resource(state, state["target"])
    return sha256(json.dumps(context, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class TurnNotFound(Exception):
    """Запрошенный ход не принадлежит черновику."""


@final
class DemoService:
    """Единственный координатор исполняемого демонстрационного сценария."""

    __slots__ = ("_drafts", "_dialog", "_tools", "_runner")

    def __init__(self, drafts, dialog, tools):
        self._drafts = drafts
        self._dialog = dialog
        self._tools = tools
        self._runner = OperationRunner()

    async def advance(self, event):
        return await event.advance(self)

    async def create(self):
        identifier = str(uuid4())
        return await self._drafts.create(identifier, empty(identifier))

    async def list(self):
        drafts = await self._drafts.list()
        return [{"id": item["id"], "title": item["state"]["title"], "phase": item["state"]["phase"],
                 "version": item["version"], **conversation_status(item["state"])} for item in drafts]

    async def snapshot(self, identifier):
        return linked(await self._drafts.load(identifier))

    async def _change(self, identifier, decide_change):
        async with self._runner.gate(identifier):
            saved, _ = await self._change_locked(identifier, decide_change)
            return saved

    async def _change_locked(self, identifier, decide_change):
        """Повторно проверяет решение при конфликте, не перезаписывает старыми данными."""
        for attempt in range(5):
            current = await self.snapshot(identifier)
            change = decide_change(current)
            if change is None:
                return current, False
            if change.state is not None:
                change.events.append(state_event(change.state))
            try:
                saved = await self._drafts.commit(
                    identifier, current["version"], change.state, change.events,
                    change.receipt, change.fingerprint, change.journal,
                )
                return saved, True
            except Conflict:
                if attempt == 4:
                    raise

    async def receive(self, identifier, turn, expected, text, attachments=(), steer_turn=""):
        if not text.strip() and not attachments:
            raise ValueError("Message cannot be empty")
        content = json.dumps([text, [item["id"] for item in attachments]], ensure_ascii=False) if attachments else text
        fingerprint = sha256(content.encode()).hexdigest()

        def change(document):
            receipt = duplicate(document, turn, fingerprint)
            state = deepcopy(document["state"])
            if receipt:
                # Только явный повтор обычной ошибки разбора; interrupted необратим.
                message = user_message(state, turn)
                if (not message or message["status"] != "error"
                        or message.get("retry_reply")
                        or state["turns"].get(turn, {}).get("status") != "failed"):
                    return None
                if active_turn(state):
                    raise Conflict("Another turn is active")
                message["status"] = "pending"
                begin_turn(state, turn, now())
                add_action(state, str(uuid4()), turn, "model", fingerprint)
                state["activity"] = "Повторяю разбор сообщения"
                return Change(state, journal=[record(identifier, turn, state["phase"], "message_retry", "saved")])
            if not current_version(document, expected):
                raise Conflict("Draft version has changed or another turn is active")
            previous = active_turn(state)
            if previous and previous != steer_turn:
                raise Conflict("Another turn is active")
            if steer_turn and not previous and steer_turn not in state["turns"]:
                raise Conflict("Steered turn was not found")
            events = interrupt(state, previous, now(), "steered") if previous else []
            begin_turn(state, turn, now())
            add_action(state, str(uuid4()), turn, "model", fingerprint)
            if not any(message["role"] == "user" for message in state["messages"]):
                add_action(state, str(uuid4()), turn, "title", fingerprint)
            message = {"id": turn, "role": "user", "text": text, "status": "pending"}
            if attachments:
                message["attachments"] = deepcopy(attachments)
            state["messages"].append(message)
            state["activity"] = "Разбираю сообщение"
            state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
            return Change(state, events + [{"type": "user_message", "data": {"id": turn, "text": text, "attachments": [metadata(item) for item in attachments]}}],
                          [record(identifier, turn, state["phase"], "message_received", "saved")], turn, fingerprint)

        saved = await self._change(identifier, change)
        if steer_turn and saved["state"]["turns"].get(steer_turn, {}).get("status") == "steered":
            self._schedule_cancellations(identifier, saved["state"], steer_turn)
        return saved["receipts"][turn]

    async def schedule_message(self, identifier, turn):
        state = (await self.snapshot(identifier))["state"]
        title = queued_action(state, turn, "title")
        if title and action_allowed(state, title):
            self._schedule_title(identifier, title)
        action = model_action(state, turn)
        if active(state, turn) and action:
            self._runner.launch(("execute", *operation_key(identifier, action)),
                                lambda: self.interpret(identifier, turn))

    def _schedule_tool(self, identifier, pending):
        if pending:
            self._runner.launch(("execute", identifier, pending["turn"], pending["id"]),
                                lambda: self.run(identifier, pending))

    async def _begin(self, identifier, action_id, factory, pending=None):
        """Резервирует операцию и регистрирует рабочую задачу под общей секцией допуска."""
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"].get(action_id)
            if not item or not action_allowed(state, item) or item["status"] != "queued":
                return None
            if pending and (state["pending"] != pending or pending["signature"] != signature(state, pending["stage"])):
                item.update(status="failed", code="STALE_INPUT")
                finish_turn(state, item["turn"], "failed", now(), "STALE_INPUT")
                if state["pending"] and state["pending"]["id"] == action_id:
                    state["pending"] = None
                return Change(state, journal=[record(identifier, item["turn"], item["kind"], "tool_result", "stale", action_id, code="STALE_INPUT")])
            if item["kind"] == "reply" and requires(state, "ASSEMBLY_CANCELLATION_PENDING") and not busy_resource(state, state["target"]):
                state["clarification"]["reasons"] = [reason("ASSEMBLY_RETRY_AVAILABLE")]
            if item["kind"] in ("model", "reply"):
                item["signature"] = model_context_signature(state)
            # Для удалённого адаптера starting сохраняется до подтверждения external_id.
            item["status"] = "starting" if pending and hasattr(self._tools, "start") else "running"
            item["attempt"] = 1
            item["max_attempts"] = 3 if item["kind"] in ("model", "reply") or (pending and getattr(self._tools, "local_only", False)) else 1
            kind = "tool_started" if pending else {"reply": "reply_started", "title": "title_started"}.get(item["kind"], "model_started")
            events = [{"type": "job_progress", "data": {"stage": item["kind"], "status": "Выполняется", "turn_id": item["turn"], "action_id": action_id}}] if pending else []
            if item["kind"] == "title":
                events.append({"type": "title_started", "data": {"turn_id": item["turn"]}})
            journal = [record(identifier, item["turn"], state["phase"], kind, "started", action_id, tool=item["kind"], attempt=1)]
            return Change(state, events, journal)

        async with self._runner.gate(identifier):
            saved, changed = await self._change_locked(identifier, change)
            item = saved["state"]["actions"].get(action_id)
            if not changed or not item or item["status"] not in IN_FLIGHT:
                return None
            key = operation_key(identifier, item)
            task = self._runner.start(key, lambda: self._invoke(identifier, factory, saved["state"], item))
            return key, task

    async def _invoke(self, identifier, factory, state, item):
        for attempt in range(1, item["max_attempts"] + 1):
            try:
                return await factory(state, item)
            except (ConnectionError, TimeoutError) as error:
                if attempt == item["max_attempts"]:
                    raise
                if not await self._retry(identifier, item["id"], attempt, error):
                    raise asyncio.CancelledError from error
                await asyncio.sleep(0.2 * attempt)

    async def _retry(self, identifier, action_id, attempt, error):
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"].get(action_id)
            if not item or not action_allowed(state, item) or item["status"] not in IN_FLIGHT or item.get("attempt") != attempt:
                return None
            item["attempt"] = attempt + 1
            state["activity"] = f"Внутренний компонент недоступен. Попытка {item['attempt']} из {item['max_attempts']}"
            state["progress"].append({"turn": item["turn"], "stage": state["phase"], "text": state["activity"]})
            return Change(state, journal=[record(identifier, item["turn"], state["phase"], "component_retry", "scheduled", action_id, tool=item["kind"], attempt=item["attempt"], code=type(error).__name__)])

        state = (await self._change(identifier, change))["state"]
        item = state["actions"].get(action_id)
        return bool(item and action_allowed(state, item) and item["status"] in IN_FLIGHT and item.get("attempt") == attempt + 1)

    def _schedule_title(self, identifier, item):
        return self._runner.launch(("execute", *operation_key(identifier, item)),
                                   lambda: self._generate_title(identifier, item["id"]))

    async def _generate_title(self, identifier, action_id):
        async def invoke(state, item):
            message = user_message(state, item["turn"])
            text = message["text"] or "Вложения: " + ", ".join(item["name"] for item in message.get("attachments", []))
            return ChatTitle(title=await self._dialog.generate_title(text)).title

        work = await self._begin(identifier, action_id, invoke)
        if not work:
            return
        key, task = work
        try:
            title = await task
            await self._title_finished(identifier, action_id, title)
        except asyncio.CancelledError:
            return
        except Exception as error:
            await self._title_finished(identifier, action_id, code=type(error).__name__)
        finally:
            self._runner.release(key, task)

    async def _title_finished(self, identifier, action_id, title="", code=""):
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"][action_id]
            if not action_allowed(state, item):
                return self._late(identifier, state, item)
            if item["status"] not in IN_FLIGHT:
                return None
            item.update(status="failed" if code else "succeeded", code=code)
            events = [{"type": "title_failed", "data": {}}] if code else [{"type": "title_updated", "data": {"title": title}}]
            if not code:
                state["title"] = title
            return Change(state, events, [record(identifier, item["turn"], state["phase"],
                                                 "title_finished", item["status"], action_id, tool="title", code=code)])

        await self._change(identifier, change)

    async def interpret(self, identifier, turn, attempt=0):
        current = await self.snapshot(identifier)
        action = model_action(current["state"], turn)
        if not action:
            return

        async def invoke(state, item):
            return await self._dialog.interpret(user_message(state, item["turn"])["text"], state)

        work = await self._begin(identifier, action["id"], invoke)
        if not work:
            return
        key, task = work
        try:
            proposal = await task
            await self._interpreted(identifier, action["id"], proposal)
        except asyncio.CancelledError:
            # Прерывание рабочей задачи не является ошибкой обработки.
            return
        except Exception as error:
            await self._failed(identifier, action["id"], error)
        finally:
            self._runner.release(key, task)

    async def _interpreted(self, identifier, action_id, proposal):
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"][action_id]
            turn = item["turn"]
            if not active(state, turn):
                return self._late(identifier, state, item)
            if item["status"] not in IN_FLIGHT:
                return None
            message = user_message(state, turn)
            if item["signature"] != model_context_signature(state):
                item.update(status="failed", code="MODEL_CONTEXT_CHANGED")
                finish_turn(state, turn, "failed", now(), "MODEL_CONTEXT_CHANGED")
                message["status"] = "error"
                error_text = "Черновик изменился во время разбора. Повторите отправку"
                state["activity"] = "Разбор сообщения остановлен"
                state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
                event = assistant(state, turn, error_text, technical=True)
                return Change(state, [{"type": "error", "data": {"text": error_text}}, event],
                              [record(identifier, turn, state["phase"], "model_result", "outdated", action_id, code="MODEL_CONTEXT_CHANGED")])
            message["status"] = "done"
            item["status"] = "succeeded"
            decision = decide(state, grounded(proposal, message["text"], state, message.get("attachments", [])), turn)
            if decision["state"] is state:
                decision = rejected_proposal(state, decision["code"], turn)
            apply_next(decision, turn, action_id)
            state = decision["state"]
            journal = [record(identifier, turn, state["phase"], "intent_proposed", proposal.get("intent", "") or "facts", action_id, source="model"),
                       record(identifier, turn, state["phase"], "intent_checked", decision["code"], decision["action"]["id"] if decision["action"] else action_id)]
            journal.extend(clarification_journal(identifier, state, turn))
            return Change(state, decision["events"], journal)

        saved = await self._change(identifier, change)
        followup = self._schedule_followup(identifier, saved["state"], action_id)
        if followup:
            await followup

    def _schedule_followup(self, identifier, state, parent):
        pending = state["pending"]
        if pending and active(state, pending["turn"]):
            item = state["actions"].get(pending["id"])
            if item and item["status"] == "queued" and item["parent_action_id"] == parent:
                self._schedule_tool(identifier, pending)
        turn = active_turn(state)
        item = queued_action(state, turn, "reply") if turn else None
        if item and item["parent_action_id"] == parent:
            return self._schedule_reply(identifier, item)
        return None

    def _schedule_reply(self, identifier, item):
        return self._runner.launch(("execute", *operation_key(identifier, item)),
                                   lambda: self._generate_reply(identifier, item["id"]))

    async def _generate_reply(self, identifier, action_id):
        async def invoke(state, item):
            return Reply(text=await self._dialog.generate_reply(state)).text

        work = await self._begin(identifier, action_id, invoke)
        if not work:
            return
        key, task = work
        try:
            reply = await task
            await self._reply_ready(identifier, action_id, reply)
        except asyncio.CancelledError:
            return
        except Exception as error:
            await self._failed(identifier, action_id, error)
        finally:
            self._runner.release(key, task)

    async def _reply_ready(self, identifier, action_id, reply):
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"][action_id]
            turn = item["turn"]
            if not active(state, turn):
                return self._late(identifier, state, item)
            if item["status"] not in IN_FLIGHT:
                return None
            if (item["signature"] != model_context_signature(state)
                    or (state.get("clarification") or {}).get("turn") != turn):
                return self._reply_failure(identifier, state, item, "MODEL_CONTEXT_CHANGED")
            item["status"] = "succeeded"
            state["question"] = reply
            state["activity"] = activity(state["clarification"]["reasons"], state["phase"])
            finish_turn(state, turn, "completed", now())
            events = [{"type": "question", "data": {"text": reply, "turn": turn,
                       "reasons": state["clarification"]["reasons"]}}, assistant(state, turn, reply)]
            journal = [record(identifier, turn, state["phase"], "reply_finished", "success", action_id, tool="reply")]
            return Change(state, events, journal)

        await self._change(identifier, change)

    def _reply_failure(self, identifier, state, item, code):
        turn = item["turn"]
        item.update(status="failed", code=code)
        finish_turn(state, turn, "failed", now(), code)
        message = user_message(state, turn)
        if message:
            message.update(status="error", retry_reply=True)
        state["question"] = ""
        state["activity"] = "Не удалось сформулировать ответ"
        state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
        text = "Не удалось сформулировать ответ" + (f" после {item['attempt']} попыток" if item.get("attempt", 1) > 1 else "") + ". Повторите генерацию"
        events = [{"type": "error", "data": {"text": text}}, assistant(state, turn, text, technical=True)]
        return Change(state, events, [record(identifier, turn, state["phase"], "reply_failed", "error", item["id"], code=code)])

    async def retry_reply(self, identifier, turn, event, expected):
        fingerprint = "retry-reply:" + sha256(turn.encode()).hexdigest()

        def change(document):
            if duplicate(document, event, fingerprint):
                return None
            state = deepcopy(document["state"])
            if turn not in state["turns"]:
                raise TurnNotFound(turn)
            message = user_message(state, turn)
            if (not current_version(document, expected) or active_turn(state)
                    or state["turns"][turn]["status"] != "failed"
                    or not message or not message.get("retry_reply")
                    or (state.get("clarification") or {}).get("turn") != turn
                    or next((m["id"] for m in reversed(state["messages"]) if m["role"] == "user"), None) != turn):
                raise Conflict("Reply cannot be retried")
            begin_turn(state, turn, now())
            message.update(status="done", retry_reply=False)
            queue_reply(state, turn)
            return Change(state, journal=[record(identifier, turn, state["phase"], "reply_retry", "saved")],
                          receipt=event, fingerprint=fingerprint)

        saved = await self._change(identifier, change)
        if active(saved["state"], turn):
            self._schedule_followup(identifier, saved["state"], None)
        return saved["receipts"][event]

    async def command(self, identifier, turn, expected, proposal):
        fingerprint = sha256(json.dumps(proposal, sort_keys=True).encode()).hexdigest()

        def change(document):
            if duplicate(document, turn, fingerprint):
                return None
            state = deepcopy(document["state"])
            if not current_version(document, expected) or active_turn(state):
                raise Conflict("Draft version has changed or another turn is active")
            begin_turn(state, turn, now())
            decision = decide(state, proposal, turn)
            if decision["state"] is state:
                raise ValueError(decision["code"])
            state = decision["state"]
            state["messages"].append({"id": turn, "role": "user", "text": command_text(proposal), "status": "done"})
            apply_next(decision, turn)
            journal = [record(identifier, turn, state["phase"], "command_checked", decision["code"],
                              decision["action"]["id"] if decision["action"] else "")]
            journal.extend(clarification_journal(identifier, state, turn))
            return Change(state, decision["events"], journal, turn, fingerprint)

        saved = await self._change(identifier, change)
        if active(saved["state"], turn):
            self._schedule_followup(identifier, saved["state"], None)
        return saved["receipts"][turn]

    async def run(self, identifier, pending):
        started = time.monotonic()

        async def invoke(state, item):
            # start — контракт внешнего адаптера; run оставлен для локального демо.
            if hasattr(self._tools, "start"):
                async def report_started(external_id):
                    control = self._runner.launch(
                        ("external", identifier, item["turn"], item["id"], external_id),
                        lambda: self._external_started(identifier, item["id"], external_id),
                    )
                    await asyncio.shield(control)
                return await self._tools.start(pending, state, report_started)
            return await self._tools.run(pending, state)

        work = await self._begin(identifier, pending["id"], invoke, pending)
        if not work:
            return
        key, task = work
        try:
            result = await task
            await self._finish(identifier, pending, result, started)
        except asyncio.CancelledError:
            return
        except Exception as error:
            await self._failed(identifier, pending["id"], error)
        finally:
            self._runner.release(key, task)

    async def _finish(self, identifier, pending, result, started):
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"][pending["id"]]
            turn = item["turn"]
            if not active(state, turn):
                return self._late(identifier, state, item)
            if item["status"] not in IN_FLIGHT:
                return None
            decision = complete(state, pending, result)
            elapsed = round((time.monotonic() - started) * 1000)
            if decision["code"] == "STALE_JOB":
                item.update(status="failed", code="STALE_INPUT")
                finish_turn(state, turn, "failed", now(), "STALE_INPUT")
                if state["pending"] and state["pending"]["id"] == item["id"]:
                    state["pending"] = None
                return Change(state, [{"type": "job_stale", "data": {"stage": item["kind"], "turn_id": turn}}],
                              [record(identifier, turn, item["kind"], "tool_result", "stale", item["id"], code="STALE_INPUT")])
            state = decision["state"]
            state["actions"][item["id"]]["status"] = "succeeded"
            apply_next(decision, turn, item["id"], result["summary"])
            journal = [record(identifier, turn, item["kind"], "tool_finished", "success", item["id"], tool=item["kind"], duration=elapsed, attempt=1)]
            journal.extend(clarification_journal(identifier, state, turn))
            return Change(state, decision["events"], journal)

        saved = await self._change(identifier, change)
        followup = self._schedule_followup(identifier, saved["state"], pending["id"])
        if followup:
            await followup

    def _late(self, identifier, state, item):
        if state["turns"][item["turn"]]["status"] != "interrupted":
            return None
        events = cancellation_outcome(state, item["id"], "finished_after_interrupt", "TURN_INTERRUPTED")
        return Change(state, events, [record(identifier, item["turn"], state["phase"], "late_result", "ignored", item["id"], tool=item["kind"], code="TURN_INTERRUPTED")])

    async def _failed(self, identifier, action_id, error):
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"][action_id]
            turn = item["turn"]
            if not active(state, turn):
                # Сетевая ошибка после отмены не доказывает остановку внешней операции.
                if state["turns"][turn]["status"] == "interrupted":
                    return Change(state, journal=[record(identifier, turn, state["phase"], "late_failure", "ignored", action_id, code=type(error).__name__)])
                return None
            if item["status"] not in IN_FLIGHT:
                return None
            if item["kind"] == "reply":
                return self._reply_failure(identifier, state, item, type(error).__name__)
            item.update(status="failed", code=type(error).__name__)
            finish_turn(state, turn, "failed", now(), item["code"])
            if item["kind"] == "model":
                user_message(state, turn)["status"] = "error"
                text = ("Для обработки сообщения не настроен ключ GigaChat"
                                     if str(error) == "GigaChat authorization key is missing"
                                     else "Не удалось разобрать сообщение" + (f" после {item['attempt']} попыток" if item.get("attempt", 1) > 1 else "") + ". Повторите отправку")
                state["activity"] = "Разбор сообщения остановлен"
            else:
                if state["pending"] and state["pending"]["id"] == action_id:
                    state["pending"] = None
                text = "Этап завершился ошибкой" + (f" после {item['attempt']} попыток" if item.get("attempt", 1) > 1 else "") + ". Повторите действие"
                state["activity"] = "Выполнение действия остановлено"
            state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
            events = [{"type": "error", "data": {"text": text}}, assistant(state, turn, text, technical=True)]
            return Change(state, events, [record(identifier, turn, state["phase"], "model_failed" if item["kind"] == "model" else "tool_failed", "error", action_id, code=item["code"])])

        await self._change(identifier, change)

    async def cancel_turn(self, identifier, turn, event, reason="user"):
        control = self._runner.launch(
            ("accept_cancel", identifier, turn, event),
            lambda: self._accept_cancel(identifier, turn, event, reason),
            log_errors=False,
        )
        return await asyncio.shield(control)

    async def _accept_cancel(self, identifier, turn, event, reason):
        fingerprint = "cancel:" + sha256(turn.encode()).hexdigest()

        def change(document):
            if duplicate(document, event, fingerprint):
                return None
            state = deepcopy(document["state"])
            if turn not in state["turns"]:
                raise TurnNotFound(turn)
            if not active(state, turn):
                return Change(None, receipt=event, fingerprint=fingerprint)
            events = interrupt(state, turn, now(), reason)
            journal = [record(identifier, turn, state["phase"], "turn_interrupted", "interrupted", code=reason)]
            for entry in events[1:]:
                data = entry["data"]
                if "action_id" in data:
                    journal.append(record(identifier, turn, state["phase"], entry["type"], data["status"], data["action_id"]))
            return Change(state, events, journal, event, fingerprint)

        saved = await self._change(identifier, change)
        self._schedule_cancellations(identifier, saved["state"], turn)
        return saved["receipts"][event]

    def _schedule_cancellations(self, identifier, state, turn=None, include_unconfirmed=False):
        statuses = CANCELLING if include_unconfirmed else ("cancel_requested",)
        for action in state["actions"].values():
            if action["status"] in statuses and (turn is None or action["turn"] == turn):
                self._schedule_cancel(identifier, action)

    def _schedule_cancel(self, identifier, action, rerun=False):
        self._runner.launch(("cancel", *operation_key(identifier, action)),
                            lambda: self._reconcile(identifier, action["id"]), rerun=rerun)

    async def _external_started(self, identifier, action_id, external_id):
        if not isinstance(external_id, str) or not external_id:
            raise ValueError("External identifier is required")

        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"][action_id]
            if item["external_id"] == external_id:
                return None
            item["external_id"] = external_id
            if active(state, item["turn"]) and item["status"] in IN_FLIGHT:
                item["status"] = "running"
            elif state["turns"][item["turn"]]["status"] == "interrupted" and item["status"] != "finished_after_interrupt":
                # Идентификатор мог стать известен уже после запроса отмены.
                item.update(status="cancel_requested", code="")
            return Change(state, journal=[record(identifier, item["turn"], state["phase"], "external_job_registered", item["status"], action_id)])

        saved = await self._change(identifier, change)
        item = saved["state"]["actions"][action_id]
        if item["status"] == "cancel_requested":
            self._schedule_cancel(identifier, item, rerun=True)

    async def _cancel_attempt(self, identifier, action_id):
        def change(document):
            state = deepcopy(document["state"])
            item = state["actions"][action_id]
            if item["status"] not in CANCELLING:
                return None
            item["cancel_attempts"] += 1
            return Change(state, journal=[record(identifier, item["turn"], state["phase"], "cancel_attempt", "requested", action_id, attempt=item["cancel_attempts"])])

        return (await self._change(identifier, change))["state"]["actions"][action_id]

    async def _adapter_report(self, identifier, adapter, action, local, retry=False):
        if getattr(adapter, "local_only", False):
            status = {"cancelled": "cancelled", "missing": "cancelled", "finished": "finished_after_interrupt"}.get(local, "cancel_unconfirmed")
            return CancellationReport(status, "" if status != "cancel_unconfirmed" else "LOCAL_TIMEOUT")
        method_name = "status" if retry and hasattr(adapter, "status") else "cancel"
        method = getattr(adapter, method_name, None)
        if method is None:
            return CancellationReport("cancel_unconfirmed", "CANCEL_UNSUPPORTED")
        key = ("cancel_rpc", *operation_key(identifier, action), method_name, action["external_id"])
        task = self._runner.launch(key, lambda: method(action["id"], action["external_id"]), log_errors=False)
        try:
            done, _ = await asyncio.wait({task}, timeout=2)
            if not done:
                task.cancel()
                return CancellationReport("cancel_unconfirmed", "CANCEL_TIMEOUT")
            if task.cancelled():
                return CancellationReport("cancel_unconfirmed", "CANCEL_TIMEOUT")
            report = task.result()
            if not isinstance(report, CancellationReport):
                raise ValueError("Adapter must return CancellationReport")
            return report
        except Exception:
            return CancellationReport("cancel_unconfirmed", "CANCEL_FAILED")

    async def cancellation_report(self, identifier, event, action_id, external_id, report):
        fingerprint = "cancel-report:" + sha256(json.dumps([action_id, external_id, report.status, report.code, report.external_id]).encode()).hexdigest()

        def change(document):
            if duplicate(document, event, fingerprint):
                return None
            state = deepcopy(document["state"])
            item = state["actions"][action_id]
            if item["status"] not in CANCELLING:
                return None
            if item["external_id"] != external_id and report.external_id != item["external_id"]:
                # Сверка была отправлена до появления идентификатора; повторить для него.
                return None
            if report.external_id and not item["external_id"]:
                item["external_id"] = report.external_id
            events = cancellation_outcome(state, item["id"], report.status, report.code)
            if not events and item["external_id"] == external_id:
                return None
            journal = [record(identifier, item["turn"], state["phase"], "action_cancel_outcome", report.status, item["id"], code=report.code)]
            return Change(state, events, journal, event, fingerprint)

        return (await self._change(identifier, change))["state"]["actions"][action_id]

    async def _reconcile(self, identifier, action_id):
        item = (await self.snapshot(identifier))["state"]["actions"][action_id]
        if item["status"] not in CANCELLING:
            return
        key = operation_key(identifier, item)
        adapter = self._dialog if item["kind"] in ("model", "reply", "title") else self._tools
        local = await self._runner.stop(key)
        last_target = None
        previous = None
        for attempt in range(3):
            before = await self._cancel_attempt(identifier, action_id)
            if before["status"] not in CANCELLING:
                return
            # Если появился внешний идентификатор, отправить адресную отмену заново.
            retry = attempt > 0 and before["external_id"] == last_target and previous.code not in ("CANCEL_TIMEOUT", "CANCEL_FAILED")
            report = await self._adapter_report(identifier, adapter, before, local, retry)
            last_target = before["external_id"]
            previous = report
            if attempt == 2 and report.status == "cancel_requested":
                report = CancellationReport("cancel_unconfirmed", "CANCEL_TIMEOUT", report.external_id)
            item = await self.advance(OperationCancellationReported(
                identifier, str(uuid4()), before["id"], before["external_id"], report,
            ))
            if item["status"] not in CANCELLING:
                return
            if report.code == "CANCEL_UNSUPPORTED" and item["external_id"] == before["external_id"]:
                return
            if getattr(adapter, "local_only", False):
                local = await self._runner.stop(key, signal=False)
            if attempt < 2:
                await asyncio.sleep(0.15)
        if item["external_id"] != last_target and item["status"] in CANCELLING:
            self._schedule_cancel(identifier, item, rerun=True)

    async def recover(self):
        for document in await self._drafts.list():
            identifier = document["id"]
            state = await self._recover_active(identifier)
            for turn, item in state["turns"].items():
                if item["status"] == "active":
                    await self.schedule_message(identifier, turn)
                    reply = queued_action(state, turn, "reply")
                    if reply:
                        self._schedule_reply(identifier, reply)
                elif item["status"] in ("completed", "failed"):
                    title = queued_action(state, turn, "title")
                    if title:
                        self._schedule_title(identifier, title)
            pending = state["pending"]
            if pending and active(state, pending["turn"]):
                self._schedule_tool(identifier, pending)
            self._schedule_cancellations(identifier, state, include_unconfirmed=True)

    async def _recover_active(self, identifier):
        def change(document):
            state = deepcopy(document["state"])
            changed = False
            events = []
            for item in state["actions"].values():
                if not action_allowed(state, item) or item["status"] not in IN_FLIGHT:
                    continue
                if item["kind"] in ("model", "reply", "title") or getattr(self._tools, "local_only", False):
                    # Модель не применяет предметные результаты сама; MockTools локален.
                    item["status"] = "queued"
                else:
                    # Не повторять внешний запуск с неизвестным исходом.
                    events.extend(interrupt(state, item["turn"], now(), "unknown_external_start"))
                changed = True
            return Change(state, events) if changed else None

        return (await self._change(identifier, change))["state"]

    async def close(self):
        await self._runner.shutdown()
