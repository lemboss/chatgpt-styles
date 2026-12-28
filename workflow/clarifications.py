"""Предметные причины уточнения, независимые от текста ответа модели."""


def reason(code, table="", detail=""):
    result = {"code": code}
    if table:
        result["table"] = table
    if detail:
        result["detail"] = detail
    return result


def gaps(state):
    result = []
    if not state["task"].strip():
        result.append(reason("MISSING_TASK"))
    if not state["tables"]:
        result.append(reason("MISSING_TABLE"))
    for name, table in state["tables"].items():
        result.extend(table_gaps(name, table, state["tables"]))
    return result


def table_gaps(name, table, tables):
    checks = (
        ("MISSING_SCHEMA", not table["schema"]),
        ("MISSING_ATTRIBUTES", not table["attributes"]),
        ("MISSING_KEY", not table["keys"]),
        ("UNKNOWN_KEY_ATTRIBUTES", any(key not in table["attributes"] for key in table["keys"])),
        ("MISSING_PARTITION", not table["partition"]),
        ("MISSING_SUBSCRIPTION", not table["subscription"]),
        ("MISSING_RELATION", len(tables) > 1 and not table["relations"]),
        ("UNKNOWN_RELATION", any(target not in tables for target in table["relations"])),
    )
    return [reason(code, name) for code, missing in checks if missing]


def reasons(state):
    return (state.get("clarification") or {}).get("reasons", [])


def requires(state, code):
    return any(item["code"] == code for item in reasons(state))


ACTIVITY_FIELDS = {
    "MISSING_SCHEMA": "схему",
    "MISSING_ATTRIBUTES": "атрибуты",
    "MISSING_KEY": "ключ",
    "UNKNOWN_KEY_ATTRIBUTES": "атрибуты ключа",
    "MISSING_PARTITION": "партицию",
    "MISSING_SUBSCRIPTION": "название подписки",
    "MISSING_RELATION": "связи",
    "UNKNOWN_RELATION": "связи",
}


def activity(items, stage):
    """Короткая подпись хода работы, не текст вопроса пользователю."""
    first = items[0] if items else {}
    code = first.get("code")
    if code in ACTIVITY_FIELDS:
        return f"Уточняю {ACTIVITY_FIELDS[code]} таблицы {first['table']}"
    if code == "CONFIRM_SOURCES":
        return "Сверяю сведения об источниках"
    if code in ("MISSING_TASK", "MISSING_TABLE"):
        return "Проверяю сведения об источниках"
    if code == "MISSING_TARGET":
        return "Уточняю имя целевой таблицы"
    if code == "REVIEW_PROFILE":
        return "Показываю отчёт профилирования"
    if code == "REVIEW_ALGORITHM":
        return "Показываю алгоритм витрины"
    if code in ("ASSEMBLY_CANCELLATION_PENDING", "ASSEMBLY_RETRY_AVAILABLE"):
        return "Сверяю состояние предыдущей сборки"
    return "Уточняю сведения" if stage != "sources" else "Уточняю сведения об источниках"


def restore(state):
    """Старые тексты сохраняются как история; метаданные выводятся из состояния."""
    if "clarification" in state:
        return
    state["clarification"] = None
    if not state.get("question") or state.get("pending"):
        return
    phase = state["phase"]
    last = next((message for message in reversed(state["messages"]) if message["role"] == "user"), None)
    if last and last.get("status") in ("error", "interrupted"):
        return
    items = []
    if state["question"] in ("Уточните неоднозначные сведения в сообщении", "Уточните противоречивые или устаревшие сведения"):
        items = [reason("AMBIGUOUS_INPUT")]
    elif phase == "sources":
        items = gaps(state) or ([reason("CONFIRM_SOURCES")] if not state["confirmed"] else [])
    elif phase == "profiling" and state["profile"] and not state["profile_accepted"]:
        items = [reason("REVIEW_PROFILE")]
    elif phase == "prototype" and state["prototype"] and not state["algorithm_accepted"]:
        items = [reason("REVIEW_ALGORITHM")]
    elif phase == "assembly" and not state["target"]:
        items = [reason("MISSING_TARGET")]
    if items:
        turn = next((message["id"] for message in reversed(state["messages"]) if message["role"] == "user"), "")
        state["clarification"] = {"turn": turn, "reasons": items}
