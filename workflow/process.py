"""Объекты, координирующие события и действия создания витрины."""

from typing import final

from workflow.events import ToolName


@final
class Receipt:
    """Подтверждает сохранённый ход без копирования состояния интерфейса."""

    __slots__ = ("_cursor", "_event", "_frozen", "_version")
    _event: str
    _version: int
    _cursor: int
    _frozen: bool

    def __init__(self, event_id: str, draft_version: int, last_event_id: int) -> None:
        if not event_id.strip():
            raise ValueError("Receipt event cannot be empty")
        if draft_version < 0:
            raise ValueError("Draft version cannot be negative")
        if last_event_id < 0:
            raise ValueError("Last event identifier cannot be negative")
        object.__setattr__(self, "_frozen", False)
        self._event = event_id
        self._version = draft_version
        self._cursor = last_event_id
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Receipt cannot change")
        object.__setattr__(self, name, value)

    def matches(self, event_id: str) -> bool:
        return self._event == event_id

    def publish(self, sink: object) -> object:
        return sink.accept(self._event, self._version, self._cursor)


@final
class DraftSnapshot:
    """Предоставляет правилам версию и данные прочитанного черновика."""

    __slots__ = ("_frozen", "_state", "_version")
    _version: int
    _state: object
    _frozen: bool

    def __init__(self, version: int, state: object) -> None:
        if version < 0:
            raise ValueError("Draft version cannot be negative")
        object.__setattr__(self, "_frozen", False)
        self._version = version
        self._state = state
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Draft snapshot cannot change")
        object.__setattr__(self, name, value)

    def turn(self, version: int, proposal: object, rules: object) -> object:
        if version != self._version:
            raise ValueError("Turn cannot use an outdated draft version")
        return rules.turn(self._state, proposal)

    def success(self, action: str, result: object, rules: object) -> object:
        return rules.success(self._state, action, result)

    def failure(self, action: str, result: object, rules: object) -> object:
        return rules.failure(self._state, action, result)

    def progress(self, action: str, result: object, rules: object) -> object:
        return rules.progress(self._state, action, result)

    def cancel(self, turn: str, rules: object) -> object:
        return rules.cancel(self._state, turn)

    def cancellation_report(self, action: str, external_id: str | None, report: object, rules: object) -> object:
        return rules.cancellation_report(self._state, action, external_id, report)


@final
class ToolCall:
    """Запускает разрешённое действие с сохранённой версией входных данных."""

    __slots__ = ("_frozen", "_identity", "_inputs", "_signature", "_turn")
    _identity: tuple[str, ToolName]
    _turn: str | None
    _signature: str
    _inputs: str
    _frozen: bool

    def __init__(
        self, action_id: str, tool: ToolName, input_signature: str, inputs_ref: str, turn_id: str | None = None
    ) -> None:
        if (
            not action_id.strip()
            or not input_signature.strip()
            or not inputs_ref.strip()
        ):
            raise ValueError("Tool call cannot lack action or input reference")
        object.__setattr__(self, "_frozen", False)
        self._identity = (action_id, tool)
        self._signature = input_signature
        self._inputs = inputs_ref
        self._turn = turn_id
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Tool call cannot change")
        object.__setattr__(self, name, value)

    async def start(self, gateway: object) -> object:
        return await self._identity[1].start(
            gateway, self._identity[0], self._signature, self._inputs, self._turn
        )


@final
class Decision:
    """Сохраняет новое состояние и события до запуска разрешённых вызовов."""

    __slots__ = ("_calls", "_events", "_frozen", "_state")
    _state: object
    _events: tuple[object, ...]
    _calls: tuple[ToolCall, ...]
    _frozen: bool

    def __init__(
        self, state: object, events: tuple[object, ...], calls: tuple[ToolCall, ...]
    ) -> None:
        object.__setattr__(self, "_frozen", False)
        self._state = state
        self._events = events
        self._calls = calls
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Process decision cannot change")
        object.__setattr__(self, name, value)

    async def commit(
        self, drafts: object, tools: object, draft: str, event: str
    ) -> Receipt:
        outcome = await drafts.commit(draft, event, self._state, self._events)
        return await outcome.launch(self._calls, tools)


@final
class SaveOutcome:
    """Исключает повторный запуск инструмента после повторной доставки события."""

    __slots__ = ("_fresh", "_frozen", "_receipt")
    _receipt: Receipt
    _fresh: bool
    _frozen: bool

    def __init__(self, receipt: Receipt, fresh: bool) -> None:
        object.__setattr__(self, "_frozen", False)
        self._receipt = receipt
        self._fresh = fresh
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Save outcome cannot change")
        object.__setattr__(self, name, value)

    async def launch(self, calls: tuple[ToolCall, ...], tools: object) -> Receipt:
        if self._fresh:
            for call in calls:
                await call.start(tools)
        return self._receipt


@final
class CreationProcess:
    """Продвигает черновик по одному событию до ближайшей точки ожидания."""

    __slots__ = ("_drafts", "_frozen", "_rules", "_tools")
    _drafts: object
    _rules: object
    _tools: object
    _frozen: bool

    def __init__(self, drafts: object, rules: object, tools: object) -> None:
        object.__setattr__(self, "_frozen", False)
        self._drafts = drafts
        self._rules = rules
        self._tools = tools
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Creation process cannot change")
        object.__setattr__(self, name, value)

    async def advance(self, event: object) -> Receipt:
        try:
            return await event.replay(self._drafts)
        except KeyError:
            return await event.advance(self)

    async def turn(
        self, draft: str, event: str, version: int, proposal: object
    ) -> Receipt:
        snapshot = await self._drafts.load(draft)
        decision = snapshot.turn(version, proposal, self._rules)
        return await decision.commit(self._drafts, self._tools, draft, event)

    async def success(
        self, draft: str, event: str, action: str, result: object
    ) -> Receipt:
        snapshot = await self._drafts.load(draft)
        decision = snapshot.success(action, result, self._rules)
        return await decision.commit(self._drafts, self._tools, draft, event)

    async def failure(
        self, draft: str, event: str, action: str, result: object
    ) -> Receipt:
        snapshot = await self._drafts.load(draft)
        decision = snapshot.failure(action, result, self._rules)
        return await decision.commit(self._drafts, self._tools, draft, event)

    async def progress(
        self, draft: str, event: str, action: str, result: object
    ) -> Receipt:
        snapshot = await self._drafts.load(draft)
        decision = snapshot.progress(action, result, self._rules)
        return await decision.commit(self._drafts, self._tools, draft, event)

    async def cancel_turn(self, draft: str, turn: str, event: str) -> Receipt:
        snapshot = await self._drafts.load(draft)
        decision = snapshot.cancel(turn, self._rules)
        return await decision.commit(self._drafts, self._tools, draft, event)

    async def cancellation_report(
        self, draft: str, event: str, action: str, external_id: str | None, report: object
    ) -> Receipt:
        snapshot = await self._drafts.load(draft)
        decision = snapshot.cancellation_report(action, external_id, report, self._rules)
        return await decision.commit(self._drafts, self._tools, draft, event)
