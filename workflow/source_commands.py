"""Объекты изменения и выбора источников витрины."""

from typing import final


@final
class FactKey:
    """Определяет сведение, которое пользователь удаляет из выбора источников."""

    __slots__ = ("_frozen", "_kind", "_subject")
    _kind: str
    _subject: str
    _frozen: bool

    def __init__(self, kind: str, subject: str) -> None:
        if not kind.strip() or not subject.strip():
            raise ValueError("Fact key cannot be empty")
        if kind not in (
            "table",
            "schema",
            "attribute",
            "attribute_type",
            "relation",
            "key",
            "partition",
            "subscription",
        ):
            raise ValueError("Source fact kind cannot be unknown")
        object.__setattr__(self, "_frozen", False)
        self._kind = kind
        self._subject = subject
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Fact key cannot change")
        object.__setattr__(self, name, value)

    def matches(self, fact: "SourceFact") -> bool:
        return fact.matches(self._kind, self._subject)

    def same(self, kind: str, subject: str) -> bool:
        return self._kind == kind and self._subject == subject

    def apply(self, editor: object, value: str, origin: str) -> object:
        return editor.source(self._kind, self._subject, value, origin)


@final
class SourceFact:
    """Связывает значение об источнике с его предметом и происхождением."""

    __slots__ = ("_frozen", "_key", "_origin", "_value")
    _key: FactKey
    _value: str
    _origin: str
    _frozen: bool

    def __init__(self, kind: str, subject: str, value: str, origin: str) -> None:
        if (
            not kind.strip()
            or not subject.strip()
            or not value.strip()
            or not origin.strip()
        ):
            raise ValueError("Source fact cannot have empty fields")
        object.__setattr__(self, "_frozen", False)
        self._key = FactKey(kind, subject)
        self._value = value
        self._origin = origin
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Source fact cannot change")
        object.__setattr__(self, name, value)

    def matches(self, kind: str, subject: str) -> bool:
        return self._key.same(kind, subject)

    def apply(self, editor: object) -> object:
        return self._key.apply(editor, self._value, self._origin)


@final
class ChangeSources:
    """Изменяет выбранные сведения об источниках и удаляет прежние значения."""

    __slots__ = ("_frozen", "_removals", "_upserts")
    _upserts: tuple[SourceFact, ...]
    _removals: tuple[FactKey, ...]
    _frozen: bool

    def __init__(
        self, upserts: tuple[SourceFact, ...], removals: tuple[FactKey, ...]
    ) -> None:
        if not upserts and not removals:
            raise ValueError("Source change cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._upserts = upserts
        self._removals = removals
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Source change cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.sources(self._upserts, self._removals)


@final
class ChooseCandidates:
    """Передаёт проверяемый выбор пользователя из результатов поиска."""

    __slots__ = ("_choices", "_frozen", "_search")
    _search: str
    _choices: tuple[str, ...]
    _frozen: bool

    def __init__(self, search_id: str, candidate_ids: tuple[str, ...]) -> None:
        if not search_id.strip() or not candidate_ids:
            raise ValueError("Candidate choice cannot be empty")
        if any(not identifier.strip() for identifier in candidate_ids):
            raise ValueError("Candidate identifier cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._search = search_id
        self._choices = candidate_ids
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Candidate choice cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.choose(self._search, self._choices)
