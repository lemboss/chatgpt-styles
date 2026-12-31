"""Ограниченный диалоговый адаптер GigaChat API."""

import asyncio
import json
import os
from pathlib import Path
from typing import final

from gigachat import GigaChat
from gigachat.exceptions import RateLimitError, ServerError
from httpx import TransportError

from workflow.demo_model import ChatTitle, Proposal, Reply, TITLE_INSTRUCTIONS, current_attachments, prompt, reply_prompt, steered, structured


@final
class GigaChatDialog:
    """Проверяет ответ GigaChat по предметной схеме предложения."""

    __slots__ = ("_model", "_factory")

    def __init__(self, model=None, factory=None):
        self._model = model or os.getenv("GIGACHAT_MODEL", "GigaChat-3-Lightning")
        self._factory = factory or GigaChat

    async def interpret(self, text, state):
        proposal = structured(text)
        if proposal is not None and not current_attachments(state) and not steered(state):
            return proposal
        return await self._request(*prompt(text, state), Proposal)

    async def generate_title(self, text):
        result = await self._request(TITLE_INSTRUCTIONS, text, ChatTitle)
        return result["title"]

    async def generate_reply(self, state):
        result = await self._request(*reply_prompt(state), Reply)
        return result["text"]

    async def _request(self, instructions, content, response_type):
        credentials = os.getenv("GIGACODE_AUTH_KEY")
        if not credentials:
            raise RuntimeError("GigaChat authorization key is missing")
        schema = response_type.model_json_schema()
        try:
            async with self._factory(
                credentials=credentials,
                scope="GIGACHAT_API_PERS",
                ca_bundle_file=str(Path(__file__).resolve().parents[1] / "certs" / "Russian_Trusted_CA.pem"),
                model=self._model,
                timeout=30,
            ) as client:
                response = await asyncio.wait_for(client.achat({
                    "model": self._model,
                    "response_format": {"type": "json_schema", "schema": schema},
                    "messages": [
                        {"role": "system", "content": instructions + " Верни только JSON со всеми полями по схеме: " + json.dumps(schema, ensure_ascii=False)},
                        {"role": "user", "content": content},
                    ],
                }), 45)
        except (TransportError, ServerError, RateLimitError) as error:
            raise ConnectionError("GigaChat is unavailable") from error
        return response_type.model_validate_json(response.choices[0].message.content).model_dump()
