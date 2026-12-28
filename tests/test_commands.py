import unittest
from dataclasses import FrozenInstanceError

from workflow.commands import (
    AddTaskDetails,
    ChangeSources,
    ChooseCandidates,
    SourceFact,
)


class CommandEditor:
    """Сохраняет обращения команд для проверки предметного действия."""

    def __init__(self):
        self.calls = []

    def add_task(self, text, files):
        self.calls.append((text, files))
        return "saved"


class CommandContractsTest(unittest.TestCase):
    """Проверяет обязательные данные и неизменяемость предметных команд."""

    def test_task_details_cannot_be_empty(self):
        with self.assertRaisesRegex(ValueError, "Task details cannot be empty"):
            AddTaskDetails("", ())

    def test_file_reference_cannot_be_empty(self):
        with self.assertRaisesRegex(ValueError, "File reference cannot be empty"):
            AddTaskDetails("", ("",))

    def test_source_fact_kind_cannot_be_unknown(self):
        with self.assertRaisesRegex(ValueError, "Source fact kind cannot be unknown"):
            SourceFact("unmapped", "table-8", "value-7", "file-3")

    def test_source_change_cannot_be_empty(self):
        with self.assertRaisesRegex(ValueError, "Source change cannot be empty"):
            ChangeSources((), ())

    def test_candidate_choice_cannot_be_empty(self):
        with self.assertRaisesRegex(ValueError, "Candidate choice cannot be empty"):
            ChooseCandidates("search-7", ())

    def test_candidate_choice_cannot_contain_empty_identifier(self):
        with self.assertRaisesRegex(ValueError, "Candidate identifier cannot be empty"):
            ChooseCandidates("search-7", ("candidate-4", ""))

    def test_command_cannot_change_after_creation(self):
        with self.assertRaises((FrozenInstanceError, AttributeError)):
            AddTaskDetails("Построить витрину", ()).text = "Другая задача"


class CommandApplicationTest(unittest.TestCase):
    """Проверяет исполнение предметных команд."""

    def test_task_details_apply_to_editor(self):
        editor = CommandEditor()
        AddTaskDetails("Построить витрину", ("file-29",)).apply(editor)
        self.assertEqual(editor.calls, [("Построить витрину", ("file-29",))])
