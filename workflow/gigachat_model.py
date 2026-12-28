"""Ограниченный диалоговый адаптер GigaChat API."""

import asyncio
import json
import os
from pathlib import Path
from typing import final

from gigachat import GigaChat

from workflow.demo_model import Proposal, prompt, structured


@final
class GigaChatDialog:
    """Проверяет ответ GigaChat по предметной схеме предложения."""

    __slots__ = ("_model", "_factory")

    def __init__(self, model=None, factory=None):
        self._model = model or os.getenv("GIGACHAT_MODEL", "GigaChat-3-Lightning")
        self._factory = factory or GigaChat

    async def interpret(self, text, state):
        proposal = structured(text)
        if proposal is not None:
            return proposal
        credentials = os.getenv("GIGACODE_AUTH_KEY")
        if not credentials:
            raise RuntimeError("GigaChat authorization key is missing")
        instructions, content = prompt(text, state)
        return await self._request(credentials, instructions, content)

    async def _request(self, credentials, instructions, content):
        schema = Proposal.model_json_schema()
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
        return Proposal.model_validate_json(response.choices[0].message.content).model_dump()
