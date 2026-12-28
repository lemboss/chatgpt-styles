"""Ограниченный диалоговый адаптер OpenAI API."""

import asyncio
import json
import os
from typing import Literal, final

from pydantic import BaseModel, ConfigDict


class Fact(BaseModel):
    """Описывает одно предложенное моделью сведение об источнике."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["table", "schema", "subscription", "attribute", "key", "partition", "relation"]
    table: str
    name: str
    value: str
    operation: Literal["upsert", "remove"]


class Proposal(BaseModel):
    """Ограничивает выход модели предметными предложениями и сомнениями."""

    model_config = ConfigDict(extra="forbid")
    description: str
    facts: list[Fact]
    target: str
    depth: int | None
    intent: Literal["", "confirm_sources", "continue_profile", "accept_algorithm", "revise_algorithm"]
    artifact_id: str
    revision: str
    uncertainty: str


INSTRUCTIONS = (
    "Ты извлекаешь только сведения, явно сказанные пользователем, для создания витрины данных. "
    "Верни предметное предложение строго по схеме. Не придумывай таблицы, типы, ключи, партиции, подписки или связи. "
    "Название или описание витрины не является именем исходной таблицы и не задаёт имя целевой таблицы. "
    "Сохраняй точные имена таблиц и полей из сообщения, не переводи и не заменяй их. "
    "description заполняй только для первого описания задачи или явной его замены. "
    "Каждый fact: table — имя таблицы; schema/subscription/partition — value; "
    "attribute — имя поля в name и тип в value; key — имя поля в name и value 'ключ'; "
    "relation — имя другой таблицы в name и условие связи в value. "
    "Для удаления ранее согласованного сведения используй operation remove; иначе upsert. "
    "Пустые поля заполняй пустой строкой, facts — пустым массивом. "
    "Выбирай intent только при явном решении пользователя и ставь artifact_id из контекста. "
    "Глубину просмотра возвращай в depth только если пользователь явно её меняет, иначе null. "
    "Если ответ на текущий вопрос неоднозначен, укажи uncertainty. "
    "Не вызывай инструменты и не решай, завершён ли этап"
)


@final
class OpenAIDialog:
    """Извлекает предложения команд из текста без доступа к инструментам."""

    __slots__ = ("_model", "_client")

    def __init__(self, model=None, client=None):
        self._model = model or os.getenv("OPENAI_MODEL", "gpt-6.2-sol")
        self._client = client

    async def interpret(self, text, state):
        proposal = structured(text)
        if proposal is not None:
            return proposal
        if self._client is None and not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OpenAI API key is missing")
        if self._client is None:
            from openai import AsyncOpenAI
            client = AsyncOpenAI()
        else:
            client = self._client
        try:
            return await self._parse(client, text, state)
        finally:
            if self._client is None:
                await client.close()

    async def _parse(self, client, text, state):
        instructions, content = prompt(text, state)
        response = await asyncio.wait_for(client.responses.parse(
            model=self._model,
            reasoning={"effort": "low"},
            instructions=instructions,
            input=[{"role": "user", "content": content}],
            text_format=Proposal,
            store=False,
        ), timeout=45)
        if response.output_parsed is None:
            raise RuntimeError("Model response cannot be interpreted")
        return response.output_parsed.model_dump()


def prompt(text, state):
    question = state["question"]
    if question.startswith(("Не удалось разобрать сообщение", "Для обработки сообщения не настроен ключ", "Черновик изменился во время разбора")):
        question = ""
    context = {
        "phase": state["phase"], "question": question,
        "task": state["task"], "tables": state["tables"],
        "profile_id": state["profile"]["id"] if state["profile"] else "",
        "prototype_id": state["prototype"]["id"] if state["prototype"] else "",
        "target": state["target"],
    }
    return INSTRUCTIONS, f"Контекст: {json.dumps(context, ensure_ascii=False)}\nСообщение: {text}"


def structured(text):
    try:
        payload = json.loads(text)
        if payload.get("relations", []) or not payload["tables"]:
            return None
        facts = []
        for table in payload["tables"]:
            facts.extend(table_facts(table))
        return {"description": "", "facts": facts, "target": "", "depth": None, "intent": "", "artifact_id": "", "revision": "", "uncertainty": ""}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def table_facts(table):
    name = table["table"].strip()
    if not name or not table["columns"]:
        raise ValueError("Structured table is incomplete")
    facts = [{"kind": "table", "table": name, "name": "", "value": "", "operation": "upsert"}]
    if table["schema"].strip():
        facts.append({"kind": "schema", "table": name, "name": "", "value": table["schema"], "operation": "upsert"})
    partitions = []
    for column in table["columns"]:
        if not column["name"].strip() or not column["data_type"].strip():
            raise ValueError("Structured column is incomplete")
        facts.append({"kind": "attribute", "table": name, "name": column["name"], "value": column["data_type"], "operation": "upsert"})
        if column["is_pk"] is True:
            facts.append({"kind": "key", "table": name, "name": column["name"], "value": "ключ", "operation": "upsert"})
        if column["is_partition"] is True:
            partitions.append(column["name"])
    facts.append({"kind": "partition", "table": name, "name": "", "value": ", ".join(partitions) or "нет", "operation": "upsert"})
    return facts
