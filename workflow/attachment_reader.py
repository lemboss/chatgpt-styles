"""Ограниченный ридер: только извлечение текста, вход через stdin, результат через stdout."""

import io
import json
import os
import resource
import sys
import zipfile
from pathlib import PurePosixPath

MAX_BYTES = 10 * 1024 * 1024
MAX_TEXT = 12_000
TEXT_EXTENSIONS = {'.txt', '.csv', '.tsv', '.md', '.json', '.log', '.sql'}
EXTENSIONS = TEXT_EXTENSIONS | {'.xlsx', '.pdf'}


class ReadError(ValueError):
    pass


class ExtractedText:
    def __init__(self):
        self.parts = []
        self.length = 0
        self.truncated = False

    def append(self, text):
        remaining = MAX_TEXT - self.length
        if len(text) > remaining:
            self.truncated = True
        self.parts.append(text[:remaining])
        self.length += min(len(text), remaining)
        return self.length < MAX_TEXT

    def result(self):
        text = ''.join(self.parts).strip()
        if not text:
            raise ReadError('Файл не содержит извлекаемого текста')
        return {'text': text, 'truncated': self.truncated}


def text_file(data, output):
    try:
        text = data.decode('utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
    except UnicodeError as error:
        raise ReadError('Текстовый файл должен иметь кодировку UTF-8 или UTF-16 с BOM') from error
    if any(ord(char) < 32 and char not in '\n\r\t' for char in text):
        raise ReadError('Файл содержит двоичные данные')
    output.append(text)


def check_workbook(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        items = archive.infolist()
        names = {item.filename for item in items}
        if len(items) > 1000 or len(names) != len(items) or sum(item.file_size for item in items) > 50 * 1024 * 1024:
            raise ReadError('Слишком большой или сложный архив XLSX')
        if not {'[Content_Types].xml', 'xl/workbook.xml'} <= names:
            raise ReadError('Файл не является книгой XLSX')
        for item in items:
            name = item.filename.lower()
            path = PurePosixPath(name)
            if (path.is_absolute() or '..' in path.parts or '\\' in name or item.flag_bits & 1
                    or item.file_size > 16 * 1024 * 1024
                    or item.file_size > max(1, item.compress_size) * 200):
                raise ReadError('Недопустимая структура архива XLSX')
            if 'vbaproject' in name or name.startswith(('xl/embeddings/', 'xl/externallinks/', 'xl/activex/')):
                raise ReadError('Книги с макросами, вложенными объектами или внешними связями не поддерживаются')
        types = archive.read('[Content_Types].xml').lower()
        if b'macroenabled' in types or b'vbaproject' in types:
            raise ReadError('Книги с макросами не поддерживаются')


def workbook(data, output):
    check_workbook(data)
    os.environ['OPENPYXL_LXML'] = 'False'
    os.environ['OPENPYXL_DEFUSEDXML'] = 'True'
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        if len(book.worksheets) > 20:
            output.truncated = True
        for sheet in book.worksheets[:20]:
            if not output.append(f'\nЛист: {sheet.title}\n'):
                output.truncated = True
                break
            if (sheet.max_row or 501) > 500 or (sheet.max_column or 101) > 100:
                output.truncated = True
            for row in sheet.iter_rows(max_row=min(sheet.max_row or 500, 500), max_col=min(sheet.max_column or 100, 100), values_only=True):
                if not any(value is not None for value in row):
                    continue
                values = ['' if value is None else str(value) for value in row]
                if not output.append('\t'.join(values).rstrip('\t') + '\n'):
                    output.truncated = True
                    return
    finally:
        book.close()


def pdf(data, output):
    if not data.startswith(b'%PDF-'):
        raise ReadError('Файл не является PDF')
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        raise ReadError('PDF с паролем не поддерживается')
    pages = len(reader.pages)
    if pages > 30:
        output.truncated = True
    for index in range(min(pages, 30)):
        text = reader.pages[index].extract_text() or ''
        if text.strip() and not output.append(f'\nСтраница {index + 1}\n{text}\n'):
            output.truncated = True
            break


def extract(data, extension):
    if not data or len(data) > MAX_BYTES or extension not in EXTENSIONS:
        raise ReadError('Недопустимый формат или размер файла')
    output = ExtractedText()
    if extension in TEXT_EXTENSIONS:
        text_file(data, output)
    elif extension == '.xlsx':
        workbook(data, output)
    else:
        pdf(data, output)
    return output.result()


def limits():
    resource.setrlimit(resource.RLIMIT_CPU, (8, 9))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    if sys.platform.startswith('linux'):
        resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024, 384 * 1024 * 1024))


def guard(event, args):
    # Дополнительная защита для Python-ридера; audit hook не является OS sandbox.
    if event.startswith(('socket.', 'subprocess.')) or event in ('os.system', 'os.exec', 'os.spawn', 'os.posix_spawn', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir', 'os.link', 'os.symlink', 'os.truncate'):
        raise PermissionError('Reader operation denied')
    if event == 'open' and len(args) == 3 and isinstance(args[2], int):
        if args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise PermissionError('Reader file writes denied')


def main():
    try:
        limits()
        sys.addaudithook(guard)
        result = extract(sys.stdin.buffer.read(MAX_BYTES + 1), sys.argv[1])
    except ReadError as error:
        result = {'error': str(error)}
    except ImportError:
        result = {'error': 'Ридер формата не установлен на сервере'}
    except Exception:
        result = {'error': 'Не удалось прочитать файл: повреждённый или неподдерживаемый формат'}
    sys.stdout.write(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
