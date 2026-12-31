"""Стадирование извлечённого текста и запуск ридера вне процесса API."""

import asyncio
import csv
import io
import json
import re
import sys
import time
import unicodedata
from pathlib import Path
from uuid import uuid4

from workflow.attachment_reader import EXTENSIONS, MAX_BYTES, MAX_TEXT

MAX_FILES = 5
MAX_STAGED = 100
TTL = 3600
MAX_OUTPUT = 128 * 1024
READ_TIMEOUT = 15


class AttachmentError(ValueError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def validate_name(name):
    if not name or len(name) > 180 or re.search(r'[/\\]', name) or any(unicodedata.category(char) in ('Cc', 'Cf') for char in name) or name in ('.', '..'):
        raise AttachmentError('Недопустимое имя файла')
    extension = Path(name).suffix.lower()
    if extension not in EXTENSIONS:
        raise AttachmentError('Формат файла не поддерживается', 415)
    return extension


def metadata(item):
    result = {key: item[key] for key in ('id', 'name', 'size', 'extension', 'truncated')}
    if 'preview' in item:
        result['preview'] = item['preview']
    if item['extension'] in ('.csv', '.tsv', '.xlsx') and item.get('text'):
        text = item['text']
        if item['extension'] == '.xlsx':
            text = text.split('\n', 2)[-1]
        rows = list(csv.reader(io.StringIO(text), delimiter=',' if item['extension'] == '.csv' else '\t'))[:4]
        if rows and rows[0]:
            columns = [cell[:80] for cell in rows[0][:4]]
            result['preview'] = {'title': Path(item['name']).stem.capitalize(), 'columns': columns,
                                 'rows': [[cell[:80] for cell in row[:len(columns)]] for row in rows[1:]]}
    return result


def file_context(items):
    return [{'name': item['name'], 'text': item['text'], 'truncated': item['truncated']} for item in items]


async def exchange(process, data):
    async def write():
        try:
            process.stdin.write(data)
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            process.stdin.close()

    writer = asyncio.create_task(write())
    try:
        parts = bytearray()
        while chunk := await process.stdout.read(16384):
            parts.extend(chunk)
            if len(parts) > MAX_OUTPUT:
                raise AttachmentError('Результат извлечения превысил допустимый размер')
        await writer
        if await process.wait():
            raise AttachmentError('Ридер не смог обработать файл')
        return json.loads(parts)
    finally:
        if not writer.done():
            writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)


class AttachmentReader:
    async def read(self, data, extension):
        command = [sys.executable, '-I', '-B', str(Path(__file__).with_name('attachment_reader.py')), extension]
        # Локальный ридер не получает ключи LLM, прокси и прочие переменные API.
        environment = {'LANG': 'en_US.UTF-8'}
        try:
            process = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
                                                          stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                          env=environment, cwd='/tmp')
        except OSError as error:
            raise AttachmentError('Ридер недоступен', 503) from error
        try:
            result = await asyncio.wait_for(exchange(process, data), READ_TIMEOUT)
        except TimeoutError as error:
            raise AttachmentError('Файл обрабатывается слишком долго') from error
        except (ValueError, TypeError) as error:
            if isinstance(error, AttachmentError):
                raise
            raise AttachmentError('Ридер вернул недопустимый результат') from error
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()
        if not isinstance(result, dict):
            raise AttachmentError('Ридер вернул недопустимый результат')
        if 'error' in result:
            raise AttachmentError(str(result['error'])[:200])
        if not isinstance(result.get('text'), str) or not result['text'].strip() or len(result['text']) > MAX_TEXT or type(result.get('truncated')) is not bool:
            raise AttachmentError('Ридер вернул недопустимый результат')
        return result


class AttachmentStore:
    """Временные capability-ID в однопользовательском демо; сырой файл не хранится."""

    def __init__(self, reader=None):
        self.reader = reader or AttachmentReader()
        self.items = {}
        self.inflight = 0

    def prune(self):
        now = time.monotonic()
        self.items = {key: value for key, value in self.items.items() if value[0] > now}

    async def upload(self, name, chunks):
        extension = validate_name(name)
        self.prune()
        if self.inflight >= 2 or len(self.items) + self.inflight >= MAX_STAGED:
            raise AttachmentError('Ридер занят. Повторите загрузку позже', 429)
        self.inflight += 1
        try:
            data = bytearray()
            async for chunk in chunks:
                if len(data) + len(chunk) > MAX_BYTES:
                    raise AttachmentError('Файл больше 10 МиБ', 413)
                data.extend(chunk)
            if not data:
                raise AttachmentError('Пустой файл')
            result = await self.reader.read(data, extension)
            item = {'id': uuid4().hex, 'name': name, 'size': len(data), 'extension': extension, **result}
            self.items[item['id']] = (time.monotonic() + TTL, item)
            return metadata(item)
        finally:
            self.inflight -= 1

    def resolve(self, identifiers, existing=()):
        if len(identifiers) > MAX_FILES or len(set(identifiers)) != len(identifiers):
            raise AttachmentError('Можно прикрепить не более пяти разных файлов')
        self.prune()
        attached = {item['id']: item for item in existing}
        result = []
        for identifier in identifiers:
            item = attached.get(identifier) or self.items.get(identifier, (None, None))[1]
            if not item:
                raise AttachmentError('Вложение недоступно. Загрузите файл повторно', 404)
            result.append(item)
        return result

    def remove(self, identifier):
        self.items.pop(identifier, None)
