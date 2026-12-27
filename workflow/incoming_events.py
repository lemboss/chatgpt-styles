"""Входные события, продвигающие создание витрины."""

from typing import final

from workflow.tool_results import ArtifactResult, SearchResult, ToolFailure, ToolUpdate


@final
class Proposal:
    """Применяет распознанные команды и сохраняет причины уточнения."""

    __slots__ = ("_commands", "_frozen", "_origin", "_uncertainties")
    _origin: tuple[str, str]
    _commands: tuple[object, ...]
    _uncertainties: tuple[str, ...]
    _frozen: bool

    def __init__(
        self,
        actor_id: str,
        source: str,
        commands: tuple[object, ...],
        uncertainties: tuple[str, ...],
    ) -> None:
        if not commands and not uncertainties:
            raise ValueError("Turn proposal cannot be empty")
        if not actor_id.strip() or source not in ("chat", "interface"):
            raise ValueError("Turn origin cannot be invalid")
        object.__setattr__(self, "_frozen", False)
        self._origin = (actor_id, source)
        self._commands = commands
        self._uncertainties = uncertainties
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Turn proposal cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        editor.begin(self._origin[0], self._origin[1])
        for command in self._commands:
            command.apply(editor)
        return editor.finish(self._uncertainties)


@final
class InterpretedTurn:
    """Передаёт разобранный ход пользователя управляющему процессу."""

    __slots__ = ("_frozen", "_identity", "_proposal", "_version")
    _identity: tuple[str, str]
    _version: int
    _proposal: Proposal
    _frozen: bool

    def __init__(
        self, draft_id: str, event_id: str, base_version: int, proposal: Proposal
    ) -> None:
        if not draft_id.strip() or not event_id.strip() or base_version < 0:
            raise ValueError("Turn identity or version cannot be invalid")
        object.__setattr__(self, "_frozen", False)
        self._identity = (draft_id, event_id)
        self._version = base_version
        self._proposal = proposal
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Interpreted turn cannot change")
        object.__setattr__(self, name, value)

    async def replay(self, drafts: object) -> object:
        return await drafts.receipt(self._identity[0], self._identity[1])

    async def advance(self, process: object) -> object:
        return await process.turn(
            self._identity[0], self._identity[1], self._version, self._proposal
        )


@final
class ToolSucceeded:
    """Продвигает процесс после успешного завершения вызова инструмента."""

    __slots__ = ("_action", "_frozen", "_identity", "_result")
    _identity: tuple[str, str]
    _action: str
    _result: SearchResult | ArtifactResult
    _frozen: bool

    def __init__(
        self,
        draft_id: str,
        event_id: str,
        action_id: str,
        result: SearchResult | ArtifactResult,
    ) -> None:
        if not draft_id.strip() or not event_id.strip() or not action_id.strip():
            raise ValueError("Tool event cannot lack identity")
        object.__setattr__(self, "_frozen", False)
        self._identity = (draft_id, event_id)
        self._action = action_id
        self._result = result
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool success cannot change")
        object.__setattr__(self, name, value)

    async def replay(self, drafts: object) -> object:
        return await drafts.receipt(self._identity[0], self._identity[1])

    async def advance(self, process: object) -> object:
        return await process.success(
            self._identity[0], self._identity[1], self._action, self._result
        )


@final
class ToolFailed:
    """Продвигает процесс после отказа вызванного инструмента."""

    __slots__ = ("_action", "_failure", "_frozen", "_identity")
    _identity: tuple[str, str]
    _action: str
    _failure: ToolFailure
    _frozen: bool

    def __init__(
        self, draft_id: str, event_id: str, action_id: str, failure: ToolFailure
    ) -> None:
        if not draft_id.strip() or not event_id.strip() or not action_id.strip():
            raise ValueError("Tool event cannot lack identity")
        object.__setattr__(self, "_frozen", False)
        self._identity = (draft_id, event_id)
        self._action = action_id
        self._failure = failure
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool failure event cannot change")
        object.__setattr__(self, name, value)

    async def replay(self, drafts: object) -> object:
        return await drafts.receipt(self._identity[0], self._identity[1])

    async def advance(self, process: object) -> object:
        return await process.failure(
            self._identity[0], self._identity[1], self._action, self._failure
        )


@final
class ToolProgress:
    """Сохраняет подтверждённое продвижение выполняющегося задания."""

    __slots__ = ("_action", "_frozen", "_identity", "_update")
    _identity: tuple[str, str]
    _action: str
    _update: ToolUpdate
    _frozen: bool

    def __init__(
        self, draft_id: str, event_id: str, action_id: str, update: ToolUpdate
    ) -> None:
        if not draft_id.strip() or not event_id.strip() or not action_id.strip():
            raise ValueError("Tool event cannot lack identity")
        object.__setattr__(self, "_frozen", False)
        self._identity = (draft_id, event_id)
        self._action = action_id
        self._update = update
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool progress cannot change")
        object.__setattr__(self, name, value)

    async def replay(self, drafts: object) -> object:
        return await drafts.receipt(self._identity[0], self._identity[1])

    async def advance(self, process: object) -> object:
        return await process.progress(
            self._identity[0], self._identity[1], self._action, self._update
        )
