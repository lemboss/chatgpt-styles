"""Объекты безопасных событий журнала и потока."""

from datetime import datetime
from typing import final


@final
class EventStamp:
    """Привязывает запись журнала к черновику, ходу, версии и времени."""

    __slots__ = ("_frozen", "_identity", "_time", "_version")
    _identity: tuple[str, str, str]
    _version: int
    _time: datetime
    _frozen: bool

    def __init__(
        self,
        draft_id: str,
        run_id: str,
        event_id: str,
        version: int,
        occurred_at: datetime,
    ) -> None:
        if (
            not draft_id.strip()
            or not run_id.strip()
            or not event_id.strip()
            or version < 0
        ):
            raise ValueError("Event stamp cannot have invalid identity or version")
        object.__setattr__(self, "_frozen", False)
        self._identity = (draft_id, run_id, event_id)
        self._version = version
        self._time = occurred_at
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Event stamp cannot change")
        object.__setattr__(self, name, value)

    def record(self, journal: object, kind: str, details: tuple[str, ...]) -> object:
        return journal.append(self._identity, self._version, self._time, kind, details)

    def publish(self, stream: object, kind: str, details: tuple[str, ...]) -> object:
        return stream.send(self._identity, self._version, kind, details)


@final
class JournalEvent:
    """Записывает типизированное безопасное событие и передаёт его в поток."""

    __slots__ = ("_details", "_frozen", "_kind", "_stamp")
    _stamp: EventStamp
    _kind: str
    _details: tuple[str, ...]
    _frozen: bool

    def __init__(self, stamp: EventStamp, kind: str, details: tuple[str, ...]) -> None:
        if not kind.strip():
            raise ValueError("Journal event cannot lack type")
        object.__setattr__(self, "_frozen", False)
        self._stamp = stamp
        self._kind = kind
        self._details = details
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Journal event cannot change")
        object.__setattr__(self, name, value)

    def record(self, journal: object) -> object:
        return self._stamp.record(journal, self._kind, self._details)

    def publish(self, stream: object) -> object:
        return self._stamp.publish(stream, self._kind, self._details)
