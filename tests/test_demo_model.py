import unittest

from workflow.demo_model import OpenAIDialog, Proposal, prompt, structured
from workflow.demo_rules import empty


class Responses:
    """Сохраняет вход модели и возвращает проверяемое предложение."""

    def __init__(self):
        self.input = None

    async def parse(self, **arguments):
        self.input = arguments["input"]
        return type("Response", (), {"output_parsed": Proposal(description="Витрина", facts=[], target="", depth=None, intent="", artifact_id="", revision="", uncertainty="")})()


class Client:
    """Предоставляет адаптеру предсказуемый интерфейс ответов."""

    def __init__(self, responses):
        self.responses = responses


class OpenAIDialogTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет ограниченный контекст обращения к модели."""

    async def test_model_input_cannot_include_full_message_history(self):
        responses = Responses()
        state = empty("draft-7")
        state["messages"].append({"role": "user", "text": "Секрет прошлой переписки"})
        await OpenAIDialog("demo-model", Client(responses)).interpret("Новая витрина", state)
        self.assertNotIn("Секрет прошлой переписки", str(responses.input))

    def test_structured_table_keeps_literal_name_and_marks_no_partition(self):
        proposal = structured('{"tables":[{"schema":"default","table":"Транзакции № 7","columns":[{"name":"code","data_type":"BIGINT","is_pk":false,"is_partition":false}]}],"relations":[]}')
        self.assertEqual([(fact["kind"], fact["table"], fact["value"]) for fact in proposal["facts"] if fact["kind"] in ("table", "partition")], [("table", "Транзакции № 7", ""), ("partition", "Транзакции № 7", "нет")])

    def test_structured_table_keeps_key_and_partition(self):
        proposal = structured('{"tables":[{"schema":"sales","table":"line_47","columns":[{"name":"order_key","data_type":"BIGINT","is_pk":true,"is_partition":true}]}],"relations":[]}')
        self.assertEqual([(fact["kind"], fact["name"], fact["value"]) for fact in proposal["facts"] if fact["kind"] in ("key", "partition")], [("key", "order_key", "ключ"), ("partition", "", "order_key")])

    def test_prompt_cannot_include_previous_transport_error(self):
        state = empty("draft-7")
        state["question"] = "Для обработки сообщения не настроен ключ GigaChat"
        self.assertNotIn("не настроен ключ GigaChat", prompt("витрина платежей", state)[1])
