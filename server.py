"""HTTP API и поток событий демонстрационного сценария витрины."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from workflow.attachments import AttachmentError, AttachmentStore, MAX_BYTES, MAX_FILES
from workflow.cancellation_events import CancelTurnRequested
from workflow.dialog_config import dialog
from workflow.demo_service import DemoService, MockTools, TurnNotFound
from workflow.demo_storage import Conflict, FileDrafts, FormatError
from workflow.turns import public_event, public_state


class Message(BaseModel):
    """Проверяет входное сообщение и версию открытого черновика."""

    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1)
    expected_version: int = Field(ge=0)
    text: str = Field(default="", max_length=50_000)
    attachment_ids: list[str] = Field(default_factory=list, max_length=MAX_FILES)
    steer_turn_id: str = ""


class Command(BaseModel):
    """Проверяет явную предметную команду интерфейса."""

    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1)
    expected_version: int = Field(ge=0)
    proposal: dict


class Cancel(BaseModel):
    """Адресная отмена хода, независимая от версии предметного черновика."""

    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1)


class RetryReply(BaseModel):
    """Повторяет только генерацию ответа для уже обработанного хода."""

    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1)
    expected_version: int = Field(ge=0)


async def stream_events(service, identifier, cursor, document):
    index = len(document["events"]) if cursor is None or cursor < 0 or cursor > len(document["events"]) else cursor
    if cursor is None or cursor < 0 or cursor > len(document["events"]):
        payload = {"type": "snapshot", "version": document["version"], "data": {"state": public_state(document["state"])}}
        yield f"id: {index}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
    while True:
        current = await service.snapshot(identifier)
        for event in current["events"]:
            if event["id"] > index:
                index = event["id"]
                yield f"id: {index}\ndata: {json.dumps(public_event(event), ensure_ascii=False)}\n\n"
        yield ": keepalive\n\n"
        await asyncio.sleep(0.5)


async def stream_drafts(service):
    previous = None
    while True:
        drafts = await service.list()
        summaries = {item["id"]: item for item in drafts}
        if summaries != previous:
            yield f"data: {json.dumps(drafts, ensure_ascii=False)}\n\n"
            previous = summaries
        else:
            yield ": keepalive\n\n"
        await asyncio.sleep(0.5)


def matches(entry, filters):
    for name in ("turn", "stage", "tool", "kind", "outcome"):
        if filters[name] and entry[name] != filters[name]:
            return False
    return (not filters["since"] or entry["time"] >= filters["since"]) and (not filters["until"] or entry["time"] <= filters["until"])


def register(app, service):
    @app.get("/api/drafts/{identifier}/events")
    async def events(identifier: str, last_event_id: str | None = Header(None), since: int | None = Query(None)):
        try:
            document = await service.snapshot(identifier)
        except FileNotFoundError:
            raise HTTPException(404, "Draft was not found")
        cursor = since if since is not None else int(last_event_id) if last_event_id and last_event_id.isdigit() else None
        return StreamingResponse(stream_events(service, identifier, cursor, document), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/drafts/{identifier}/journal")
    async def journal(identifier: str, turn: str = "", stage: str = "", tool: str = "", kind: str = "", outcome: str = "", since: str = "", until: str = ""):
        try:
            entries = (await service.snapshot(identifier))["journal"]
        except FileNotFoundError:
            raise HTTPException(404, "Draft was not found")
        filters = {"turn": turn, "stage": stage, "tool": tool, "kind": kind, "outcome": outcome, "since": since, "until": until}
        return [entry for entry in entries if matches(entry, filters)]


def basics(app, service):
    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    @app.post("/api/drafts")
    async def create():
        document = await service.create()
        return {"id": document["id"], "version": document["version"]}

    @app.get("/api/drafts")
    async def listing():
        return await service.list()

    @app.get("/api/drafts/events")
    async def draft_updates():
        return StreamingResponse(stream_drafts(service), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def attachment_routes(app, attachments):
    @app.post("/api/attachments")
    async def upload(request: Request, x_file_name: str = Header(...)):
        length = request.headers.get("content-length")
        if length and length.isdecimal() and int(length) > MAX_BYTES:
            raise HTTPException(413, "Файл больше 10 МиБ")
        try:
            name = unquote(x_file_name, errors="strict")
            async with asyncio.timeout(35):
                return await attachments.upload(name, request.stream())
        except AttachmentError as error:
            raise HTTPException(error.status, str(error))
        except UnicodeError:
            raise HTTPException(422, "Недопустимое имя файла")
        except TimeoutError:
            raise HTTPException(408, "Загрузка файла заняла слишком много времени")

    @app.delete("/api/attachments/{identifier}")
    async def remove(identifier: str):
        attachments.remove(identifier)
        return {"status": "ok"}


def writes(app, service, attachments):
    @app.post("/api/drafts/{identifier}/messages")
    async def message(identifier: str, payload: Message):
        try:
            files = []
            if payload.attachment_ids:
                document = await service.snapshot(identifier)
                prior = next((item for item in document["state"]["messages"] if item["id"] == payload.event_id and item["role"] == "user"), {})
                files = attachments.resolve(payload.attachment_ids, prior.get("attachments", []))
            receipt = await service.receive(identifier, payload.event_id, payload.expected_version, payload.text, files, payload.steer_turn_id)
            await service.schedule_message(identifier, payload.event_id)
            return {"event_id": payload.event_id, **receipt}
        except FileNotFoundError:
            raise HTTPException(404, "Draft was not found")
        except Conflict:
            raise HTTPException(409, "Draft version has changed")
        except AttachmentError as error:
            raise HTTPException(error.status, str(error))
        except ValueError as error:
            raise HTTPException(422, str(error))

    @app.post("/api/drafts/{identifier}/turns/{turn}/cancel")
    async def cancel(identifier: str, turn: str, payload: Cancel):
        try:
            receipt = await service.advance(CancelTurnRequested(identifier, payload.event_id, turn))
            return {"event_id": payload.event_id, "turn_id": turn, "version": receipt["version"], "cursor": receipt["cursor"]}
        except (FileNotFoundError, TurnNotFound):
            raise HTTPException(404, "Draft or turn was not found")
        except Conflict:
            raise HTTPException(409, "Cancellation identifier was reused")
        except ValueError as error:
            raise HTTPException(422, str(error))

    @app.post("/api/drafts/{identifier}/turns/{turn}/retry-reply")
    async def retry_reply(identifier: str, turn: str, payload: RetryReply):
        try:
            receipt = await service.retry_reply(identifier, turn, payload.event_id, payload.expected_version)
            return {"event_id": payload.event_id, **receipt}
        except (FileNotFoundError, TurnNotFound):
            raise HTTPException(404, "Draft or turn was not found")
        except Conflict:
            raise HTTPException(409, "Reply cannot be retried")

    @app.post("/api/drafts/{identifier}/commands")
    async def command(identifier: str, payload: Command):
        try:
            receipt = await service.command(identifier, payload.event_id, payload.expected_version, payload.proposal)
            return {"event_id": payload.event_id, **receipt}
        except FileNotFoundError:
            raise HTTPException(404, "Draft was not found")
        except Conflict:
            raise HTTPException(409, "Draft version has changed")
        except ValueError as error:
            raise HTTPException(422, str(error))


def create_app(service=None, attachments=None):
    service = service or DemoService(FileDrafts(os.getenv("MART_DATA_DIR", "data/drafts")), dialog(Path(__file__).with_name("config.yaml")), MockTools())

    @asynccontextmanager
    async def lifespan(app):
        await service.recover()
        try:
            yield
        finally:
            await service.close()

    app = FastAPI(lifespan=lifespan)
    attachments = attachments or AttachmentStore()
    basics(app, service)
    attachment_routes(app, attachments)
    writes(app, service, attachments)

    @app.get("/api/drafts/{identifier}")
    async def snapshot(identifier: str):
        try:
            document = await service.snapshot(identifier)
            return {"id": identifier, "version": document["version"], "cursor": len(document["events"]), "state": public_state(document["state"])}
        except FileNotFoundError:
            raise HTTPException(404, "Draft was not found")
        except FormatError:
            raise HTTPException(500, "Draft format is invalid")

    register(app, service)
    return app


app = create_app()
