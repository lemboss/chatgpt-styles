"""Объекты задания и решения после профилирования."""

from typing import final


@final
class AddTaskDetails:
    """Добавляет часть задания и ссылки на файлы к черновику."""

    __slots__ = ("_files", "_frozen", "_text")
    _text: str
    _files: tuple[str, ...]
    _frozen: bool

    def __init__(self, text: str, file_ids: tuple[str, ...]) -> None:
        if not text.strip() and not file_ids:
            raise ValueError("Task details cannot be empty")
        if any(not identifier.strip() for identifier in file_ids):
            raise ValueError("File reference cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._text = text
        self._files = file_ids
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Task details cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.add_task(self._text, self._files)


@final
class ReplaceTaskDescription:
    """Заменяет согласованное описание задания после исправления пользователя."""

    __slots__ = ("_frozen", "_text")
    _text: str
    _frozen: bool

    def __init__(self, text: str) -> None:
        if not text.strip():
            raise ValueError("Task description cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._text = text
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Task description cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.replace_task(self._text)


@final
class SetProfilingDepth:
    """Задаёт глубину просмотра для существующего профилирования."""

    __slots__ = ("_depth", "_frozen")
    _depth: int
    _frozen: bool

    def __init__(self, depth: int) -> None:
        if depth < 1:
            raise ValueError("Profiling depth cannot be less than one")
        object.__setattr__(self, "_frozen", False)
        self._depth = depth
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Profiling depth cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.depth(self._depth)


@final
class ContinueAfterProfiling:
    """Подтверждает актуальный отчёт перед генерацией прототипа."""

    __slots__ = ("_frozen", "_report")
    _report: str
    _frozen: bool

    def __init__(self, report_id: str) -> None:
        if not report_id.strip():
            raise ValueError("Profiling report cannot be empty")
        object.__setattr__(self, "_frozen", False)
        self._report = report_id
        object.__setattr__(self, "_frozen", True)

    def __setattr__(self, name: str, value: object) -> None:
        if self._frozen:
            raise AttributeError("Profiling decision cannot change")
        object.__setattr__(self, name, value)

    def apply(self, editor: object) -> object:
        return editor.continue_profile(self._report)
