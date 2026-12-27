"""Объекты согласования прототипа и целевого имени."""

from typing import final


@final
class ReviseAlgorithm:
    """Передаёт замечания к конкретной версии алгоритма."""

    __slots__ = ("_frozen", "_instructions", "_prototype")
    _prototype: str
    _instructions: str
    _frozen: bool

    def __init__(self, prototype_id: str, instructions: str) -> None:
        if not prototype_id.strip() or not instructions.strip():
            raise ValueError("Algorithm revision cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._prototype = prototype_id
        self._instructions = instructions
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Algorithm revision cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.revise(self._prototype, self._instructions)


@final
class AcceptAlgorithm:
    """Подтверждает актуальную версию алгоритма для физической модели."""

    __slots__ = ("_frozen", "_prototype")
    _prototype: str
    _frozen: bool

    def __init__(self, prototype_id: str) -> None:
        if not prototype_id.strip():
            raise ValueError("Accepted prototype cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._prototype = prototype_id
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Algorithm decision cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.accept(self._prototype)


@final
class ChangeTargetName:
    """Меняет целевое имя независимо от профилирования источников."""

    __slots__ = ("_frozen", "_name")
    _name: str
    _frozen: bool

    def __init__(self, name: str) -> None:
        if not name.strip():
            raise ValueError("Target name cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._name = name
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Target name cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.target(self._name)


@final
class RequestExplanation:
    """Запрашивает объяснение, основанное на текущем черновике."""

    __slots__ = ("_frozen", "_question")
    _question: str
    _frozen: bool

    def __init__(self, question: str) -> None:
        if not question.strip():
            raise ValueError("Explanation question cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._question = question
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Explanation question cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.explain(self._question)
