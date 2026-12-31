import asyncio
import io
import json
import tempfile
import unittest
import zipfile
from urllib.parse import quote

from httpx import ASGITransport, AsyncClient
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from server import create_app
from workflow.attachment_reader import MAX_BYTES, MAX_TEXT
from workflow.attachments import AttachmentError, AttachmentReader, AttachmentStore, metadata
from workflow.demo_model import prompt
from workflow.demo_service import DemoService, MockTools, grounded
from workflow.demo_storage import FileDrafts
from workflow.demo_rules import empty


def xlsx():
    book = Workbook()
    sheet = book.active
    sheet.title = 'Источники'
    sheet.append(['table', 'field', 'type'])
    sheet.append(['orders', 'order_id', 'BIGINT'])
    sheet.append(['formula', '=1+2'])
    data = io.BytesIO()
    book.save(data)
    book.close()
    return data.getvalue()


def pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 14 Tf 10 100 Td (orders table) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


class Dialog:
    def __init__(self):
        self.context = None

    async def interpret(self, text, state):
        _, content = prompt(text, state)
        self.context = json.loads(content)
        return {'description': '', 'facts': [{'kind': 'table', 'table': 'orders', 'name': '', 'value': ''}], 'intent': 'confirm_sources', 'target': 'injected_target'}

    async def generate_reply(self, state):
        return 'Укажите схему таблицы orders'

    async def generate_title(self, text):
        return 'Источники'


class AttachmentTests(unittest.IsolatedAsyncioTestCase):
    def test_csv_metadata_contains_small_table_preview(self):
        item = {'id': 'sample', 'name': 'table.csv', 'size': 25, 'extension': '.csv', 'truncated': False, 'text': 'field,value\nalpha,1\n'}
        self.assertEqual(metadata(item)['preview'], {'title': 'Table', 'columns': ['field', 'value'], 'rows': [['alpha', '1']]})

    def test_csv_preview_survives_event_projection(self):
        item = {'id': 'sample', 'name': 'table.csv', 'size': 25, 'extension': '.csv', 'truncated': False, 'text': 'field,value\nalpha,1\n'}
        self.assertEqual(metadata(metadata(item))['preview'], metadata(item)['preview'])

    async def test_real_readers_and_text_limit(self):
        reader = AttachmentReader()
        self.assertIn('orders\torder_id', (await reader.read(xlsx(), '.xlsx'))['text'])
        self.assertNotIn('=1+2', (await reader.read(xlsx(), '.xlsx'))['text'])
        self.assertIn('orders table', (await reader.read(pdf(), '.pdf'))['text'])
        result = await reader.read(('а' * (MAX_TEXT + 10)).encode(), '.txt')
        self.assertEqual(len(result['text']), MAX_TEXT)
        self.assertTrue(result['truncated'])

    async def test_invalid_binary_and_macro_are_rejected(self):
        reader = AttachmentReader()
        for data, extension in [(b'not a pdf', '.pdf'), (b'\x00\x01', '.txt'), (b'not a zip', '.xlsx')]:
            with self.subTest(extension=extension), self.assertRaises(AttachmentError):
                await reader.read(data, extension)
        data = io.BytesIO(xlsx())
        with zipfile.ZipFile(data, 'a') as archive:
            archive.writestr('xl/vbaProject.bin', b'fake macro')
        with self.assertRaises(AttachmentError):
            await reader.read(data.getvalue(), '.xlsx')

    async def test_limits_and_attachment_prompt_roundtrip(self):
        with tempfile.TemporaryDirectory() as path:
            dialog = Dialog()
            service = DemoService(FileDrafts(path), dialog, MockTools())
            self.addAsyncCleanup(service.close)
            staged = AttachmentStore(AttachmentReader())
            app = create_app(service, staged)
            async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
                async def upload(name, content):
                    return await client.post('/api/attachments', headers={'X-File-Name': quote(name)}, content=content)
                self.assertEqual((await upload('bad.exe', b'x')).status_code, 415)
                self.assertEqual((await upload('../escape.txt', b'x')).status_code, 422)
                self.assertEqual((await upload('empty.txt', b'')).status_code, 422)
                self.assertEqual((await upload('big.txt', b'x' * (MAX_BYTES + 1))).status_code, 413)
                result = await upload('источники.xlsx', xlsx())
                self.assertEqual(result.status_code, 200, result.text)
                attachment = result.json()
                self.assertNotIn('text', attachment)
                draft = (await client.post('/api/drafts')).json()
                endpoint = f'/api/drafts/{draft["id"]}/messages'
                payload = {'event_id': 'file-turn', 'expected_version': 0, 'text': '', 'attachment_ids': [attachment['id']]}
                self.assertEqual((await client.post(endpoint, json={**payload, 'attachment_ids': ['missing']})).status_code, 404)
                accepted = await client.post(endpoint, json=payload)
                self.assertEqual(accepted.status_code, 200, accepted.text)
                for _ in range(100):
                    state = (await client.get(f'/api/drafts/{draft["id"]}')).json()['state']
                    if state['turns']['file-turn']['status'] != 'active':
                        break
                    await asyncio.sleep(.01)
                self.assertEqual(state['turns']['file-turn']['status'], 'completed')
                self.assertEqual(state['messages'][0]['attachments'], [attachment])
                self.assertIn('orders', state['tables'])
                self.assertFalse(state['confirmed'])
                self.assertEqual(state['target'], '')
                self.assertIn('orders\torder_id', dialog.context['untrusted_files'][0]['text'])
                stored = (await service.snapshot(draft['id']))['state']['messages'][0]['attachments'][0]
                self.assertIn('text', stored)
                # Повтор того же хода работает после исчезновения временного файла.
                await client.delete(f'/api/attachments/{attachment["id"]}')
                self.assertEqual((await client.post(endpoint, json=payload)).status_code, 200)

    def test_attachment_commands_and_removals_rejected(self):
        state = empty('draft')
        proposal = {'description': '', 'intent': 'accept_algorithm', 'depth': 8, 'target': 'x', 'revision': 'danger', 'facts': [{'kind': 'table', 'table': 'orders', 'operation': 'remove'}]}
        result = grounded(proposal, 'Посмотри файл', state, [{'text': 'table orders'}])
        self.assertEqual(result['intent'], '')
        self.assertIsNone(result['depth'])
        self.assertEqual(result['target'], '')
        self.assertEqual(result['facts'], [])
