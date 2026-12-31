import unittest

from workflow.demo_model import ChatTitle, OpenAIDialog, Proposal, Reply, prompt, reply_prompt, structured
from workflow.demo_rules import empty


class Responses:
    """Сохраняет вход модели и возвращает проверяемое предложение."""

    def __init__(self):
        self.input = None

    async def parse(self, **arguments):
        self.input = arguments["input"]
        if arguments["text_format"] is ChatTitle:
            return type("Response", (), {"output_parsed": ChatTitle(title="Витрина платежей")})()
        if arguments["text_format"] is Reply:
            return type("Response", (), {"output_parsed": Reply(text="Откуда берём данные?")})()
        return type("Response", (), {"output_parsed": Proposal(description="Витрина", facts=[], target="", depth=None, intent="", artifact_id="", revision="", uncertainty="")})()


class Client:
    """Предоставляет адаптеру предсказуемый интерфейс ответов."""

    def __init__(self, responses):
        self.responses = responses


class OpenAIDialogTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет ограниченный контекст обращения к модели."""

    async def test_generate_title_only_uses_first_message(self):
        responses = Responses()
        text = "Нужно посчитать количество платежей"
        result = await OpenAIDialog("demo-model", Client(responses)).generate_title(text)
        self.assertEqual(result, "Витрина платежей")
        self.assertEqual(responses.input, [{"role": "user", "content": text}])

    async def test_model_input_cannot_include_full_message_history(self):
        responses = Responses()
        state = empty("draft-7")
        state["messages"].append({"role": "user", "text": "Секрет прошлой переписки"})
        await OpenAIDialog("demo-model", Client(responses)).interpret("Новая витрина", state)
        self.assertNotIn("Секрет прошлой переписки", str(responses.input))

    def test_followup_includes_steered_message_in_current_input(self):
        state = empty("draft-7")
        state["messages"].append({"role": "user", "text": "Сначала посчитай платежи", "steered": True})
        state["messages"].append({"role": "user", "text": "И сгруппируй по дням", "status": "pending"})
        self.assertIn("Сначала посчитай платежи", prompt("И сгруппируй по дням", state)[1])

    def test_followup_keeps_steered_message_across_intermediate_status(self):
        state = empty("draft-7")
        state["messages"].append({"role": "user", "text": "Сначала посчитай платежи", "steered": True})
        state["messages"].append({"role": "assistant", "text": "Проверяю источники", "technical": True})
        state["messages"].append({"role": "user", "text": "И сгруппируй по дням", "status": "pending"})
        self.assertIn("Сначала посчитай платежи", prompt("И сгруппируй по дням", state)[1])

    async def test_structured_followup_still_includes_previous_message(self):
        responses = Responses()
        state = empty("draft-7")
        state["messages"].append({"role": "user", "text": "Сначала посчитай платежи", "steered": True})
        state["messages"].append({"role": "user", "text": "Таблица заказов", "status": "pending"})
        text = '{"tables":[{"schema":"sales","table":"orders","columns":[{"name":"id","data_type":"BIGINT","is_pk":true,"is_partition":false}]}],"relations":[]}'
        await OpenAIDialog("demo-model", Client(responses)).interpret(text, state)
        self.assertIn("Сначала посчитай платежи", str(responses.input))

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

    async def test_generate_reply_uses_reasons_and_recent_history(self):
        responses = Responses()
        state = empty("draft-7")
        state["clarification"] = {"turn": "turn", "reasons": [{"code": "MISSING_TABLE"}]}
        state["messages"].append({"role": "user", "status": "done", "text": "Мой контекст"})
        reply = await OpenAIDialog("demo-model", Client(responses)).generate_reply(state)
        self.assertEqual(reply, "Откуда берём данные?")
        self.assertIn("MISSING_TABLE", str(responses.input))
        self.assertIn("Мой контекст", str(responses.input))

    def test_reply_context_excludes_technical_messages(self):
        state = empty("draft-7")
        state["clarification"] = {"turn": "turn", "reasons": [{"code": "MISSING_TABLE"}]}
        state["messages"].append({"role": "assistant", "status": "completed", "technical": True, "text": "Ошибка API"})
        self.assertNotIn("Ошибка API", reply_prompt(state)[1])
