import unittest

from workflow.commands import AddTaskDetails
from workflow.events import InterpretedTurn, Proposal, ToolName
from workflow.process import (
    CreationProcess,
    Decision,
    DraftSnapshot,
    Receipt,
    SaveOutcome,
    ToolCall,
)


class Drafts:
    """Сохраняет порядок обращений процесса к черновикам."""

    def __init__(self, trace, replay=False):
        self.trace = trace
        self.replay = replay

    async def receipt(self, draft, event):
        self.trace.append("receipt")
        if self.replay:
            return Receipt(event, 7, 11)
        raise KeyError("Event cannot be found")

    async def load(self, draft):
        self.trace.append("load")
        return DraftSnapshot(7, "state")

    async def commit(self, draft, event, state, records):
        self.trace.append(("commit", state))
        return SaveOutcome(Receipt(event, 8, 12), True)


class Rules:
    """Возвращает действие для проверки порядка сохранения и запуска."""

    def __init__(self, trace):
        self.trace = trace

    def turn(self, state, proposal):
        self.trace.append("rule")
        return Decision(
            "updated-state",
            (),
            (ToolCall("action-4", ToolName("search"), "inputs-2", "facts-2"),),
        )


class Tools:
    """Сохраняет начало вызова инструмента для проверки порядка."""

    def __init__(self, trace):
        self.trace = trace

    async def start(self, action, tool, signature, inputs):
        self.trace.append("start")
        return "started"


class ProcessContractsTest(unittest.TestCase):
    """Проверяет результат одного хода управляющего процесса."""

    def test_receipt_cannot_have_negative_version(self):
        with self.assertRaisesRegex(ValueError, "Draft version cannot be negative"):
            Receipt("turn-8", -1, 13)


class ProcessFlowTest(unittest.IsolatedAsyncioTestCase):
    """Проверяет сохранение решения до вызова инструмента."""

    async def test_process_starts_tool_after_commit(self):
        trace = []
        process = CreationProcess(Drafts(trace), Rules(trace), Tools(trace))
        await process.advance(
            InterpretedTurn(
                "draft-3",
                "turn-8",
                7,
                Proposal("user-5", "chat", (AddTaskDetails("Задача", ()),), ()),
            )
        )
        self.assertEqual(
            trace, ["receipt", "load", "rule", ("commit", "updated-state"), "start"]
        )

    async def test_repeated_event_does_not_start_tool(self):
        trace = []
        process = CreationProcess(Drafts(trace, True), Rules(trace), Tools(trace))
        await process.advance(
            InterpretedTurn(
                "draft-3",
                "turn-8",
                7,
                Proposal("user-5", "chat", (AddTaskDetails("Задача", ()),), ()),
            )
        )
        self.assertEqual(trace, ["receipt"])

    async def test_outdated_turn_does_not_commit(self):
        trace = []
        process = CreationProcess(Drafts(trace), Rules(trace), Tools(trace))
        with self.assertRaisesRegex(
            ValueError, "Turn cannot use an outdated draft version"
        ):
            await process.advance(
                InterpretedTurn(
                    "draft-3",
                    "turn-8",
                    6,
                    Proposal("user-5", "chat", (AddTaskDetails("Задача", ()),), ()),
                )
            )

    async def test_duplicate_commit_does_not_start_tool(self):
        trace = []
        outcome = SaveOutcome(Receipt("turn-8", 8, 12), False)
        await outcome.launch(
            (ToolCall("action-4", ToolName("search"), "inputs-2", "facts-2"),),
            Tools(trace),
        )
        self.assertEqual(trace, [])
