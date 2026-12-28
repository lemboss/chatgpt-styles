"""Файловое хранилище черновиков демонстрационного сценария."""

import asyncio
import fcntl
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import final

from workflow.turns import migrate


class Conflict(Exception):
    """Сообщает о попытке заменить более новую версию черновика."""


class FormatError(Exception):
    """Сообщает о повреждённом или неподдерживаемом файле черновика."""


def updated(document, expected, state, records, receipt, fingerprint, journal):
    if receipt and receipt in document["receipts"]:
        if document["receipts"][receipt]["fingerprint"] != fingerprint:
            raise Conflict("Turn identifier was reused with different content")
        return False
    if document["version"] != expected:
        raise Conflict("Draft version has changed")
    if state is None:
        if not receipt or records or journal:
            raise ValueError("Receipt-only update cannot change state")
        document["receipts"][receipt] = {"version": expected, "cursor": len(document["events"]), "fingerprint": fingerprint}
        return True
    version = expected + 1
    for record in records:
        document["events"].append({"id": len(document["events"]) + 1, "version": version, "type": record["type"], "data": record["data"]})
    document["version"] = version
    document["state"] = state
    document["journal"].extend(journal)
    if receipt:
        document["receipts"][receipt] = {"version": version, "cursor": len(document["events"]), "fingerprint": fingerprint}
    return True


@final
class FileDrafts:
    """Хранит один черновик и его события в одном атомарно заменяемом файле."""

    __slots__ = ("_root",)

    def __init__(self, path):
        self._root = Path(path)
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, identifier):
        if not re.fullmatch(r"[a-zA-Z0-9-]{1,80}", identifier):
            raise ValueError("Draft identifier is invalid")
        return self._root / f"{identifier}.json"

    def _read(self, identifier):
        with self._path(identifier).open(encoding="utf-8") as source:
            try:
                document = json.load(source)
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise FormatError("Draft file is damaged") from error
        if not isinstance(document, dict) or document.get("format") != 1 or document.get("id") != identifier or not isinstance(document.get("events"), list) or not isinstance(document.get("state"), dict):
            raise FormatError("Draft format is unsupported")
        migrate(document["state"])
        return document

    def _lock(self, identifier):
        self._path(identifier)
        path = self._root / f"{identifier}.lock"
        handle = path.open("a+b")
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return handle
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    handle.close()
                    raise TimeoutError("Draft lock timed out")
                time.sleep(0.05)

    def _write(self, identifier, document):
        descriptor, name = tempfile.mkstemp(prefix=f"{identifier}.", suffix=".tmp", dir=self._root)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                json.dump(document, target, ensure_ascii=False, separators=(",", ":"))
                target.flush()
                os.fsync(target.fileno())
            os.replace(name, self._path(identifier))
            directory = os.open(self._root, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def _create(self, identifier, state):
        self._path(identifier)
        handle = self._lock(identifier)
        try:
            if self._path(identifier).exists():
                raise Conflict("Draft already exists")
            document = {"format": 1, "id": identifier, "version": 0, "state": state, "events": [], "journal": [], "receipts": {}}
            self._write(identifier, document)
            return document
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()

    def _commit(self, identifier, expected, state, records, receipt, fingerprint, journal):
        handle = self._lock(identifier)
        try:
            document = self._read(identifier)
            if updated(document, expected, state, records, receipt, fingerprint, journal):
                self._write(identifier, document)
            return document
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()

    async def create(self, identifier, state):
        return await asyncio.to_thread(self._create, identifier, state)

    async def load(self, identifier):
        return await asyncio.to_thread(self._read, identifier)

    async def commit(self, identifier, expected, state, records, receipt="", fingerprint="", journal=()):
        return await asyncio.to_thread(self._commit, identifier, expected, state, records, receipt, fingerprint, journal)

    async def events(self, identifier, cursor):
        return [event for event in (await self.load(identifier))["events"] if event["id"] > cursor]

    async def list(self):
        def scan():
            return [self._read(path.stem) for path in self._root.glob("*.json")]
        return await asyncio.to_thread(scan)
