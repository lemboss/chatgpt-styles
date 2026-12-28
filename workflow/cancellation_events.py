"""Входные события отмены, общие для координатора и демонстрации."""

from dataclasses import dataclass

from workflow.operation_runner import CancellationReport


@dataclass(frozen=True)
class CancelTurnRequested:
    draft_id: str
    event_id: str
    turn_id: str

    def __post_init__(self):
        if not all(value.strip() for value in (self.draft_id, self.event_id, self.turn_id)):
            raise ValueError("Cancellation cannot lack identity")

    async def replay(self, drafts):
        return await drafts.receipt(self.draft_id, self.event_id)

    async def advance(self, process):
        return await process.cancel_turn(self.draft_id, self.turn_id, self.event_id)


@dataclass(frozen=True)
class OperationCancellationReported:
    draft_id: str
    event_id: str
    action_id: str
    expected_external_id: str | None
    report: CancellationReport

    def __post_init__(self):
        if not all(value.strip() for value in (self.draft_id, self.event_id, self.action_id)):
            raise ValueError("Cancellation report cannot lack identity")

    async def replay(self, drafts):
        return await drafts.receipt(self.draft_id, self.event_id)

    async def advance(self, process):
        return await process.cancellation_report(
            self.draft_id, self.event_id, self.action_id, self.expected_external_id, self.report,
        )
