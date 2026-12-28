"""Приём сообщений и выполнение демонстрационного сценария витрины."""

import asyncio
import json
import logging
import re
import time
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from typing import final
from uuid import uuid4

from workflow.demo_model import structured
from workflow.demo_rules import activity, complete, decide, empty, gaps, position
from workflow.demo_storage import Conflict


SOURCE_ANSWERS = {
    "Назовите хотя бы одну исходную таблицу": ". Описание задачи сохранено. Название витрины вы сможете выбрать позже; сейчас укажите точное имя таблицы, из которой нужно брать данные",
    "Укажите ключ таблицы ": ". Поля таблицы сохранены, но ключ среди них не указан. Выберите предложенное поле или напишите сами, какое поле либо сочетание полей образует ключ",
    "Укажите название подписки таблицы ": ". Для профилирования требуется точное название подписки. Выберите предложенный вариант, если он верен, или напишите своё название",
    "Укажите партицию таблицы ": ". Если партиционирования нет, ответьте «нет»",
    "Укажите атрибуты и их типы для таблицы ": ". Перечислите поля с типами или вставьте описание таблицы в формате JSON",
    "Укажите схему таблицы ": ". Используйте точное название схемы из источника данных",
}
OTHER_ANSWERS = {
    "Проверьте и подтвердите сведения об источниках": ". Проверьте собранные таблицы, поля, ключи и подписки, затем подтвердите их для запуска профилирования",
    "Отчёт профилирования готов. Продолжить или исправить источники?": " Просмотрите отчёт и выберите «Продолжить», если сведения об источниках верны. При необходимости исправьте их в диалоге",
    "Алгоритм готов. Принять его или предложить правку?": " Просмотрите алгоритм ниже. Вы можете принять его или описать, что нужно изменить",
    "Укажите имя целевой таблицы": ". Здесь можно выбрать любое подходящее название витрины; ранее заданное описание задачи его не ограничивает",
}


def grounded(proposal, text, state):
    proposal = deepcopy(proposal)
    prompt = state["question"]
    explicit = bool(re.search(r"\b(таблиц\w*|источник\w*|table|tables|source\w*)\b", text, re.IGNORECASE)) or prompt == "Назовите хотя бы одну исходную таблицу"
    literal = structured(text) is not None
    names = set(state["tables"])
    names.update(fact["table"] for fact in proposal.get("facts", []) if explicit and mentioned(text, fact["table"]))
    proposal["facts"] = [fact for fact in proposal.get("facts", []) if allowed(fact, text, names, explicit, literal)]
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


def answer(state):
    question = state.get("question", "")
    remaining = gaps(state)
    extra = ". Также нужны: " + "; ".join(item.removeprefix("Укажите ").removeprefix("Назовите ") for item in remaining[1:]) if remaining and remaining[0] == question and len(remaining) > 1 else ""
    for prefix, suffix in SOURCE_ANSWERS.items():
        if question.startswith(prefix):
            return question + suffix + extra
    return question + OTHER_ANSWERS.get(question, "") or "Данные сохранены. Выполняется следующий этап"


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


def assistant(state, turn, reply):
    state["question_position"] = position(state)
    message = {"id": str(uuid4()), "role": "assistant", "text": reply, "turn": turn}
    if state["question"] == "Проверьте и подтвердите сведения об источниках":
        message["sources"] = deepcopy(state["tables"])
    state["messages"].append(message)


def linked(source):
    document = deepcopy(source)
    document["state"]["question_position"] = position(document["state"])
    questions = [event for event in document["events"] if event["type"] == "question"]
    users = [message["id"] for message in document["state"]["messages"] if message["role"] == "user"]
    index = 0
    for item in document["state"]["progress"]:
        if item.get("turn"):
            continue
        if item["text"] == "Разбираю сообщение" and users:
            item["turn"] = users[-1]
            continue
        index = associate(item, questions, index)
    return document


def associate(item, questions, index):
    for offset in range(index, len(questions)):
        event = questions[offset]
        if event["data"]["text"] == item["text"]:
            item["turn"] = event["data"]["turn"]
            item["text"] = activity(item["text"], item["stage"])
            return offset + 1
    return index


def record(draft, turn, stage, kind, outcome, action="", source="process", tool="", duration=0, attempt=0, code=""):
    entry = {"time": datetime.now(timezone.utc).isoformat(), "draft": draft, "turn": turn, "stage": stage, "kind": kind, "outcome": outcome, "action": action, "source": source, "tool": tool, "duration_ms": duration, "attempt": attempt, "code": code}
    logging.getLogger("workflow").info(json.dumps(entry, ensure_ascii=False))
    return entry


def duplicate(document, turn, fingerprint):
    if turn not in document["receipts"]:
        return {}
    if document["receipts"][turn]["fingerprint"] != fingerprint:
        raise Conflict("Turn identifier was reused with different content")
    return document["receipts"][turn]


def completion(identifier, action, result, decision, started, attempt):
    if decision["code"] == "STALE_JOB":
        return [{"type": "job_stale", "data": {"stage": action["stage"]}}], [record(identifier, action["turn"], action["stage"], "tool_result", "stale", action["id"], tool=action["stage"], duration=round((time.monotonic() - started) * 1000), attempt=attempt, code="STALE_INPUT")]
    reply = answer(decision["state"]) if decision["state"].get("question") else result["summary"]
    assistant(decision["state"], action["turn"], reply)
    decision["events"].extend([{"type": "assistant_message", "data": {"text": reply}}, {"type": "state", "data": {"state": decision["state"]}}])
    return decision["events"], [record(identifier, action["turn"], action["stage"], "tool_finished", "success", action["id"], tool=action["stage"], duration=round((time.monotonic() - started) * 1000), attempt=attempt)]


@final
class MockTools:
    """Возвращает устойчивые демонстрационные результаты для четырёх этапов."""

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


@final
class DemoService:
    """Сохраняет ходы и продвигает черновик по проверенным решениям."""

    __slots__ = ("_drafts", "_dialog", "_tools", "_tasks")

    def __init__(self, drafts, dialog, tools):
        self._drafts = drafts
        self._dialog = dialog
        self._tools = tools
        self._tasks = set()

    def launch(self, coroutine):
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def create(self):
        identifier = str(uuid4())
        return await self._drafts.create(identifier, empty(identifier))

    async def list(self):
        drafts = await self._drafts.list()
        return [{"id": item["id"], "title": item["state"]["title"], "phase": item["state"]["phase"], "version": item["version"]} for item in drafts]

    async def snapshot(self, identifier):
        return linked(await self._drafts.load(identifier))

    async def receive(self, identifier, turn, expected, text):
        if not text.strip():
            raise ValueError("Message cannot be empty")
        document = await self.snapshot(identifier)
        fingerprint = sha256(text.encode()).hexdigest()
        receipt = duplicate(document, turn, fingerprint)
        if receipt:
            return receipt
        if document["version"] != expected:
            raise Conflict("Draft version has changed")
        state = deepcopy(document["state"])
        state["messages"].append({"id": turn, "role": "user", "text": text, "status": "pending"})
        state["activity"] = "Разбираю сообщение"
        state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
        journal = [record(identifier, turn, state["phase"], "message_received", "saved")]
        saved = await self._drafts.commit(identifier, expected, state, [{"type": "user_message", "data": {"id": turn, "text": text}}, {"type": "state", "data": {"state": state}}], turn, fingerprint, journal)
        return saved["receipts"][turn]

    async def interpret(self, identifier, turn, attempt=0):
        document = await self.snapshot(identifier)
        message = next((item for item in document["state"]["messages"] if item["id"] == turn), None)
        if not message or message["status"] == "done":
            return
        try:
            proposal = await self._dialog.interpret(message["text"], document["state"])
        except Exception as error:
            await self._model_failure(identifier, turn, error)
            return
        current = await self.snapshot(identifier)
        if current["version"] != document["version"]:
            if attempt < 2:
                return await self.interpret(identifier, turn, attempt + 1)
            await self._outdated(identifier, turn, current)
            return
        await self._interpreted(identifier, turn, current, message, proposal)

    async def _model_failure(self, identifier, turn, error):
        document = await self.snapshot(identifier)
        state = deepcopy(document["state"])
        next(item for item in state["messages"] if item["id"] == turn)["status"] = "error"
        state["question"] = "Для обработки сообщения не настроен ключ GigaChat" if str(error) == "GigaChat authorization key is missing" else "Не удалось разобрать сообщение. Повторите отправку"
        state["activity"] = "Разбор сообщения остановлен"
        state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
        assistant(state, turn, state["question"])
        journal = [record(identifier, turn, state["phase"], "model_failed", "error", code=type(error).__name__)]
        await self._drafts.commit(identifier, document["version"], state, [{"type": "error", "data": {"text": state["question"]}}, {"type": "assistant_message", "data": {"text": state["question"]}}, {"type": "state", "data": {"state": state}}], journal=journal)

    async def _outdated(self, identifier, turn, current):
        state = deepcopy(current["state"])
        next(item for item in state["messages"] if item["id"] == turn)["status"] = "error"
        state["question"] = "Черновик изменился во время разбора. Повторите отправку"
        state["activity"] = "Разбор сообщения остановлен"
        state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
        assistant(state, turn, state["question"])
        await self._drafts.commit(identifier, current["version"], state, [{"type": "error", "data": {"text": state["question"]}}, {"type": "assistant_message", "data": {"text": state["question"]}}, {"type": "state", "data": {"state": state}}], journal=[record(identifier, turn, state["phase"], "model_result", "outdated")])

    async def _interpreted(self, identifier, turn, current, message, proposal):
        state = deepcopy(current["state"])
        next(item for item in state["messages"] if item["id"] == turn)["status"] = "done"
        decision = decide(state, grounded(proposal, message["text"], state), turn)
        if decision["code"] in ("CONFLICTING_FACTS", "SOURCE_FACT_INVALID", "INTENT_INVALID", "PROFILE_NOT_CURRENT", "PROTOTYPE_NOT_CURRENT", "REVISION_EMPTY", "SOURCES_INCOMPLETE"):
            decision["state"] = state
            decision["state"]["question"] = "Уточните противоречивые или устаревшие сведения"
            decision["state"]["activity"] = "Проверка сообщения остановлена"
            decision["state"]["progress"].append({"turn": turn, "stage": state["phase"], "text": decision["state"]["activity"]})
            decision["events"] = [{"type": "error", "data": {"text": decision["state"]["question"]}}]
        reply = answer(decision["state"])
        assistant(decision["state"], turn, reply)
        decision["events"].append({"type": "assistant_message", "data": {"text": reply}})
        decision["events"].append({"type": "state", "data": {"state": decision["state"]}})
        journal = [record(identifier, turn, decision["state"]["phase"], "intent_proposed", proposal.get("intent", "") or "facts", source="model"), record(identifier, turn, decision["state"]["phase"], "intent_checked", decision["code"], decision["action"]["id"] if decision["action"] else "")]
        await self._drafts.commit(identifier, current["version"], decision["state"], decision["events"], journal=journal)
        if decision["action"]:
            self.launch(self.run(identifier, decision["action"]))

    async def command(self, identifier, turn, expected, proposal):
        document = await self.snapshot(identifier)
        fingerprint = sha256(json.dumps(proposal, sort_keys=True).encode()).hexdigest()
        receipt = duplicate(document, turn, fingerprint)
        if receipt:
            return receipt
        if document["version"] != expected:
            raise Conflict("Draft version has changed")
        decision = decide(document["state"], proposal, turn)
        if decision["state"] is document["state"]:
            raise ValueError(decision["code"])
        decision["state"]["messages"].append({"id": turn, "role": "user", "text": command_text(proposal), "status": "done"})
        reply = answer(decision["state"])
        assistant(decision["state"], turn, reply)
        decision["events"].extend([{"type": "assistant_message", "data": {"text": reply}}, {"type": "state", "data": {"state": decision["state"]}}])
        journal = [record(identifier, turn, decision["state"]["phase"], "command_checked", decision["code"], decision["action"]["id"] if decision["action"] else "")]
        saved = await self._drafts.commit(identifier, expected, decision["state"], decision["events"], turn, fingerprint, journal)
        if decision["action"]:
            self.launch(self.run(identifier, decision["action"]))
        return saved["receipts"][turn]

    async def run(self, identifier, action):
        started = time.monotonic()
        document = await self._start(identifier, action)
        if not document:
            return
        try:
            result = await self._tools.run(action, document["state"])
        except Exception:
            await self._fail(identifier, action, started)
            return
        await self._finish(identifier, action, result, started)

    async def _start(self, identifier, action):
        for attempt in range(1, 4):
            document = await self.snapshot(identifier)
            if document["state"]["pending"] != action:
                return {}
            journal = [record(identifier, action["turn"], action["stage"], "tool_started", "started", action["id"], tool=action["stage"], attempt=attempt)]
            try:
                await self._drafts.commit(identifier, document["version"], document["state"], [{"type": "job_progress", "data": {"stage": action["stage"], "status": "Выполняется"}}], journal=journal)
                return document
            except Conflict:
                if attempt == 3:
                    raise

    async def _fail(self, identifier, action, started):
        current = await self.snapshot(identifier)
        state = deepcopy(current["state"])
        if state["pending"] == action:
            state["pending"] = None
            state["question"] = "Этап завершился ошибкой. Повторите действие"
            state["activity"] = "Выполнение действия остановлено"
            state["progress"].append({"turn": action["turn"], "stage": state["phase"], "text": state["activity"]})
            assistant(state, action["turn"], state["question"])
            await self._drafts.commit(identifier, current["version"], state, [{"type": "error", "data": {"text": state["question"]}}, {"type": "assistant_message", "data": {"text": state["question"]}}, {"type": "state", "data": {"state": state}}], journal=[record(identifier, action["turn"], action["stage"], "tool_failed", "error", action["id"], tool=action["stage"], duration=round((time.monotonic() - started) * 1000), attempt=1, code="MOCK_FAILED")])

    async def _finish(self, identifier, action, result, started):
        for attempt in range(1, 4):
            current = await self.snapshot(identifier)
            decision = complete(current["state"], action, result)
            records, journal = completion(identifier, action, result, decision, started, attempt)
            try:
                await self._drafts.commit(identifier, current["version"], decision["state"], records, journal=journal)
                if decision["action"]:
                    self.launch(self.run(identifier, decision["action"]))
                return
            except Conflict:
                if attempt == 3:
                    raise

    async def recover(self):
        for document in await self._drafts.list():
            for message in document["state"]["messages"]:
                if message["role"] == "user" and message["status"] == "pending":
                    self.launch(self.interpret(document["id"], message["id"]))
            if document["state"]["pending"]:
                self.launch(self.run(document["id"], document["state"]["pending"]))
