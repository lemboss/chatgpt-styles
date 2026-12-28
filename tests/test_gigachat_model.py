import json
import os
import unittest
from unittest.mock import patch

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
        return None

    async def achat(self, payload):
        self.payload = payload
        return type("Response", (), {"choices": [type("Choice", (), {"message": type("Message", (), {"content": self.content})()})()]})()


class GigaChatDialogTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет ограниченный запрос и валидацию ответа GigaChat."""

    async def test_response_becomes_proposal(self):
        client = Client(json.dumps({"description": "Витрина", "facts": [], "target": "", "depth": None, "intent": "", "artifact_id": "", "revision": "", "uncertainty": ""}))
        with patch.dict(os.environ, {"GIGACODE_AUTH_KEY": "test-key"}):
            result = await GigaChatDialog("GigaChat-3-Lightning", client).interpret("Витрина", empty("draft-7"))
            self.assertEqual(result["description"], "Витрина")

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
