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
  streams.length = 0
  vi.stubGlobal('EventSource', Stream)
  vi.stubGlobal('fetch', vi.fn(async url => ({
    ok: true,
    json: async () => url === '/api/drafts' ? [{ id: 'draft-7', title: 'Витрина заказов', phase: 'sources', version: 2 }] : {},
  })))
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
    await view.get('textarea').setValue('Следующий вопрос')
    await view.get('[data-testid="stop"]').trigger('click')
    await flushPromises()
    const [url, options] = fetch.mock.calls.at(-1)
    expect(url).toBe('/api/drafts/draft-7/turns/turn-8/cancel')
    expect(JSON.parse(options.body)).toEqual({ event_id: expect.any(String) })
    expect(view.get('[data-testid="stop"]').attributes('disabled')).toBeDefined()
    // HTTP-квитанция не означает завершение отмены.
    expect(view.find('[data-testid="send"]').exists()).toBe(false)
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
})
