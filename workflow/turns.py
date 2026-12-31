"""Жизненный цикл хода и операций независимо от предметных этапов."""

from copy import deepcopy
from datetime import datetime, timezone

from workflow.attachments import metadata
from workflow.clarifications import restore


IN_FLIGHT = ("starting", "running")
CANCELLING = ("cancel_requested", "cancel_unconfirmed")
TERMINAL = ("succeeded", "failed", "cancelled", "finished_after_interrupt")
CANCEL_LABELS = {
    "cancel_requested": "Отменяем задание",
    "cancelled": "Задание остановлено",
    "cancel_unconfirmed": "Не удалось подтвердить остановку",
    "finished_after_interrupt": "Задание завершилось после прерывания; результат не принят",
}


def now():
    return datetime.now(timezone.utc).isoformat()


def active(state, turn):
    return state["turns"].get(turn, {}).get("status") == "active"


def active_turn(state):
    return next((key for key, turn in state["turns"].items() if turn["status"] == "active"), None)


def begin_turn(state, turn, timestamp):
    state["turns"][turn] = {
        "id": turn, "actor_id": "local", "status": "active",
        "started_at": timestamp, "finished_at": None, "reason": "",
    }


def finish_turn(state, turn, status, timestamp, reason=""):
    state["turns"][turn].update(status=status, finished_at=timestamp, reason=reason)


def add_action(state, action_id, turn, kind, signature="", parent=None):
    state["actions"][action_id] = {
        "id": action_id, "turn": turn, "kind": kind, "parent_action_id": parent,
        "signature": signature, "status": "queued", "external_id": None,
        "cancel_attempts": 0, "code": "",
        "resource": state["target"] if kind == "assembly" else "",
    }


def add_tool(state, pending, parent=None):
    add_action(state, pending["id"], pending["turn"], pending["stage"], pending["signature"], parent)


def queued_action(state, turn, kind):
    return next((item for item in state["actions"].values()
                 if item["turn"] == turn and item["kind"] == kind and item["status"] == "queued"), None)


def model_action(state, turn):
    return queued_action(state, turn, "model")


def busy_resource(state, target):
    return any(item["kind"] == "assembly" and item["resource"] == target
               and item["status"] in CANCELLING for item in state["actions"].values())


def action_event(kind, item):
    status = item["status"]
    return {"type": kind, "data": {
        "turn_id": item["turn"], "action_id": item["id"], "status": status,
        "text": CANCEL_LABELS.get(status, ""),
    }}


def interrupt(state, turn, timestamp, reason="user"):
    """Изменяет только переданную копию состояния; не выполняет I/O."""
    if not active(state, turn):
        return []
    finish_turn(state, turn, "steered" if reason == "steered" else "interrupted", timestamp, reason)
    events = [{"type": "turn_interrupted", "data": {"turn_id": turn}}]
    for message in state["messages"]:
        if message["id"] == turn and message["role"] == "user":
            message["status"] = "done" if reason == "steered" else "interrupted"
            if reason == "steered":
                message["steered"] = True
        if message.get("turn") == turn and message.get("status") == "streaming":
            message["status"] = "interrupted"
            events.append({"type": "assistant_interrupted", "data": {"turn_id": turn, "message_id": message["id"]}})
    for item in state["actions"].values():
        if item["turn"] != turn:
            continue
        if item["status"] == "queued":
            item.update(status="cancelled", code="NOT_STARTED")
            events.append(action_event("action_cancel_outcome", item))
        elif item["status"] in IN_FLIGHT:
            item.update(status="cancel_requested", code="")
            events.append(action_event("action_cancel_requested", item))
    pending = state["pending"]
    if pending and pending["turn"] == turn:
        state["pending"] = None
        state["question"] = ""
        state["clarification"] = None
    state["activity"] = "Учитываю новое сообщение" if reason == "steered" else "Ответ прерван"
    state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
    return events


def cancellation_outcome(state, action_id, status, code=""):
    """Терминальный исход не перезаписывается запоздалым подтверждением."""
    item = state["actions"].get(action_id)
    if not item or item["status"] not in CANCELLING:
        return []
    if item["status"] == status and item["code"] == code:
        return []
    item.update(status=status, code=code)
    return [action_event("action_cancel_outcome", item)]


def migrate(state):
    """Дополняет старый формат без повторного запуска завершённых сообщений."""
    restore(state)
    state.pop("question_position", None)
    state.setdefault("turns", {})
    state.setdefault("actions", {})
    pending = state.get("pending")
    for message in state.get("messages", []):
        if message["role"] != "user" or message["id"] in state["turns"]:
            continue
        turn = message["id"]
        begin_turn(state, turn, "")
        if message.get("status") == "pending":
            add_action(state, f"legacy-model:{turn}", turn, "model")
        elif pending and pending["turn"] == turn:
            pass
        else:
            status = {"error": "failed", "interrupted": "interrupted"}.get(message.get("status"), "completed")
            finish_turn(state, turn, status, "")
    if pending and pending["id"] not in state["actions"]:
        if pending["turn"] not in state["turns"]:
            begin_turn(state, pending["turn"], "")
        if active(state, pending["turn"]):
            add_tool(state, pending)
    return state


def conversation_status(state):
    """Краткое состояние диалога для списка и открытой переписки."""
    turns = state["turns"]
    response = next((message["id"] for message in reversed(state["messages"])
                     if message["role"] == "assistant" and message.get("status") == "completed"
                     and turns.get(message.get("turn"), {}).get("status") == "completed"), None)
    return {"active_turn_id": active_turn(state), "last_response_id": response}


def public_state(state):
    """Проекция без идентификаторов внешних систем и технических ошибок."""
    result = migrate(deepcopy(state))
    result.update(conversation_status(result))
    for message in result["messages"]:
        if "attachments" in message:
            message["attachments"] = [metadata(item) for item in message["attachments"]]
    result["turns"] = {
        key: {"id": key, "status": item["status"]}
        for key, item in result["turns"].items()
    }
    result["actions"] = {
        key: {"id": key, "turn": item["turn"], "kind": item["kind"], "status": item["status"]}
        for key, item in result["actions"].items()
    }
    return result


def public_event(event):
    if event["type"] not in ("state", "snapshot"):
        return event
    return {**event, "data": {**event["data"], "state": public_state(event["data"]["state"])}}
