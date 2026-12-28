"""Локальный исполнитель: адресная отмена только рабочих coroutine."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class CancellationReport:
    """Результат отмены или сверки, подтверждённый адаптером."""

    status: Literal["cancelled", "cancel_requested", "cancel_unconfirmed", "finished_after_interrupt"]
    code: str = ""
    external_id: str | None = None

    def __post_init__(self):
        if self.status not in ("cancelled", "cancel_requested", "cancel_unconfirmed", "finished_after_interrupt"):
            raise ValueError("Invalid cancellation status")


class OperationRunner:
    """Разделяет задачи координации и фактические вызовы модели/инструментов."""

    def __init__(self):
        self._locks = {}
        self._supervisors = {}
        self._work = {}
        self._reruns = {}

    def gate(self, draft):
        # Один локальный процесс API; сериализуем короткие операции черновика.
        return self._locks.setdefault(draft, asyncio.Lock())

    def launch(self, key, factory, rerun=False, log_errors=True):
        if key in self._supervisors:
            if rerun:
                self._reruns[key] = (factory, log_errors)
            return self._supervisors[key]
        task = asyncio.create_task(factory())
        self._supervisors[key] = task
        task.add_done_callback(lambda completed: self._done(key, completed, log_errors))
        return task

    def _done(self, key, task, log_errors):
        if self._supervisors.get(key) is task:
            del self._supervisors[key]
        error = None if task.cancelled() else task.exception()
        if log_errors and error is not None:
            logging.getLogger("workflow").error("Operation supervisor failed: %s", type(error).__name__)
        queued = self._reruns.pop(key, None)
        if queued is not None:
            self.launch(key, queued[0], log_errors=queued[1])

    def start(self, key, factory):
        if key in self._work:
            raise RuntimeError("Operation already running")
        task = asyncio.create_task(factory())
        self._work[key] = task
        return task

    def release(self, key, task):
        if self._work.get(key) is task:
            del self._work[key]

    def signal(self, key):
        task = self._work.get(key)
        if task is not None and not task.done():
            task.cancel()
        return task

    async def stop(self, key, timeout=0.25, signal=True):
        task = self.signal(key) if signal else self._work.get(key)
        if task is None:
            return "missing"
        await asyncio.wait({task}, timeout=timeout)
        if not task.done():
            return "pending"
        return "cancelled" if task.cancelled() else "finished"

    async def shutdown(self):
        for task in tuple(self._work.values()):
            task.cancel()
        tasks = tuple(self._supervisors.values())
        if tasks:
            # Не отменяем короткие атомарные записи вместе с рабочими вызовами.
            await asyncio.wait(tasks, timeout=2)
