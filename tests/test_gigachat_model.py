import json
import os
import unittest
from typing import final
from unittest.mock import patch

from httpx import ConnectError
from pydantic import ValidationError

from workflow.demo_rules import empty
from workflow.gigachat_model import GigaChatDialog


class Client:
    """Запоминает параметры GigaChat и возвращает заданный ответ."""

    def __init__(self, content):
        self.content = content
        self.options = None
        self.payload = None

    def __call__(self, **options):
        self.options = options
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def achat(self, payload):
        self.payload = payload
        return type("Response", (), {"choices": [type("Choice", (), {"message": type("Message", (), {"content": self.content})()})()]})()


@final
class UnavailableClient:
    """Имитирует недоступность сетевого соединения с моделью."""

    def __call__(self, **options):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def achat(self, payload):
        raise ConnectError("Connection refused")


class GigaChatDialogTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет ограниченный запрос и валидацию ответа GigaChat."""

    async def test_response_becomes_proposal(self):
        client = Client(json.dumps({"description": "Витрина", "facts": [], "target": "", "depth": None, "intent": "", "artifact_id": "", "revision": "", "uncertainty": ""}))
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            result = await GigaChatDialog("GigaChat-3-Lightning", client).interpret("Витрина", empty("draft-7"))
            self.assertEqual(result["description"], "Витрина")

    async def test_network_failure_can_be_retried(self):
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            with self.assertRaises(ConnectionError):
                await GigaChatDialog("GigaChat-3-Lightning", UnavailableClient()).interpret("Витрина", empty("draft-7"))

    async def test_request_uses_local_certificate(self):
        client = Client(json.dumps({"description": "", "facts": [], "target": "", "depth": None, "intent": "", "artifact_id": "", "revision": "", "uncertainty": ""}))
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            await GigaChatDialog("GigaChat-3-Lightning", client).interpret("Витрина", empty("draft-7"))
            self.assertTrue(client.options["ca_bundle_file"].endswith("Russian_Trusted_CA.pem"))

    async def test_request_requires_json_response(self):
        client = Client(json.dumps({"description": "", "facts": [], "target": "", "depth": None, "intent": "", "artifact_id": "", "revision": "", "uncertainty": ""}))
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            await GigaChatDialog("GigaChat-3-Lightning", client).interpret("Витрина", empty("draft-7"))
            self.assertEqual(client.payload["response_format"]["type"], "json_schema")

    async def test_invalid_response_cannot_be_accepted(self):
        client = Client('{"description": "missing fields"}')
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            with self.assertRaises(ValidationError):
                await GigaChatDialog("GigaChat-3-Lightning", client).interpret("Витрина", empty("draft-7"))

    async def test_generates_short_title_from_first_message(self):
        client = Client(json.dumps({"title": "Витрина платежей"}))
        text = "Нужно посчитать количество платежей"
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            result = await GigaChatDialog("GigaChat-3-Lightning", client).generate_title(text)
        self.assertEqual(result, "Витрина платежей")
        self.assertEqual(client.payload["messages"][1]["content"], text)
        self.assertIn("title", client.payload["response_format"]["schema"]["properties"])

    async def test_generates_free_text_from_clarification(self):
        client = Client(json.dumps({"text": "Подскажите, откуда будем брать данные?"}))
        state = empty("draft-7")
        state["clarification"] = {"turn": "turn", "reasons": [{"code": "MISSING_TABLE"}]}
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            result = await GigaChatDialog("GigaChat-3-Lightning", client).generate_reply(state)
        self.assertEqual(result, "Подскажите, откуда будем брать данные?")
        self.assertIn("MISSING_TABLE", client.payload["messages"][1]["content"])

    async def test_empty_reply_is_rejected(self):
        client = Client('{"text": "   "}')
        state = empty("draft-7")
        state["clarification"] = {"turn": "turn", "reasons": [{"code": "MISSING_TABLE"}]}
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            with self.assertRaises(ValidationError):
                await GigaChatDialog("GigaChat-3-Lightning", client).generate_reply(state)
