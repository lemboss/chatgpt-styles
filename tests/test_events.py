import unittest

from workflow.commands import AddTaskDetails
from workflow.events import (
    ArtifactResult,
    InterpretedTurn,
    Proposal,
    ToolFailed,
    ToolFailure,
    ToolName,
    ToolSucceeded,
)


class TurnProcess:
    """Сохраняет переданный ход для проверки отправки события."""

    def __init__(self):
        self.calls = []

    async def turn(self, draft, event, version, proposal):
        self.calls.append((draft, event, version, proposal))
        return "accepted"


class EventContractsTest(unittest.TestCase):
    """Проверяет, что события содержат данные для безопасного продвижения."""

    def test_turn_cannot_lack_action_and_uncertainty(self):
        with self.assertRaisesRegex(ValueError, "Turn proposal cannot be empty"):
            Proposal("user-5", "chat", (), ())

    def test_tool_result_cannot_lack_input_signature(self):
        with self.assertRaisesRegex(
            ValueError, "Tool result cannot lack input signature"
        ):
            ArtifactResult(ToolName("profiling"), "", "report-9")

    def test_search_cannot_be_an_artifact_result(self):
        with self.assertRaisesRegex(
            ValueError, "Search cannot return an artifact result"
        ):
            ArtifactResult(ToolName("search"), "inputs-2", "artifact-9")

    def test_tool_completion_cannot_lack_action_identifier(self):
        with self.assertRaisesRegex(ValueError, "Tool event cannot lack identity"):
            ToolSucceeded(
                "draft-3",
                "event-8",
                "",
                ArtifactResult(ToolName("profiling"), "inputs-2", "report-9"),
            )

    def test_tool_failure_cannot_lack_input_signature(self):
        with self.assertRaisesRegex(
            ValueError, "Tool failure cannot lack input signature"
        ):
            ToolFailed(
                "draft-3",
                "event-8",
                "action-5",
                ToolFailure(ToolName("profiling"), "", "SPARK_FAILED"),
            )


class EventDispatchTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет поведение входного события как объекта."""

    async def test_turn_dispatches_its_data_to_process(self):
        process = TurnProcess()
        proposal = Proposal("user-5", "chat", (AddTaskDetails("Задача", ()),), ())
        await InterpretedTurn("draft-3", "turn-8", 7, proposal).advance(process)
        self.assertEqual(process.calls, [("draft-3", "turn-8", 7, proposal)])
