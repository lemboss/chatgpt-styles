import unittest

from workflow.demo_rules import complete, decide, empty, gaps, position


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
        self.assertEqual(result["state"]["title"], "Новая витрина")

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
    """Проверяет порядок и нумерацию уточняющих вопросов."""

    def test_key_question_shows_its_place_among_source_questions(self):
        state = empty("draft-7")
        state["task"] = "Витрина заказов"
        state["tables"]["orders"] = {"schema": "sales", "subscription": "", "attributes": {"id": "bigint"}, "keys": [], "partition": "", "relations": {}}
        state["question"] = "Укажите ключ таблицы orders"
        self.assertEqual(position(state), {"current": 5, "total": 7})

    def test_early_partition_answer_cannot_renumber_key_question(self):
        state = empty("draft-7")
        state["task"] = "Витрина заказов"
        state["tables"]["orders"] = {"schema": "sales", "subscription": "", "attributes": {"id": "bigint"}, "keys": [], "partition": "нет", "relations": {}}
        state["question"] = "Укажите ключ таблицы orders"
        self.assertEqual(position(state), {"current": 5, "total": 7})

    def test_source_question_count_includes_each_known_table(self):
        state = empty("draft-7")
        state["task"] = "Витрина заказов"
        state["tables"]["orders"] = {"schema": "sales", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {"payments": "id"}}
        state["tables"]["payments"] = {"schema": "sales", "subscription": "", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {"orders": "id"}}
        state["question"] = "Укажите название подписки таблицы payments"
        self.assertEqual(position(state), {"current": 13, "total": 14})

    def test_source_questions_follow_table_order(self):
        state = empty("draft-7")
        state["task"] = "Витрина"
        state["tables"]["orders"] = {"schema": "sales", "subscription": "", "attributes": {"id": "bigint"}, "keys": [], "partition": "нет", "relations": {}}
        state["tables"]["payments"] = {"schema": "", "subscription": "feed", "attributes": {"id": "bigint"}, "keys": ["id"], "partition": "нет", "relations": {"orders": "id"}}
        self.assertEqual(gaps(state), ["Укажите ключ таблицы orders", "Укажите название подписки таблицы orders", "Укажите связь таблицы orders с другой выбранной таблицей", "Укажите схему таблицы payments"])
