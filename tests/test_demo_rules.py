import unittest

from workflow.clarifications import gaps, reason
from workflow.demo_rules import complete, decide, empty


class DemoRulesTest(unittest.TestCase):
    """Проверяет согласованность изменений источников витрины."""

    def test_conflicting_batch_cannot_keep_its_first_change(self):
        state = empty("draft-7")
        proposal = {
            "facts": [
                {"kind": "attribute", "table": "orders", "name": "id", "value": "int"},
                {"kind": "attribute", "table": "orders", "name": "id", "value": "text"},
            ]
        }
        result = decide(state, proposal, "turn-8")
        self.assertEqual((result["code"], result["state"]), ("CONFLICTING_FACTS", state))

    def test_removing_table_cannot_leave_it_in_sources(self):
        state = empty("draft-7")
        state["tables"]["orders"] = {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}
        result = decide(state, {"facts": [{"kind": "table", "table": "orders", "name": "", "value": "", "operation": "remove"}]}, "turn-8")
        self.assertEqual(result["state"]["tables"], {})

    def test_removing_attribute_also_removes_its_key(self):
        state = empty("draft-7")
        state["tables"]["orders"] = {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}
        result = decide(state, {"facts": [{"kind": "attribute", "table": "orders", "name": "id", "value": "", "operation": "remove"}]}, "turn-8")
        self.assertEqual(result["state"]["tables"]["orders"]["keys"], [])

    def test_unknown_key_cannot_start_profiling(self):
        state = empty("draft-7")
        proposal = {"description": "Витрина", "facts": [
            {"kind": "schema", "table": "orders", "name": "", "value": "sales"},
            {"kind": "subscription", "table": "orders", "name": "", "value": "feed"},
            {"kind": "attribute", "table": "orders", "name": "id", "value": "bigint"},
            {"kind": "key", "table": "orders", "name": "missing", "value": "ключ"},
            {"kind": "partition", "table": "orders", "name": "", "value": "нет"},
        ], "intent": "confirm_sources"}
        result = decide(state, proposal, "turn-8")
        self.assertEqual(result["code"], "SOURCES_INCOMPLETE")

    def test_depth_change_keeps_sources_and_invalidates_profile(self):
        state = empty("draft-7")
        state["task"] = "Витрина"
        state["tables"]["orders"] = {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}
        state["confirmed"] = True
        state["profile"] = {"id": "report-5"}
        result = decide(state, {"depth": 4}, "turn-8")
        self.assertEqual((result["state"]["profile"], result["state"]["tables"]), (None, state["tables"]))


class DemoTransitionTest(unittest.TestCase):
    """Проверяет переходы между этапами после изменения сведений."""

    def test_old_profile_result_cannot_replace_changed_sources(self):
        state = empty("draft-7")
        state["task"] = "Витрина"
        state["tables"]["orders"] = {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {}}
        state["confirmed"] = True
        started = decide(state, {}, "turn-8")
        changed = decide(started["state"], {"facts": [{"kind": "subscription", "table": "orders", "name": "", "value": "new_feed"}]}, "turn-9")
        result = complete(changed["state"], started["action"], {"id": "old-report"})
        self.assertEqual((result["code"], result["state"]["profile"]), ("STALE_JOB", None))

    def test_ambiguous_proposal_cannot_apply_its_facts(self):
        state = empty("draft-7")
        result = decide(state, {"facts": [{"kind": "table", "table": "maybe_orders", "name": "", "value": ""}], "uncertainty": "Название таблицы неясно"}, "turn-8")
        self.assertEqual((result["code"], result["state"]["tables"]), ("AMBIGUOUS", {}))

    def test_description_cannot_become_final_name(self):
        state = empty("draft-7")
        state["title"] = "Витрина заказов"
        result = decide(state, {"description": "Витрина заказов"}, "turn-8")
        self.assertEqual(result["state"]["title"], "Витрина заказов")
        self.assertEqual(result["state"]["target"], "")
        renamed = decide(result["state"], {"target": "mart_orders"}, "turn-9")
        self.assertEqual(renamed["state"]["title"], "Витрина заказов")
        self.assertEqual(renamed["state"]["target"], "mart_orders")

    def test_source_question_names_agent_action(self):
        state = empty("draft-7")
        result = decide(state, {"description": "Витрина заказов"}, "turn-8")
        self.assertEqual(result["state"]["activity"], "Проверяю сведения об источниках")

    def test_missing_schema_names_specific_action_within_source_stage(self):
        state = empty("draft-7")
        result = decide(state, {"description": "Витрина заказов", "facts": [{"kind": "table", "table": "orders", "name": "", "value": ""}]}, "turn-8")
        self.assertEqual(result["state"]["activity"], "Уточняю схему таблицы orders")

    def test_action_history_remembers_triggering_turn(self):
        state = empty("draft-7")
        result = decide(state, {"description": "Витрина заказов"}, "turn-8")
        self.assertEqual(result["state"]["progress"][-1]["turn"], "turn-8")


class DemoQuestionTest(unittest.TestCase):
    """Проверяет причины уточнений, не зависящие от текста модели."""

    def test_multiple_missing_values_are_returned_together(self):
        state = empty("draft-7")
        state["task"] = "Витрина"
        state["tables"]["orders"] = {"schema": "sales", "subscription": "", "attributes": {"id": "bigint"}, "keys": [], "partition": "нет", "relations": {}}
        state["tables"]["payments"] = {"schema": "", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {"orders": "id"}}
        expected = [reason("MISSING_KEY", "orders"), reason("MISSING_SUBSCRIPTION", "orders"), reason("MISSING_RELATION", "orders"), reason("MISSING_SCHEMA", "payments")]
        self.assertEqual(gaps(state), expected)
        result = decide(state, {}, "turn-8")
        self.assertEqual(result["state"]["clarification"], {"turn": "turn-8", "reasons": expected})
        self.assertEqual(result["state"]["question"], "")
        self.assertIsNone(result["action"])

    def test_question_text_does_not_change_missing_fields(self):
        state = empty("draft-7")
        state["question"] = "Какую информацию добавить?"
        first = gaps(state)
        state["question"] = "Совершенно другая формулировка"
        self.assertEqual(gaps(state), first)

    def test_ambiguity_keeps_specific_reason_and_no_partial_facts(self):
        result = decide(empty("draft-7"), {"uncertainty": "Неясна таблица", "description": "Не сохранять"}, "turn-8")
        self.assertEqual(result["state"]["clarification"]["reasons"], [reason("AMBIGUOUS_INPUT", detail="Неясна таблица")])
        self.assertEqual(result["state"]["task"], "")
