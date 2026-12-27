"""Предметные объекты изменения черновика витрины."""

from workflow.prototype_commands import (
    AcceptAlgorithm,
    ChangeTargetName,
    RequestExplanation,
    ReviseAlgorithm,
)
from workflow.source_commands import (
    ChangeSources,
    ChooseCandidates,
    FactKey,
    SourceFact,
)
from workflow.task_commands import (
    AddTaskDetails,
    ContinueAfterProfiling,
    ReplaceTaskDescription,
    SetProfilingDepth,
)

__all__ = (
    "AcceptAlgorithm",
    "AddTaskDetails",
    "ChangeSources",
    "ChangeTargetName",
    "ChooseCandidates",
    "ContinueAfterProfiling",
    "FactKey",
    "ReplaceTaskDescription",
    "RequestExplanation",
    "ReviseAlgorithm",
    "SetProfilingDepth",
    "SourceFact",
)
