"""Объекты результатов и состояния внешних инструментов."""

from typing import final

from workflow.commands import SourceFact


@final
class ToolName:
    """Ограничивает имя инструмента операциями сценария создания витрины."""

    __slots__ = ("_frozen", "_name")
    _name: str
    _frozen: bool

    def __init__(self, name: str) -> None:
        if name not in (
            "search",
            "profiling",
            "prototype",
            "physical_model",
            "assembly",
        ):
            raise ValueError("Tool name cannot be unknown")
        object.__setattr__(self, "_frozen", False)
        self._name = name
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool name cannot change")
        object.__setattr__(self, name, value)

    def matches(self, name: str) -> bool:
        return self._name == name

    async def start(
        self, gateway: object, action: str, signature: str, inputs: str, turn: str | None = None
    ) -> object:
        if turn is not None:
            return await gateway.start(action, self._name, signature, inputs, turn_id=turn)
        return await gateway.start(action, self._name, signature, inputs)


@final
class Candidate:
    """Предлагает пользователю найденные сведения без автоматического выбора."""

    __slots__ = ("_facts", "_frozen", "_identifier")
    _identifier: str
    _facts: tuple[SourceFact, ...]
    _frozen: bool

    def __init__(self, candidate_id: str, facts: tuple[SourceFact, ...]) -> None:
        if not candidate_id.strip() or not facts:
            raise ValueError("Search candidate cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._identifier = candidate_id
        self._facts = facts
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Search candidate cannot change")
        object.__setattr__(self, name, value)

    def select(self, editor: object) -> object:
        return editor.candidate(self._identifier, self._facts)


@final
class SearchResult:
    """Передаёт найденные варианты на проверку пользователю."""

    __slots__ = ("_candidates", "_frozen", "_signature")
    _signature: str
    _candidates: tuple[Candidate, ...]
    _frozen: bool

    def __init__(self, input_signature: str, candidates: tuple[Candidate, ...]) -> None:
        if not input_signature.strip():
            raise ValueError("Search result cannot lack input signature")
        object.__setattr__(self, "_frozen", False)
        self._signature = input_signature
        self._candidates = candidates
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Search result cannot change")
        object.__setattr__(self, name, value)

    def accept(self, editor: object, action: str) -> object:
        return editor.search(action, self._signature, self._candidates)


@final
class ArtifactResult:
    """Передаёт ссылку на результат вычисления с версией входных данных."""

    __slots__ = ("_artifact", "_frozen", "_signature", "_tool")
    _tool: ToolName
    _signature: str
    _artifact: str
    _frozen: bool

    def __init__(self, tool: ToolName, input_signature: str, artifact_id: str) -> None:
        if tool.matches("search"):
            raise ValueError("Search cannot return an artifact result")
        if not input_signature.strip():
            raise ValueError("Tool result cannot lack input signature")
        if not artifact_id.strip():
            raise ValueError("Tool result cannot lack artifact")
        object.__setattr__(self, "_frozen", False)
        self._tool = tool
        self._signature = input_signature
        self._artifact = artifact_id
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool result cannot change")
        object.__setattr__(self, name, value)

    def accept(self, editor: object, action: str) -> object:
        return editor.artifact(action, self._tool, self._signature, self._artifact)


@final
class ToolFailure:
    """Передаёт проверяемый код ошибки без содержимого входных данных."""

    __slots__ = ("_code", "_frozen", "_signature", "_tool")
    _tool: ToolName
    _signature: str
    _code: str
    _frozen: bool

    def __init__(self, tool: ToolName, input_signature: str, code: str) -> None:
        if not input_signature.strip():
            raise ValueError("Tool failure cannot lack input signature")
        if not code.strip():
            raise ValueError("Tool failure cannot lack error code")
        object.__setattr__(self, "_frozen", False)
        self._tool = tool
        self._signature = input_signature
        self._code = code
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool failure cannot change")
        object.__setattr__(self, name, value)

    def accept(self, editor: object, action: str) -> object:
        return editor.failure(action, self._tool, self._signature, self._code)


@final
class ToolUpdate:
    """Передаёт подтверждённое состояние длительного задания."""

    __slots__ = ("_frozen", "_signature", "_status", "_tool")
    _tool: ToolName
    _signature: str
    _status: str
    _frozen: bool

    def __init__(self, tool: ToolName, input_signature: str, status: str) -> None:
        if not input_signature.strip() or not status.strip():
            raise ValueError("Tool update cannot lack input signature or status")
        object.__setattr__(self, "_frozen", False)
        self._tool = tool
        self._signature = input_signature
        self._status = status
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool update cannot change")
        object.__setattr__(self, name, value)

    def accept(self, editor: object, action: str) -> object:
        return editor.progress(action, self._tool, self._signature, self._status)
