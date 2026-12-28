"""Правила демонстрационного сценария создания витрины."""

from copy import deepcopy
from hashlib import sha256
from json import dumps
from uuid import uuid4


ACTIONS = {"profiling": "Профилирую источники", "prototype": "Создаю алгоритм витрины", "physical": "Формирую физическую модель", "assembly": "Собираю витрину"}
RESULTS = {"profiling": "Получен отчёт профилирования", "prototype": "Получен алгоритм витрины", "physical": "Готова физическая модель", "assembly": "Витрина собрана"}


def empty(identifier):
    return {
        "id": identifier, "title": "Новая витрина", "phase": "sources", "task": "",
        "tables": {}, "confirmed": False, "depth": 1, "target": "",
        "profile": None, "profile_accepted": False, "prototype": None,
        "algorithm_accepted": False, "physical": None, "result": None,
        "revision": "", "pending": None, "question": "Опишите задачу и источники витрины",
        "messages": [], "progress": [], "activity": "",
    }


def signature(state, stage):
    sources = {"tables": state["tables"], "depth": state["depth"]}
    values = {
        "profiling": sources,
        "prototype": {"sources": sources, "task": state["task"], "revision": state["revision"], "profile": state["profile"]},
        "physical": {"prototype": state["prototype"]},
        "assembly": {"physical": state["physical"], "target": state["target"]},
    }
    return sha256(dumps(values[stage], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def gaps(state):
    questions = []
    if not state["task"].strip():
        questions.append("Опишите, какую витрину нужно создать")
    if not state["tables"]:
        questions.append("Назовите хотя бы одну исходную таблицу")
    for name, table in state["tables"].items():
        questions.extend(table_gaps(name, table, state["tables"]))
    return questions


def table_gaps(name, table, tables):
    questions = []
    if not table["schema"]:
        questions.append(f"Укажите схему таблицы {name}")
    if not table["attributes"]:
        questions.append(f"Укажите атрибуты и их типы для таблицы {name}")
    if not table["keys"]:
        questions.append(f"Укажите ключ таблицы {name}")
    if any(key not in table["attributes"] for key in table["keys"]):
        questions.append(f"Укажите атрибуты для ключей таблицы {name}")
    if not table["partition"]:
        questions.append(f"Укажите партицию таблицы {name} или явно ответьте «нет»")
    if not table["subscription"]:
        questions.append(f"Укажите название подписки таблицы {name}")
    return questions + relation_gaps(name, table, tables)


def relation_gaps(name, table, tables):
    questions = []
    if len(tables) > 1 and not table["relations"]:
        questions.append(f"Укажите связь таблицы {name} с другой выбранной таблицей")
    if any(target not in tables for target in table["relations"]):
        questions.append(f"Уточните связь таблицы {name} с выбранными таблицами")
    return questions


def missing(state):
    questions = gaps(state)
    return questions[0] if questions else ""


def position(state):
    if state["phase"] != "sources" or not state["tables"] or state["question"] != missing(state):
        return None
    tables = state["tables"]
    questions = ["Опишите, какую витрину нужно создать", "Назовите хотя бы одну исходную таблицу"]
    for name, table in tables.items():
        questions.extend((f"Укажите схему таблицы {name}", f"Укажите атрибуты и их типы для таблицы {name}", f"Укажите ключ таблицы {name}"))
        if any(key not in table["attributes"] for key in table["keys"]):
            questions.append(f"Укажите атрибуты для ключей таблицы {name}")
        questions.extend((f"Укажите партицию таблицы {name} или явно ответьте «нет»", f"Укажите название подписки таблицы {name}"))
        if len(tables) > 1:
            questions.append(f"Укажите связь таблицы {name} с другой выбранной таблицей")
        if any(target not in tables for target in table["relations"]):
            questions.append(f"Уточните связь таблицы {name} с выбранными таблицами")
    return {"current": questions.index(state["question"]) + 1, "total": len(questions)}


def activity(question, stage):
    if stage == "sources":
        if question.startswith("Укажите "):
            return "Уточняю " + question.removeprefix("Укажите ").split(" или явно", 1)[0]
        if question == "Проверьте и подтвердите сведения об источниках":
            return "Сверяю сведения об источниках"
        return "Проверяю сведения об источниках"
    return {"profiling": "Показываю отчёт профилирования", "prototype": "Показываю алгоритм витрины", "assembly": "Уточняю имя целевой таблицы"}[stage]


def rejection(state, code):
    return {"state": state, "code": code, "events": [], "action": None}


def change(state, fact):
    kind = fact.get("kind", "")
    name = str(fact.get("table", "")).strip()
    value = str(fact.get("value", "")).strip()
    item = str(fact.get("name", "")).strip()
    operation = fact.get("operation", "upsert")
    verify(kind, name, value, item, operation)
    if operation == "remove":
        if kind == "table":
            state["tables"].pop(name, None)
            for other in state["tables"].values():
                other["relations"].pop(name, None)
        elif name not in state["tables"]:
            raise ValueError("SOURCE_FACT_INVALID")
        else:
            remove_fact(state["tables"][name], kind, item)
        return
    upsert_fact(state["tables"].setdefault(name, {"schema": "", "subscription": "", "attributes": {}, "keys": [], "partition": "", "relations": {}}), kind, item, value)


def verify(kind, name, value, item, operation):
    if kind not in ("table", "schema", "subscription", "attribute", "key", "partition", "relation") or not name:
        raise ValueError("SOURCE_FACT_INVALID")
    if operation not in ("upsert", "remove"):
        raise ValueError("SOURCE_FACT_INVALID")
    if operation == "upsert" and kind != "table" and not value:
        raise ValueError("SOURCE_FACT_INVALID")
    if kind in ("attribute", "key", "relation") and not item:
        raise ValueError("SOURCE_FACT_INVALID")


def remove_fact(table, kind, item):
    if kind in ("schema", "subscription", "partition"):
        table[kind] = ""
    elif kind == "attribute":
        table["attributes"].pop(item, None)
        if item in table["keys"]:
            table["keys"].remove(item)
    elif kind == "key" and item in table["keys"]:
        table["keys"].remove(item)
    elif kind == "relation":
        table["relations"].pop(item, None)


def upsert_fact(table, kind, item, value):
    if kind in ("schema", "subscription", "partition"):
        table[kind] = value
    elif kind == "attribute":
        table["attributes"][item] = value
    elif kind == "key" and item not in table["keys"]:
        table["keys"].append(item)
    elif kind == "relation":
        table["relations"][item] = value


def start(state, stage, events, turn):
    state["phase"] = stage
    state["question"] = ""
    state["activity"] = ACTIONS[stage]
    state["pending"] = {"id": str(uuid4()), "stage": stage, "signature": signature(state, stage), "turn": turn}
    events.append({"type": "stage", "data": {"stage": stage}})
    events.append({"type": "job_started", "data": {"stage": stage}})
    state["progress"].append({"turn": turn, "stage": stage, "text": state["activity"]})
    return state["pending"]


def decide(source, proposal, turn):
    state = deepcopy(source)
    if not state["target"]:
        state["title"] = "Новая витрина"
    if str(proposal.get("uncertainty", "")).strip():
        state["question"] = "Уточните неоднозначные сведения в сообщении"
        state["activity"] = "Уточняю сведения об источниках"
        state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
        return {"state": state, "code": "AMBIGUOUS", "events": [{"type": "question", "data": {"text": state["question"], "turn": turn}}], "action": None}
    facts = proposal.get("facts", [])
    keys = {}
    for fact in facts:
        key = (fact.get("kind"), fact.get("table"), fact.get("name"))
        value = (fact.get("operation", "upsert"), fact.get("value", ""))
        if key in keys and keys[key] != value:
            return rejection(source, "CONFLICTING_FACTS")
        keys[key] = value
    intent = proposal.get("intent", "")
    if intent not in ("", "confirm_sources", "continue_profile", "accept_algorithm", "revise_algorithm"):
        return rejection(source, "INTENT_INVALID")
    if intent == "continue_profile" and (not state["profile"] or proposal.get("artifact_id") != state["profile"]["id"]):
        return rejection(source, "PROFILE_NOT_CURRENT")
    if intent in ("accept_algorithm", "revise_algorithm") and (not state["prototype"] or proposal.get("artifact_id") != state["prototype"]["id"]):
        return rejection(source, "PROTOTYPE_NOT_CURRENT")
    if intent == "revise_algorithm" and not str(proposal.get("revision", "")).strip():
        return rejection(source, "REVISION_EMPTY")
    try:
        for fact in facts:
            change(state, fact)
    except ValueError as error:
        return rejection(source, str(error))
    events = []
    description = str(proposal.get("description", "")).strip()
    if description and description != state["task"]:
        state["task"] = description
        state["prototype"] = state["physical"] = state["result"] = None
        state["algorithm_accepted"] = False
        if state["pending"] and state["pending"]["stage"] != "profiling":
            state["pending"] = None
        events.append({"type": "stale", "data": {"from": "prototype"}})
    if state["tables"] != source["tables"]:
        state["confirmed"] = False
        state["profile"] = state["prototype"] = state["physical"] = state["result"] = None
        state["profile_accepted"] = state["algorithm_accepted"] = False
        state["pending"] = None
        events.append({"type": "stale", "data": {"from": "profiling"}})
    target = str(proposal.get("target", "")).strip()
    depth = proposal.get("depth")
    if depth is not None:
        if type(depth) is not int or depth < 1:
            return rejection(source, "DEPTH_INVALID")
        if depth != state["depth"]:
            state["depth"] = depth
            state["profile"] = state["prototype"] = state["physical"] = state["result"] = None
            state["profile_accepted"] = state["algorithm_accepted"] = False
            state["pending"] = None
            events.append({"type": "stale", "data": {"from": "profiling"}})
    if target and target != state["target"]:
        state["target"] = target
        state["title"] = target
        state["result"] = None
        if state["pending"] and state["pending"]["stage"] == "assembly":
            state["pending"] = None
        events.append({"type": "stale", "data": {"from": "assembly"}})
    if intent == "confirm_sources":
        if missing(state):
            return rejection(source, "SOURCES_INCOMPLETE")
        state["confirmed"] = True
    if intent == "continue_profile":
        state["profile_accepted"] = True
    if intent == "accept_algorithm":
        state["algorithm_accepted"] = True
        events.append({"type": "algorithm_accepted", "data": {"id": state["prototype"]["id"]}})
    if intent == "revise_algorithm":
        state["revision"] = proposal["revision"].strip()
        state["prototype"] = state["physical"] = state["result"] = None
        state["algorithm_accepted"] = False
        events.append({"type": "algorithm_revised", "data": {"previous": proposal["artifact_id"]}})
    if state["pending"]:
        return {"state": state, "code": "WAITING_JOB", "events": events, "action": None}
    question = missing(state)
    if question:
        state["phase"] = "sources"
    elif not state["confirmed"]:
        state["phase"] = "sources"
        question = "Проверьте и подтвердите сведения об источниках"
    elif not state["profile"]:
        return {"state": state, "code": "JOB_STARTED", "events": events, "action": start(state, "profiling", events, turn)}
    elif not state["profile_accepted"]:
        state["phase"] = "profiling"
        question = "Отчёт профилирования готов. Продолжить или исправить источники?"
    elif not state["prototype"]:
        return {"state": state, "code": "JOB_STARTED", "events": events, "action": start(state, "prototype", events, turn)}
    elif not state["algorithm_accepted"]:
        state["phase"] = "prototype"
        question = "Алгоритм готов. Принять его или предложить правку?"
    elif not state["physical"]:
        return {"state": state, "code": "JOB_STARTED", "events": events, "action": start(state, "physical", events, turn)}
    elif not state["target"]:
        state["phase"] = "assembly"
        question = "Укажите имя целевой таблицы"
    elif not state["result"]:
        return {"state": state, "code": "JOB_STARTED", "events": events, "action": start(state, "assembly", events, turn)}
    else:
        state["phase"] = "complete"
    if question:
        state["question"] = question
        state["activity"] = activity(question, state["phase"])
        events.append({"type": "question", "data": {"text": question, "turn": turn}})
        state["progress"].append({"turn": turn, "stage": state["phase"], "text": state["activity"]})
    elif state["phase"] == "complete":
        state["activity"] = "Показываю готовую витрину"
    return {"state": state, "code": "WAITING_USER" if question else "COMPLETE", "events": events, "action": None}


def complete(source, action, result):
    state = deepcopy(source)
    pending = state["pending"]
    if not pending or pending["id"] != action["id"] or pending["signature"] != signature(state, pending["stage"]):
        return rejection(source, "STALE_JOB")
    stage = pending["stage"]
    state["pending"] = None
    state[{"profiling": "profile", "prototype": "prototype", "physical": "physical", "assembly": "result"}[stage]] = result
    state["progress"].append({"turn": action["turn"], "stage": stage, "text": RESULTS[stage]})
    decision = decide(state, {}, action["turn"])
    decision["events"].insert(0, {"type": "artifact_ready", "data": {"stage": stage, "result": result}})
    return decision
