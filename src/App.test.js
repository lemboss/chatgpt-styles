import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.vue'

const streams = []

class Stream {
  constructor(url) {
    this.url = url
    streams.push(this)
  }

  close() {}

  emit(payload) {
    this.onmessage({ data: JSON.stringify(payload) })
  }
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  streams.length = 0
  vi.stubGlobal('EventSource', Stream)
  vi.stubGlobal('fetch', vi.fn(async url => ({
    ok: true,
    json: async () => url === '/api/drafts' ? [{ id: 'draft-7', title: 'Витрина заказов', phase: 'sources', version: 2 }] : {},
  })))
})

describe('Поле длинного сообщения', () => {
  it('увеличивает высоту по содержимому', async () => {
    const view = mount(App)
    await flushPromises()
    const field = view.get('[aria-label="Сообщение"]')
    Object.defineProperty(field.element, 'scrollHeight', { configurable: true, value: 88 })
    Object.defineProperty(field.element, 'clientHeight', { configurable: true, value: 88 })
    await field.setValue('Первая строка\nВторая строка\nТретья строка')
    const height = field.element.style.height
    view.unmount()
    expect(height).toBe('88px')
  })

  it('предлагает развернуть поле при переполнении', async () => {
    const view = mount(App)
    await flushPromises()
    const field = view.get('[aria-label="Сообщение"]')
    Object.defineProperty(field.element, 'scrollHeight', { configurable: true, value: 440 })
    Object.defineProperty(field.element, 'clientHeight', { configurable: true, value: 192 })
    await field.setValue('Очень длинное сообщение')
    const visible = view.find('[aria-label="Развернуть поле ввода"]').exists()
    view.unmount()
    expect(visible).toBe(true)
  })

  it('сохраняет черновик при развороте поля', async () => {
    const view = mount(App)
    await flushPromises()
    const field = view.get('[aria-label="Сообщение"]')
    Object.defineProperty(field.element, 'scrollHeight', { configurable: true, value: 440 })
    Object.defineProperty(field.element, 'clientHeight', { configurable: true, value: 192 })
    await field.setValue('Длинный черновик')
    await view.get('[aria-label="Развернуть поле ввода"]').trigger('click')
    const text = field.element.value
    view.unmount()
    expect(text).toBe('Длинный черновик')
  })

  it('обновляет высоту после изменения ширины окна', async () => {
    const view = mount(App)
    await flushPromises()
    const field = view.get('[aria-label="Сообщение"]')
    Object.defineProperty(field.element, 'scrollHeight', { configurable: true, value: 36 })
    Object.defineProperty(field.element, 'clientHeight', { configurable: true, value: 36 })
    await field.setValue('Длинная строка после сужения окна')
    Object.defineProperty(field.element, 'scrollHeight', { configurable: true, value: 300 })
    Object.defineProperty(field.element, 'clientHeight', { configurable: true, value: 192 })
    window.dispatchEvent(new Event('resize'))
    await flushPromises()
    const visible = view.find('[aria-label="Развернуть поле ввода"]').exists()
    view.unmount()
    expect(visible).toBe(true)
  })
})

describe('Загрузка файлов', () => {
  it('открывает меню загрузки кнопкой плюс', async () => {
    const view = mount(App)
    await flushPromises()
    await view.get('[data-testid="new-chat"]').trigger('click')
    await view.get('[data-testid="attach"]').trigger('click')
    expect(view.find('[data-testid="attachment-menu"]').exists()).toBe(true)
  })

  it('сохраняет предпросмотр таблицы после серверного снимка', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 3, data: { state: { phase: 'sources', messages: [{ id: 'file-message', role: 'user', text: '', attachments: [{ id: 'file', name: 'table.csv', extension: '.csv', size: 20, preview: { title: 'Table', columns: ['field', 'value'], rows: [['alpha', '1']] } }] }], progress: [] } } })
    await flushPromises()
    expect(view.get('.attachment-card--table table').text()).toContain('alpha')
  })

  it('закрывает меню при смене диалога', async () => {
    const view = mount(App)
    await flushPromises()
    await view.get('[data-testid="new-chat"]').trigger('click')
    await view.get('[data-testid="attach"]').trigger('click')
    await view.get('[data-testid="conversation-item"]').trigger('click')
    expect(view.find('[data-testid="attachment-menu"]').exists()).toBe(false)
  })
})

describe('Продолжение ответа и сохранённая очередь', () => {
  it('показывает продолжение в переписке сразу после отправки во время ответа', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое', status: 'pending' }], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    const visible = view.findAll('[data-testid="user-message"]').map(message => message.text())
    view.unmount()
    expect(visible).toEqual(['Первое', 'Второе'])
  })

  it('передаёт активный ход при отправке продолжения', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое', status: 'pending' }], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    await flushPromises()
    const calls = fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).map(([, options]) => JSON.parse(options.body))
    view.unmount()
    expect(calls.map(body => body.steer_turn_id)).toEqual(['old'])
  })

  it('заменяет кнопку остановки кнопкой отправки при заполненном поле', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    await view.get('textarea').setValue('Продолжение')
    const visible = [view.find('[data-testid="stop"]').exists(), view.find('[data-testid="send"]').exists()]
    view.unmount()
    expect(visible).toEqual([false, true])
  })

  it('не дублирует продолжение после подтверждения сервером', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое' }], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    await flushPromises()
    const id = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/messages'))[1].body).event_id
    streams[0].emit({ type: 'state', version: 3, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое' }, { id, role: 'user', text: 'Второе' }], turns: { old: { id: 'old', status: 'steered' }, [id]: { id, status: 'active' } }, active_turn_id: id, progress: [] } } })
    await flushPromises()
    const count = view.findAll('[data-testid="user-message"]').length
    view.unmount()
    expect(count).toBe(2)
  })

  it('скрывает ход работы заменённого сообщения', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 3, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое' }, { id: 'new', role: 'user', text: 'Второе' }], turns: { old: { id: 'old', status: 'steered' }, new: { id: 'new', status: 'active' } }, active_turn_id: 'new', progress: [{ turn: 'old', text: 'Старый ход' }, { turn: 'new', text: 'Новый ход' }] } } })
    await flushPromises()
    const visible = view.findAll('[data-testid="progress-toggle"]').map(item => item.text())
    view.unmount()
    expect(visible).toEqual(['Новый ход'])
  })

  it('сразу скрывает прежний ход работы после отправки продолжения', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое' }], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [{ turn: 'old', text: 'Старый ход' }] } } })
    fetch.mockImplementationOnce(() => new Promise(() => {}))
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    const visible = view.find('[data-testid="progress-toggle"]').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('не называет заменённый ответ прерванным', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 3, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое' }, { id: 'partial', role: 'assistant', text: 'Начало ответа', turn: 'old', status: 'interrupted' }, { id: 'new', role: 'user', text: 'Второе' }], turns: { old: { id: 'old', status: 'steered' }, new: { id: 'new', status: 'active' } }, active_turn_id: 'new', progress: [] } } })
    await flushPromises()
    const visible = view.find('.cancellation-status').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('показывает два сообщения до квитанции первого запроса', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    fetch.mockImplementationOnce(() => new Promise(() => {}))
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    const visible = view.findAll('[data-testid="user-message"]').map(message => message.text())
    view.unmount()
    expect(visible).toEqual(['Первое', 'Второе'])
  })

  it('направляет быстрое продолжение в первый активный ход', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    let finish
    fetch.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    const first = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/messages'))[1].body).event_id
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    finish({ ok: true, json: async () => ({ version: 3 }) })
    await flushPromises()
    streams[0].emit({ type: 'state', version: 3, data: { state: { phase: 'sources', messages: [{ id: first, role: 'user', text: 'Первое', status: 'pending' }], turns: { [first]: { id: first, status: 'active' } }, active_turn_id: first, progress: [] } } })
    await flushPromises()
    const sent = fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).map(([, options]) => JSON.parse(options.body))
    view.unmount()
    expect(sent[1].steer_turn_id).toBe(first)
  })

  it('убирает прежний ход из транспортной очереди после продолжения', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    await flushPromises()
    const first = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/messages'))[1].body).event_id
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    streams[0].emit({ type: 'state', version: 3, data: { state: { phase: 'sources', messages: [{ id: first, role: 'user', text: 'Первое' }], turns: { [first]: { id: first, status: 'active' } }, active_turn_id: first, progress: [] } } })
    await flushPromises()
    const second = JSON.parse(fetch.mock.calls.filter(([url]) => url.endsWith('/messages'))[1][1].body).event_id
    streams[0].emit({ type: 'state', version: 4, data: { state: { phase: 'sources', messages: [{ id: first, role: 'user', text: 'Первое' }, { id: second, role: 'user', text: 'Второе' }], turns: { [first]: { id: first, status: 'steered' }, [second]: { id: second, status: 'active' } }, active_turn_id: second, progress: [] } } })
    await flushPromises()
    const saved = JSON.parse(sessionStorage.getItem('mart-message-queues'))
    view.unmount()
    expect(saved['draft-7']).toBeUndefined()
  })

  it('показывает два сообщения нового диалога до создания черновика', async () => {
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [] }))
    fetch.mockImplementationOnce(() => new Promise(() => {}))
    const view = mount(App)
    await flushPromises()
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    const visible = view.findAll('[data-testid="user-message"]').map(message => message.text())
    view.unmount()
    expect(visible).toEqual(['Первое', 'Второе'])
  })

  it('не показывает карточку очереди для нового сообщения', async () => {
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [] }))
    fetch.mockImplementationOnce(() => new Promise(() => {}))
    const view = mount(App)
    await flushPromises()
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    const visible = view.find('[data-testid="message-queue"]').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('сохраняет сообщения на экране при создании серверного черновика', async () => {
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [] }))
    let finish
    fetch.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const view = mount(App)
    await flushPromises()
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    finish({ ok: true, json: async () => ({ id: 'draft-new', version: 0 }) })
    await flushPromises()
    const visible = view.findAll('[data-testid="user-message"]').map(message => message.text())
    view.unmount()
    expect(visible).toEqual(['Первое', 'Второе'])
  })

  it('отправляет продолжение нового диалога после принятия первого сообщения', async () => {
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [] }))
    let finish
    fetch.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const view = mount(App)
    await flushPromises()
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    finish({ ok: true, json: async () => ({ id: 'draft-new', version: 0 }) })
    await flushPromises()
    const first = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/draft-new/messages'))[1].body).event_id
    streams.find(stream => stream.url === '/api/drafts/draft-new/events').emit({ type: 'snapshot', version: 1, data: { state: { phase: 'sources', messages: [{ id: first, role: 'user', text: 'Первое' }], turns: { [first]: { id: first, status: 'active' } }, active_turn_id: first, progress: [] } } })
    await flushPromises()
    const sent = fetch.mock.calls.filter(([url]) => url.endsWith('/draft-new/messages')).map(([, options]) => JSON.parse(options.body))
    view.unmount()
    expect(sent[1].steer_turn_id).toBe(first)
  })

  it('показывает восстановление после ошибки первого сообщения', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    fetch.mockRejectedValueOnce(new Error('Нет соединения'))
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    await flushPromises()
    const visible = view.find('.queue-heading button').exists()
    view.unmount()
    expect(visible).toBe(true)
  })

  it('после конфликта отправляет продолжение с новой версией', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    fetch.mockImplementationOnce(async () => ({ ok: false, status: 409, json: async () => ({}) }))
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => ({ version: 3, state: { phase: 'sources', messages: [], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } }) }))
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => ({ version: 4 }) }))
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    await flushPromises()
    const sent = fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).map(([, options]) => JSON.parse(options.body))
    view.unmount()
    expect(sent.map(body => body.expected_version)).toEqual([2, 3])
  })

  it('не повторяет продолжение после потерянной квитанции', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое' }], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    let id
    fetch.mockImplementationOnce(async (url, options) => { id = JSON.parse(options.body).event_id; throw new Error('Соединение прервано') })
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => ({ version: 3, state: { phase: 'sources', messages: [{ id: 'old', role: 'user', text: 'Первое' }, { id, role: 'user', text: 'Второе' }], turns: { old: { id: 'old', status: 'steered' }, [id]: { id, status: 'active' } }, active_turn_id: id, progress: [] } }) }))
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    await flushPromises()
    const count = [fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).length, fetch.mock.calls.some(([url]) => url === '/api/drafts/draft-7')]
    view.unmount()
    expect(count).toEqual([1, true])
  })

  it('показывает остановку без неактивной кнопки отправки при пустом поле', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    await flushPromises()
    const visible = view.find('[data-testid="send"]').exists()
    view.unmount()
    expect(visible).toBe(false)
  })
  it('показывает отправку следующего сообщения во время активного хода', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    await view.get('textarea').setValue('Следующий вопрос')
    const available = view.find('[data-testid="send"]').exists()
    view.unmount()
    expect(available).toBe(true)
  })

  it('отправляет второе сообщение до завершения первого хода', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    await view.get('textarea').setValue('Первое')
    await view.get('form').trigger('submit')
    await flushPromises()
    const first = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/messages'))[1].body).event_id
    streams[0].emit({ type: 'state', version: 3, data: { state: { phase: 'sources', messages: [{ id: first, role: 'user', text: 'Первое', status: 'pending' }], turns: { [first]: { id: first, status: 'active' } }, active_turn_id: first, progress: [] } } })
    await view.get('textarea').setValue('Второе')
    await view.get('form').trigger('submit')
    await flushPromises()
    const requests = fetch.mock.calls.filter(([url]) => url.endsWith('/messages'))
    view.unmount()
    expect(requests.map(([, options]) => JSON.parse(options.body).text)).toEqual(['Первое', 'Второе'])
  })

  it('восстанавливает ожидающее сообщение после перезагрузки', async () => {
    sessionStorage.setItem('mart-message-queues', JSON.stringify({ 'draft-7': { items: [{ id: 'saved-id', text: 'Сохранённое', attachments: [], status: 'queued' }], paused: false } }))
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 7, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    await flushPromises()
    const body = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/messages'))[1].body)
    view.unmount()
    expect([body.event_id, body.expected_version]).toEqual(['saved-id', 7])
  })

  it('повторяет создание черновика для сохранённого первого сообщения', async () => {
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [] }))
    fetch.mockRejectedValueOnce(new Error('Нет соединения'))
    const view = mount(App)
    await flushPromises()
    await view.get('textarea').setValue('Первая задача')
    await view.get('form').trigger('submit')
    await flushPromises()
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => ({ id: 'draft-new', version: 0 }) }))
    await view.get('.queue-heading button').trigger('click')
    await flushPromises()
    const sent = fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).map(([, options]) => JSON.parse(options.body).text)
    view.unmount()
    expect(sent).toEqual(['Первая задача'])
  })

  it('после конфликта повторяет тот же идентификатор с новой версией', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    fetch.mockImplementationOnce(async () => ({ ok: false, status: 409, json: async () => ({}) }))
    await view.get('textarea').setValue('Сведения')
    await view.get('form').trigger('submit')
    await flushPromises()
    streams.at(-1).emit({ type: 'snapshot', version: 3, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    await flushPromises()
    const sent = fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).map(([, options]) => { const body = JSON.parse(options.body); return [body.event_id, body.expected_version] })
    view.unmount()
    expect(sent).toEqual([[sent[0][0], 2], [sent[0][0], 3]])
  })

  it('не отправляет очередь при оборванном потоке состояния', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    streams[0].onerror()
    await view.get('textarea').setValue('После восстановления')
    await view.get('form').trigger('submit')
    await flushPromises()
    const sent = fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).length
    view.unmount()
    expect(sent).toBe(0)
  })

  it('не дублирует принятое сообщение после потери квитанции', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: {}, active_turn_id: null, progress: [] } } })
    fetch.mockRejectedValueOnce(new Error('Соединение прервано'))
    await view.get('textarea').setValue('Сведения')
    await view.get('form').trigger('submit')
    await flushPromises()
    const id = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/messages'))[1].body).event_id
    streams[0].emit({ type: 'state', version: 3, data: { state: { phase: 'sources', messages: [{ id, role: 'user', text: 'Сведения' }], turns: { [id]: { id, status: 'active' } }, active_turn_id: id, progress: [] } } })
    streams[0].emit({ type: 'state', version: 4, data: { state: { phase: 'sources', messages: [{ id, role: 'user', text: 'Сведения' }], turns: { [id]: { id, status: 'completed' } }, active_turn_id: null, progress: [] } } })
    await flushPromises()
    const count = fetch.mock.calls.filter(([url]) => url.endsWith('/messages')).length
    view.unmount()
    expect(count).toBe(1)
  })
})

describe('Серверный диалог витрины', () => {
  it('не показывает отдельную карточку уточнения из снимка SSE', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите подписку orders', messages: [{ id: 'm1', role: 'user', text: 'Витрина заказов' }], progress: [] } } })
    await flushPromises()
    const visible = view.find('[data-testid="question"]').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('держит ход работы закрытым до выбора пользователя', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: '', messages: [{ id: 'turn-8', role: 'user', text: 'Заказы', status: 'done' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Проверены источники' }] } } })
    await flushPromises()
    const hidden = view.get('[data-testid="progress-body"]').attributes('hidden') !== undefined
    view.unmount()
    expect(hidden).toBe(true)
  })

  it('показывает действия под сообщением, которое их запустило', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', activity: 'Разбираю сообщение', question: '', messages: [{ id: 'turn-8', role: 'user', text: 'Витрина заказов', status: 'pending' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Разбираю сообщение' }] } } })
    await flushPromises()
    const inside = view.get('[data-testid="user-message"]').find('[data-testid="progress-toggle"]').exists()
    view.unmount()
    expect(inside).toBe(true)
  })

  it('оставляет действия под прежним сообщением после нового хода', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', activity: 'Уточняю схему таблицы', question: '', messages: [{ id: 'turn-8', role: 'user', text: 'Заказы', status: 'done' }, { id: 'turn-9', role: 'user', text: 'Таблица orders', status: 'pending' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Проверяю источники' }, { turn: 'turn-9', stage: 'sources', text: 'Разбираю сообщение' }] } } })
    await flushPromises()
    const titles = view.findAll('[data-testid="user-message"]').map(item => item.get('[data-testid="progress-toggle"]').text())
    view.unmount()
    expect(titles).toEqual(['Проверяю источники', 'Уточняю схему таблицы'])
  })

  it('называет блок текущим действием агента, а не этапом', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', activity: 'Проверяю поля таблицы', question: '', messages: [{ id: 'turn-8', role: 'user', text: 'Заказы', status: 'pending' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Сведения получены' }] } } })
    await flushPromises()
    const title = view.get('[data-testid="progress-toggle"]').text()
    view.unmount()
    expect(title).toBe('Проверяю поля таблицы')
  })

  it('меняет название действия при обновлении того же этапа', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', activity: 'Разбираю сообщение', question: '', messages: [{ id: 'turn-8', role: 'user', text: 'Заказы', status: 'pending' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Сообщение получено' }] } } })
    streams[0].emit({ type: 'state', version: 3, data: { state: { phase: 'sources', activity: 'Проверяю источники', question: '', messages: [{ id: 'turn-8', role: 'user', text: 'Заказы', status: 'pending' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Сообщение получено' }] } } })
    await flushPromises()
    const title = view.get('[data-testid="progress-toggle"]').text()
    view.unmount()
    expect(title).toBe('Проверяю источники')
  })

  it('не закрепляет старые записи без связи с сообщением', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите схему таблицы транзакции', messages: [], progress: [{ stage: 'sources', text: 'Получены сведения' }] } } })
    await flushPromises()
    const visible = view.find('[data-testid="progress-toggle"]').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('показывает ход работы как строку без отдельной карточки', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: '', messages: [{ id: 'turn-8', role: 'user', text: 'Заказы', status: 'done' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Проверены источники' }] } } })
    await flushPromises()
    const inline = view.get('[data-testid="progress-toggle"]').element.closest('.progress-card') === null
    view.unmount()
    expect(inline).toBe(true)
  })

  it('скрывает сведения об источниках до раскрытия флажка', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Всё ли верно в собранных данных?', clarification: { turn: 'turn-8', reasons: [{ code: 'CONFIRM_SOURCES' }] }, confirmed: false, messages: [{ id: 'm1', role: 'assistant', text: 'Проверьте сведения', sources: { orders: { schema: 'sales', attributes: { id: 'integer' }, keys: ['id'], partition: '', subscription: '', relations: {} } } }], progress: [], tables: {} } } })
    await flushPromises()
    const hidden = view.get('[data-testid="sources-body"]').attributes('hidden') !== undefined
    view.unmount()
    expect(hidden).toBe(true)
  })

  it('раскрывает сведения об источниках по флажку', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: '', messages: [{ id: 'm1', role: 'assistant', text: 'Проверьте сведения', sources: { orders: { schema: 'sales', attributes: { id: 'integer' }, keys: ['id'], partition: '', subscription: '', relations: {} } } }], progress: [], tables: {} } } })
    await flushPromises()
    await view.get('[data-testid="sources-toggle"]').trigger('click')
    const details = view.get('[data-testid="sources-body"]').text()
    view.unmount()
    expect(details).toContain('sales.orders')
  })

  it('оставляет подтверждение источников доступным при закрытых сведениях', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Всё ли верно в собранных данных?', clarification: { turn: 'turn-8', reasons: [{ code: 'CONFIRM_SOURCES' }] }, confirmed: false, messages: [{ id: 'm1', role: 'assistant', text: 'Проверьте сведения', sources: { orders: { schema: 'sales', attributes: {}, keys: [], partition: '', subscription: '', relations: {} } } }], progress: [], tables: {} } } })
    await flushPromises()
    const visible = view.get('.sources-section .choice-option').isVisible()
    view.unmount()
    expect(visible).toBe(true)
  })

  it('не показывает сведения об источниках при вопросе о схеме', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите схему таблицы orders', messages: [{ id: 'm1', role: 'assistant', text: 'Укажите схему таблицы orders' }], progress: [], tables: { orders: { schema: '', attributes: {}, keys: [], partition: '', subscription: '', relations: {} } } } } })
    await flushPromises()
    const visible = view.find('.sources-section').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('держит сведения об источниках под ответом, где их предложили проверить', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Всё ли верно в собранных данных?', clarification: { turn: 'turn-8', reasons: [{ code: 'CONFIRM_SOURCES' }] }, confirmed: false, messages: [{ id: 'm1', role: 'assistant', text: 'Проверьте сведения', sources: { orders: { schema: 'sales', attributes: {}, keys: [], partition: '', subscription: '', relations: {} } } }], progress: [], tables: {} } } })
    await flushPromises()
    const inside = view.get('[data-testid="assistant-message"]').find('.sources-section').exists()
    view.unmount()
    expect(inside).toBe(true)
  })

  it('не повторяет прежний вопрос во время обработки нового сообщения', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите схему таблицы orders', messages: [{ id: 'turn-8', role: 'user', text: 'Схема sales', status: 'pending' }], progress: [{ turn: 'turn-8', stage: 'sources', text: 'Разбираю сообщение' }] } } })
    await flushPromises()
    const visible = view.find('[data-testid="question"]').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('не повторяет вопрос после ответа ассистента', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите схему', messages: [{ id: 'm1', role: 'assistant', text: 'Укажите схему' }], progress: [] } } })
    await flushPromises()
    const repeated = view.find('[data-testid="question"]').exists()
    view.unmount()
    expect(repeated).toBe(false)
  })

  it('не выдаёт повтор вопроса за ход работы', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите схему', messages: [{ id: 'm1', role: 'assistant', text: 'Укажите схему' }], progress: [{ stage: 'sources', text: 'Укажите схему' }] } } })
    await flushPromises()
    const repeated = view.find('[data-testid="progress-toggle"]').exists()
    view.unmount()
    expect(repeated).toBe(false)
  })

  it('создаёт серверный черновик перед первым сообщением', async () => {
    fetch.mockImplementation(async (url, options) => ({
      ok: true,
      json: async () => url === '/api/drafts' && !options ? [] : url === '/api/drafts' ? { id: 'draft-new', version: 0 } : { version: 1 },
    }))
    const view = mount(App)
    await flushPromises()
    await view.get('textarea').setValue('Витрина заказов')
    await view.get('form').trigger('submit')
    await flushPromises()
    const urls = fetch.mock.calls.map(call => call[0])
    view.unmount()
    expect(urls).toEqual(['/api/drafts', '/api/drafts', '/api/drafts/draft-new/messages'])
  })

  it('обновляет название нового чата в списке даже после переключения', async () => {
    fetch.mockImplementation(async (url, options) => ({
      ok: true,
      json: async () => url === '/api/drafts' && !options ? [] : url === '/api/drafts' ? { id: 'draft-new', version: 0 } : { version: 1 },
    }))
    const view = mount(App)
    await flushPromises()
    await view.get('textarea').setValue('Хочу сравнить выручку по магазинам')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(view.get('[data-testid="conversation-item"]').text()).toBe('Новая витрина')
    await view.get('[data-testid="new-chat"]').trigger('click')
    streams.find(stream => stream.url === '/api/drafts/events').emit([
      { id: 'draft-new', title: 'Выручка магазинов', phase: 'sources', version: 3 },
    ])
    await flushPromises()
    expect(view.get('[data-testid="conversation-item"]').text()).toBe('Выручка магазинов')
    await view.get('[data-testid="conversation-item"]').trigger('click')
    streams.at(-1).emit({ type: 'state', version: 2, data: { state: { title: 'Новая витрина', phase: 'sources', messages: [], progress: [] } } })
    await flushPromises()
    expect(view.get('[data-testid="conversation-item"]').text()).toBe('Выручка магазинов')
    expect(view.get('.topbar-title').text()).toBe('Выручка магазинов')
    view.unmount()
  })

  it('предлагает ключ из полей таблицы и позволяет выбрать его', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Как отличать одну транзакцию от другой?', clarification: { turn: 'turn-8', reasons: [{ code: 'MISSING_KEY', table: 'transactions' }] }, messages: [{ id: 'm1', role: 'assistant', text: 'Как отличать одну транзакцию от другой?' }], progress: [], tables: { transactions: { schema: 'default', attributes: { code: 'BIGINT', id: 'BIGINT' }, keys: [], partition: 'нет', subscription: '', relations: {} } } } } })
    await flushPromises()
    await view.get('[data-testid="key-suggestion"]').trigger('click')
    const proposal = JSON.parse(fetch.mock.calls.at(-1)[1].body).proposal
    view.unmount()
    expect(proposal.facts[0]).toEqual({ kind: 'key', table: 'transactions', name: 'id', value: 'ключ' })
  })

  it('не нумерует свободные вопросы, которые могут объединять несколько параметров', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Как отличать одну транзакцию от другой?', clarification: { turn: 'turn-8', reasons: [{ code: 'MISSING_KEY', table: 'transactions' }] }, messages: [{ id: 'm1', role: 'assistant', text: 'Как отличать одну транзакцию от другой?' }], progress: [], tables: { transactions: { schema: 'sales', attributes: { id: 'BIGINT' }, keys: [], partition: '', subscription: '', relations: {} } } } } })
    await flushPromises()
    const visible = view.find('[data-testid="question-position"]').exists()
    view.unmount()
    expect(visible).toBe(false)
  })

  it('показывает предложенные варианты внутри ответа ассистента', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Как отличать одну транзакцию от другой?', clarification: { turn: 'turn-8', reasons: [{ code: 'MISSING_KEY', table: 'transactions' }] }, messages: [{ id: 'm1', role: 'assistant', text: 'Как отличать одну транзакцию от другой?' }], progress: [], tables: { transactions: { schema: 'sales', attributes: { id: 'BIGINT' }, keys: [], partition: '', subscription: '', relations: {} } } } } })
    await flushPromises()
    const inline = view.get('[data-testid="assistant-message"]').find('[data-testid="key-suggestion"]').exists()
    view.unmount()
    expect(inline).toBe(true)
  })

  it('оформляет варианты ответа отдельными строками', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Откуда получаем обновления транзакций?', clarification: { turn: 'turn-8', reasons: [{ code: 'MISSING_SUBSCRIPTION', table: 'transactions' }] }, messages: [{ id: 'm1', role: 'assistant', text: 'Откуда получаем обновления транзакций?' }], progress: [], tables: { transactions: { schema: 'sales', attributes: { id: 'BIGINT' }, keys: ['id'], partition: 'нет', subscription: '', relations: {} } } } } })
    await flushPromises()
    const choices = view.findAll('.question-option').length
    view.unmount()
    expect(choices).toBe(2)
  })

  it('принимает название подписки, введённое пользователем', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Откуда получаем обновления транзакций?', clarification: { turn: 'turn-8', reasons: [{ code: 'MISSING_SUBSCRIPTION', table: 'transactions' }] }, messages: [{ id: 'm1', role: 'assistant', text: 'Откуда получаем обновления транзакций?' }], progress: [], tables: { transactions: { schema: 'default', attributes: { id: 'BIGINT' }, keys: ['id'], partition: 'нет', subscription: '', relations: {} } } } } })
    await flushPromises()
    await view.get('[aria-label="Название подписки"]').setValue('unusual-feed.2026')
    await view.get('[data-testid="subscription-save"]').trigger('click')
    const proposal = JSON.parse(fetch.mock.calls.at(-1)[1].body).proposal
    view.unmount()
    expect(proposal.facts[0].value).toBe('unusual-feed.2026')
  })
})

describe('Прерывание хода', () => {
  const running = {
    phase: 'profiling', question: '', activity: 'Профилирую источники',
    messages: [{ id: 'turn-8', role: 'user', text: 'Подтвердить источники', status: 'done' }],
    progress: [{ turn: 'turn-8', stage: 'profiling', text: 'Профилирую источники' }],
    pending: { id: 'action-1', turn: 'turn-8', stage: 'profiling' },
    turns: { 'turn-8': { id: 'turn-8', status: 'active' } },
    actions: { 'action-1': { id: 'action-1', turn: 'turn-8', kind: 'profiling', status: 'running' } },
  }

  function publish(state, version = 2, type = 'snapshot') {
    streams[0].emit({ type, version, data: { state } })
  }

  function interrupted(status = 'cancel_requested') {
    return {
      ...running, pending: null,
      turns: { 'turn-8': { id: 'turn-8', status: 'interrupted' } },
      messages: [{ ...running.messages[0], status: 'interrupted' }],
      actions: { 'action-1': { ...running.actions['action-1'], status } },
    }
  }

  it('останавливает активный ход, даже когда разбор сообщения завершён', async () => {
    const view = mount(App)
    await flushPromises()
    publish(running)
    await flushPromises()
    await view.get('[data-testid="stop"]').trigger('click')
    await flushPromises()
    const [url, options] = fetch.mock.calls.at(-1)
    expect(url).toBe('/api/drafts/draft-7/turns/turn-8/cancel')
    expect(JSON.parse(options.body)).toEqual({ event_id: expect.any(String) })
    expect(view.get('[data-testid="stop"]').attributes('disabled')).toBeDefined()
    await view.get('textarea').setValue('Следующий вопрос')
    // HTTP-квитанция не означает завершение отмены.
    expect(view.find('[data-testid="send"]').exists()).toBe(true)
    publish(interrupted(), 3, 'state')
    await flushPromises()
    expect(view.get('[data-testid="interrupted-turn"]').text()).toContain('Ответ прерван')
    expect(view.get('[data-testid="cancel-outcome"]').text()).toBe('Отменяем задание')
    expect(view.get('[data-testid="send"]').attributes('disabled')).toBeUndefined()
    expect(view.find('.retry-button').exists()).toBe(false)
    publish(interrupted('cancel_unconfirmed'), 4, 'state')
    await flushPromises()
    expect(view.get('[data-testid="cancel-outcome"]').text()).toContain('Не удалось подтвердить')
    view.unmount()
  })

  it('повторяет отмену после сетевой ошибки с тем же идентификатором', async () => {
    const view = mount(App)
    await flushPromises()
    publish(running)
    await flushPromises()
    fetch.mockRejectedValueOnce(new Error('Нет соединения'))
    await view.get('[data-testid="stop"]').trigger('click')
    await flushPromises()
    const first = JSON.parse(fetch.mock.calls.at(-1)[1].body)
    expect(view.get('[data-testid="stop"]').attributes('disabled')).toBeUndefined()
    await view.get('[data-testid="stop"]').trigger('click')
    await flushPromises()
    expect(JSON.parse(fetch.mock.calls.at(-1)[1].body)).toEqual(first)
    view.unmount()
  })

  it('восстанавливает прерывание из снимка и игнорирует старый снимок', async () => {
    const view = mount(App)
    await flushPromises()
    publish(interrupted('cancelled'), 5)
    publish(running, 4, 'state')
    await flushPromises()
    expect(view.find('[data-testid="stop"]').exists()).toBe(false)
    expect(view.get('[data-testid="cancel-outcome"]').text()).toBe('Задание остановлено')
    view.unmount()
  })

  it('разрыв SSE не отправляет команду отмены', async () => {
    const view = mount(App)
    await flushPromises()
    publish(running)
    await flushPromises()
    streams[0].onerror()
    await flushPromises()
    expect(view.find('[data-testid="stop"]').exists()).toBe(true)
    expect(fetch.mock.calls.some(([url]) => url.endsWith('/cancel'))).toBe(false)
    view.unmount()
  })
})

describe('Свободное уточнение', () => {
  it('не выводит варианты из одного лишь текста без структурированной причины', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: {
      phase: 'sources', question: 'Укажите ключ таблицы orders',
      messages: [{ id: 'm', role: 'assistant', text: 'Укажите ключ таблицы orders' }],
      progress: [], tables: { orders: { attributes: { id: 'BIGINT' } } },
    } } })
    await flushPromises()
    expect(view.find('[data-testid="key-suggestion"]').exists()).toBe(false)
    view.unmount()
  })

  it('показывает варианты для нескольких недостающих параметров независимо от текста', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: {
      phase: 'sources', question: 'Дополним данные?', clarification: { turn: 't', reasons: [{ code: 'MISSING_KEY', table: 'orders' }, { code: 'MISSING_SUBSCRIPTION', table: 'orders' }] },
      messages: [{ id: 'm', role: 'assistant', turn: 't', text: 'Дополним данные?' }],
      progress: [], tables: { orders: { attributes: { id: 'BIGINT' } } },
    } } })
    await flushPromises()
    expect(view.find('[data-testid="key-suggestion"]').exists()).toBe(true)
    expect(view.find('[data-testid="subscription-save"]').exists()).toBe(true)
    view.unmount()
  })

  it('повторяет только генерацию ответа после ошибки', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: {
      phase: 'sources', question: '', clarification: { turn: 't', reasons: [{ code: 'MISSING_TABLE' }] },
      messages: [{ id: 't', role: 'user', text: 'Витрина', status: 'error', retry_reply: true }],
      progress: [], turns: { t: { id: 't', status: 'failed' } }, actions: {},
    } } })
    await flushPromises()
    expect(view.get('.retry-button').text()).toBe('Повторить генерацию')
    await view.get('.retry-button').trigger('click')
    expect(fetch.mock.calls.at(-1)[0]).toBe('/api/drafts/draft-7/turns/t/retry-reply')
    view.unmount()
  })

  it('показывает номер попытки при недоступности внутреннего компонента', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 3, data: { state: {
      phase: 'sources', activity: 'Попытка 2 из 3',
      messages: [{ id: 't', role: 'user', text: 'Витрина', status: 'pending' }],
      progress: [{ turn: 't', stage: 'sources', text: 'Попытка 2 из 3' }],
      turns: { t: { id: 't', status: 'active' } }, active_turn_id: 't', actions: {},
    } } })
    await flushPromises()
    const status = view.get('.progress-toggle').text()
    view.unmount()
    expect(status).toContain('Попытка 2 из 3')
  })
})

describe('Индикаторы в списке диалогов', () => {
  const first = { id: 'draft-7', title: 'Витрина заказов', phase: 'sources', version: 2, active_turn_id: null, last_response_id: null }
  const second = { id: 'draft-8', title: 'Выручка', phase: 'sources', version: 1, active_turn_id: null, last_response_id: 'old-reply' }
  const listStream = () => streams.find(stream => stream.url === '/api/drafts/events')
  const row = (view, title) => view.findAll('[data-testid="conversation-item"]').find(item => item.text() === title)
  const status = (view, title) => row(view, title).find('[data-testid="conversation-indicator"]').attributes('data-status')
  const summary = (version, active_turn_id, last_response_id = null) => ({ ...first, version, active_turn_id, last_response_id })
  const snapshot = (version, active_turn_id, last_response_id = null) => ({ type: 'snapshot', version, data: { state: {
    title: first.title, phase: first.phase, progress: [], active_turn_id, last_response_id,
    turns: active_turn_id ? { [active_turn_id]: { id: active_turn_id, status: 'active' } } : {},
    messages: last_response_id ? [{ id: last_response_id, role: 'assistant', text: 'Укажите таблицу', status: 'completed' }] : [],
  } } })

  beforeEach(() => {
    fetch.mockImplementation(async (url, options) => ({ ok: true, json: async () => url === '/api/drafts' && !options ? [{ ...first }, { ...second }] : { version: 3 } }))
  })

  it('показывает загрузку немедленно, сохраняет её при переключении и снимает точку только после снимка с ответом', async () => {
    let accept
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [{ ...first }, { ...second }] }))
    fetch.mockImplementationOnce(() => new Promise(resolve => { accept = resolve }))
    const view = mount(App)
    await flushPromises()
    streams[0].emit(snapshot(2, null))
    await view.get('textarea').setValue('Витрина по заказам')
    await view.get('form').trigger('submit')
    expect(status(view, first.title)).toBe('loading')
    await row(view, second.title).trigger('click')
    expect(status(view, first.title)).toBe('loading')
    listStream().emit([summary(2, null), { ...second }])
    await flushPromises()
    expect(status(view, first.title)).toBe('loading')
    accept({ ok: true, json: async () => ({ version: 3 }) })
    await flushPromises()
    listStream().emit([summary(3, 'turn-1'), { ...second }])
    await flushPromises()
    expect(status(view, first.title)).toBe('loading')
    listStream().emit([summary(4, null, 'reply-1'), { ...second }])
    await flushPromises()
    expect(status(view, first.title)).toBe('unread')
    expect(row(view, first.title).get('[data-testid="conversation-indicator"]').attributes('aria-label')).toBe('Новый ответ')
    listStream().emit([summary(3, 'turn-1'), { ...second }])
    await flushPromises()
    expect(status(view, first.title)).toBe('unread')
    await row(view, first.title).trigger('click')
    streams.at(-1).emit(snapshot(3, 'turn-1'))
    await flushPromises()
    expect(status(view, first.title)).toBe('unread')
    streams.at(-1).emit(snapshot(4, null, 'reply-1'))
    await flushPromises()
    expect(row(view, first.title).find('[data-testid="conversation-indicator"]').exists()).toBe(false)
    expect(localStorage.getItem('mart-seen-response:draft-7')).toBe('reply-1')
    view.unmount()
  })

  it('не переключает обратно в новый чат, если пользователь ушёл до создания черновика', async () => {
    const view = mount(App)
    await flushPromises()
    await view.get('[data-testid="new-chat"]').trigger('click')
    let create
    fetch.mockImplementationOnce(() => new Promise(resolve => { create = resolve }))
    await view.get('textarea').setValue('Новая задача')
    await view.get('form').trigger('submit')
    await row(view, second.title).trigger('click')
    create({ ok: true, json: async () => ({ id: 'draft-new', version: 0 }) })
    await flushPromises()
    expect(view.get('.topbar-title').text()).toBe(second.title)
    expect(status(view, 'Новая витрина')).toBe('loading')
    const [url, options] = fetch.mock.calls.at(-1)
    expect(url).toBe('/api/drafts/draft-new/messages')
    expect(JSON.parse(options.body).expected_version).toBe(0)
    view.unmount()
  })

  it('не оставляет точку после завершения в видимом открытом диалоге', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit(snapshot(3, 'turn-1'))
    await flushPromises()
    expect(status(view, first.title)).toBe('loading')
    streams[0].emit(snapshot(4, null, 'reply-1'))
    await flushPromises()
    expect(row(view, first.title).find('[data-testid="conversation-indicator"]').exists()).toBe(false)
    view.unmount()
  })

  it('показывает непросмотренный ответ после перезагрузки и не помечает старую историю новой', async () => {
    localStorage.setItem('mart-seen-response:draft-7', '')
    localStorage.setItem('mart-active', second.id)
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [summary(4, null, 'reply-1'), { ...second }] }))
    const view = mount(App)
    await flushPromises()
    expect(status(view, first.title)).toBe('unread')
    expect(row(view, second.title).find('[data-testid="conversation-indicator"]').exists()).toBe(false)
    view.unmount()
  })

  it('восстанавливает независимую загрузку из списка и снимает её без точки при отмене или ошибке', async () => {
    const runningFirst = summary(3, 'turn-1')
    const runningSecond = { ...second, version: 2, active_turn_id: 'turn-2' }
    fetch.mockImplementationOnce(async () => ({ ok: true, json: async () => [runningFirst, runningSecond] }))
    const view = mount(App)
    await flushPromises()
    expect(status(view, first.title)).toBe('loading')
    expect(status(view, second.title)).toBe('loading')
    listStream().emit([summary(4, null), { ...runningSecond, version: 3, active_turn_id: null }])
    await flushPromises()
    expect(view.findAll('[data-testid="conversation-indicator"]')).toHaveLength(0)
    view.unmount()
  })

  it('снимает оптимистическую загрузку, если сервер не принял сообщение', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit(snapshot(2, null))
    await view.get('textarea').setValue('Витрина по заказам')
    fetch.mockRejectedValueOnce(new Error('Нет соединения'))
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(row(view, first.title).find('[data-testid="conversation-indicator"]').exists()).toBe(false)
    view.unmount()
  })

  it('отмечает завершение в скрытой вкладке, пока пользователь не вернётся', async () => {
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    const view = mount(App)
    try {
      await flushPromises()
      streams[0].emit(snapshot(3, 'turn-1'))
      streams[0].emit(snapshot(4, null, 'reply-1'))
      await flushPromises()
      expect(status(view, first.title)).toBe('unread')
      visibility.mockReturnValue('visible')
      document.dispatchEvent(new Event('visibilitychange'))
      await flushPromises()
      expect(row(view, first.title).find('[data-testid="conversation-indicator"]').exists()).toBe(false)
    } finally {
      visibility.mockRestore()
      view.unmount()
    }
  })
})

describe('Плавное переключение диалогов', () => {
  const snapshot = (version, text) => ({ type: 'snapshot', version, data: { state: {
    phase: 'sources', messages: [{ id: 'm1', role: 'assistant', text }], progress: [],
  } } })

  beforeEach(() => {
    fetch.mockImplementation(async () => ({ ok: true, json: async () => [
      { id: 'draft-7', title: 'Витрина заказов', phase: 'sources', version: 2 },
      { id: 'draft-8', title: 'Выручка', phase: 'sources', version: 1 },
    ] }))
  })

  it('при выборе новой витрины открывает отдельную сцену с приветствием', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit(snapshot(2, 'Первый диалог'))
    await flushPromises()
    const previous = view.get('.chat-stage').element
    await view.get('[data-testid="new-chat"]').trigger('click')
    expect(view.get('.chat-stage').element).not.toBe(previous)
    expect(view.get('.welcome').text()).toBe('Опишите задачу и источники витрины')
    expect(view.find('.message-list').exists()).toBe(false)
    expect(view.find('.chat-opening').exists()).toBe(false)
    expect(view.get('.chat-stage').attributes('aria-busy')).toBe('false')
    view.unmount()
  })

  it('показывает загрузку вместо приветствия и не перезапускает переход при SSE-обновлениях', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit(snapshot(2, 'Первый диалог'))
    await flushPromises()
    const previous = view.get('.chat-stage').element
    await view.findAll('[data-testid="conversation-item"]')[1].trigger('click')
    const current = view.get('.chat-stage').element
    expect(current).not.toBe(previous)
    expect(view.get('.chat-stage').attributes('aria-busy')).toBe('true')
    expect(view.find('.welcome').exists()).toBe(false)
    expect(view.find('.chat-opening').exists()).toBe(true)
    await view.get('textarea').setValue('Вопрос')
    expect(view.get('[data-testid="send"]').attributes('disabled')).toBeDefined()
    streams.at(-1).emit(snapshot(1, 'Второй диалог'))
    await flushPromises()
    expect(view.get('.chat-stage').element).toBe(current)
    expect(view.get('.assistant-message').text()).toBe('Второй диалог')
    expect(view.find('.chat-opening').exists()).toBe(false)
    expect(view.get('[data-testid="send"]').attributes('disabled')).toBeUndefined()
    streams.at(-1).emit(snapshot(2, 'Обновлённый ответ'))
    await flushPromises()
    expect(view.get('.chat-stage').element).toBe(current)
    expect(view.get('.assistant-message').text()).toBe('Обновлённый ответ')
    view.unmount()
  })

  it('при быстром переключении не показывает поздний снимок предыдущего диалога', async () => {
    const view = mount(App)
    await flushPromises()
    const first = streams[0]
    await view.findAll('[data-testid="conversation-item"]')[1].trigger('click')
    const second = streams.at(-1)
    await view.get('[data-testid="new-chat"]').trigger('click')
    first.emit(snapshot(2, 'Старый ответ'))
    second.emit(snapshot(1, 'Запоздалый ответ'))
    await flushPromises()
    expect(view.find('.welcome').exists()).toBe(true)
    expect(view.find('.message-list').exists()).toBe(false)
    expect(view.find('.chat-opening').exists()).toBe(false)
    view.unmount()
  })
})

describe('Файлы в сообщении', () => {
  const uploads = []
  class Upload {
    constructor() { this.upload = {}; uploads.push(this) }
    open(method, url) { this.method = method; this.url = url }
    setRequestHeader() {}
    send(file) { this.file = file }
    abort() { this.onabort?.() }
    progress(loaded, total) { this.upload.onprogress({ lengthComputable: true, loaded, total }) }
    complete(id = 'file-id') {
      this.status = 200
      this.response = { id, name: this.file.name, size: this.file.size, extension: '.txt', truncated: false }
      this.onload()
    }
  }
  async function attach(view, ...files) {
    const input = view.get('[data-testid="attachment-input"]')
    Object.defineProperty(input.element, 'files', { configurable: true, value: files })
    await input.trigger('change')
    await flushPromises()
  }
  beforeEach(() => {
    uploads.length = 0
    vi.stubGlobal('XMLHttpRequest', Upload)
  })

  it('добавляет файл при перетаскивании в поле', async () => {
    const view = mount(App)
    await flushPromises()
    await view.get('form').trigger('drop', { dataTransfer: { files: [new File(['alpha'], 'table.csv')] } })
    expect(uploads).toHaveLength(1)
  })

  it('показывает прогресс и извлечение текста, отправляет файл без сообщения', async () => {
    fetch.mockImplementation(async (url, options) => ({ ok: true, json: async () => url === '/api/drafts' && !options ? [] : url === '/api/drafts' ? { id: 'draft-new', version: 0 } : { version: 1 } }))
    const view = mount(App)
    await flushPromises()
    await attach(view, new File(['orders'], 'schema.txt', { type: 'text/plain' }))
    expect(view.get('[data-testid="attachment-card"]').text()).toContain('Загрузка 0%')
    expect(view.get('[data-testid="send"]').attributes('disabled')).toBeDefined()
    uploads[0].progress(3, 6)
    await flushPromises()
    expect(view.get('[data-testid="attachment-card"]').text()).toContain('50%')
    uploads[0].progress(6, 6)
    await flushPromises()
    expect(view.get('[data-testid="attachment-card"]').text()).toContain('Читаем файл')
    uploads[0].complete()
    await flushPromises()
    expect(view.get('[data-testid="send"]').attributes('disabled')).toBeUndefined()
    await view.get('form').trigger('submit')
    await flushPromises()
    const [url, options] = fetch.mock.calls.at(-1)
    expect(url).toBe('/api/drafts/draft-new/messages')
    expect(JSON.parse(options.body)).toMatchObject({ text: '', attachment_ids: ['file-id'] })
    expect(view.find('.attachment-list--composer [data-testid="attachment-card"]').exists()).toBe(false)
    const connection = streams.find(stream => stream.url === '/api/drafts/draft-new/events')
    connection.emit({ type: 'snapshot', version: 1, data: { state: { phase: 'sources', messages: [{ id: JSON.parse(options.body).event_id, role: 'user', text: '', status: 'pending', attachments: [{ id: 'file-id', name: 'schema.txt', size: 6, extension: '.txt', truncated: false }] }], progress: [] } } })
    await flushPromises()
    expect(view.get('[data-testid="user-message"]').get('[data-testid="attachment-card"]').text()).toContain('schema.txt')
    view.unmount()
  })

  it('не прикрепляет неподдерживаемые файлы и отменяет удалённую загрузку', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], progress: [] } } })
    await flushPromises()
    await attach(view, new File(['x'], 'script.exe'), new File(['orders'], 'schema.txt'))
    expect(uploads).toHaveLength(1)
    expect(view.get('.error-message').text()).toContain('формат не поддерживается')
    const abort = vi.spyOn(uploads[0], 'abort')
    await view.get('[aria-label="Удалить schema.txt"]').trigger('click')
    expect(abort).toHaveBeenCalledOnce()
    expect(view.find('[data-testid="attachment-card"]').exists()).toBe(false)
    view.unmount()
  })

  it('сохраняет файл за ожидающим сообщением до его отправки', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], turns: { old: { id: 'old', status: 'active' } }, active_turn_id: 'old', progress: [] } } })
    await attach(view, new File(['orders'], 'schema.txt'))
    uploads[0].complete()
    await flushPromises()
    await view.get('form').trigger('submit')
    streams[0].emit({ type: 'state', version: 3, data: { state: { phase: 'sources', messages: [], turns: { old: { id: 'old', status: 'completed' } }, active_turn_id: null, progress: [] } } })
    await flushPromises()
    const body = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/messages'))[1].body)
    view.unmount()
    expect(body.attachment_ids).toEqual(['file-id'])
  })

  it('не переносит вложение в другой открытый диалог при завершении загрузки', async () => {
    fetch.mockImplementation(async url => ({ ok: true, json: async () => url === '/api/drafts' ? [
      { id: 'draft-7', title: 'Витрина заказов', phase: 'sources', version: 2 },
      { id: 'draft-8', title: 'Выручка', phase: 'sources', version: 1 },
    ] : {} }))
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', messages: [], progress: [] } } })
    await flushPromises()
    await attach(view, new File(['orders'], 'schema.txt'))
    await view.findAll('[data-testid="conversation-item"]')[1].trigger('click')
    uploads[0].complete()
    await flushPromises()
    expect(view.find('[data-testid="attachment-card"]').exists()).toBe(false)
    await view.findAll('[data-testid="conversation-item"]')[0].trigger('click')
    expect(view.get('[data-testid="attachment-card"]').text()).toContain('schema.txt')
    view.unmount()
  })
})
