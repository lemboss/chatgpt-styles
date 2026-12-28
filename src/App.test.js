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
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Проверьте и подтвердите сведения об источниках', confirmed: false, messages: [{ id: 'm1', role: 'assistant', text: 'Проверьте сведения', sources: { orders: { schema: 'sales', attributes: { id: 'integer' }, keys: ['id'], partition: '', subscription: '', relations: {} } } }], progress: [], tables: {} } } })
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
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Проверьте и подтвердите сведения об источниках', confirmed: false, messages: [{ id: 'm1', role: 'assistant', text: 'Проверьте сведения', sources: { orders: { schema: 'sales', attributes: {}, keys: [], partition: '', subscription: '', relations: {} } } }], progress: [], tables: {} } } })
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
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Проверьте и подтвердите сведения об источниках', confirmed: false, messages: [{ id: 'm1', role: 'assistant', text: 'Проверьте сведения', sources: { orders: { schema: 'sales', attributes: {}, keys: [], partition: '', subscription: '', relations: {} } } }], progress: [], tables: {} } } })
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

  it('предлагает ключ из полей таблицы и позволяет выбрать его', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите ключ таблицы transactions', messages: [{ id: 'm1', role: 'assistant', text: 'Укажите ключ таблицы transactions' }], progress: [], tables: { transactions: { schema: 'default', attributes: { code: 'BIGINT', id: 'BIGINT' }, keys: [], partition: 'нет', subscription: '', relations: {} } } } } })
    await flushPromises()
    await view.get('[data-testid="key-suggestion"]').trigger('click')
    const proposal = JSON.parse(fetch.mock.calls.at(-1)[1].body).proposal
    view.unmount()
    expect(proposal.facts[0]).toEqual({ kind: 'key', table: 'transactions', name: 'id', value: 'ключ' })
  })

  it('показывает номер текущего вопроса рядом с предложенными вариантами', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите ключ таблицы transactions', question_position: { current: 5, total: 7 }, messages: [{ id: 'm1', role: 'assistant', text: 'Укажите ключ таблицы transactions' }], progress: [], tables: { transactions: { schema: 'sales', attributes: { id: 'BIGINT' }, keys: [], partition: '', subscription: '', relations: {} } } } } })
    await flushPromises()
    const label = view.get('[data-testid="question-position"]').text()
    view.unmount()
    expect(label).toBe('Вопрос 5 из 7')
  })

  it('показывает предложенные варианты внутри ответа ассистента', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите ключ таблицы transactions', question_position: { current: 5, total: 7 }, messages: [{ id: 'm1', role: 'assistant', text: 'Укажите ключ таблицы transactions' }], progress: [], tables: { transactions: { schema: 'sales', attributes: { id: 'BIGINT' }, keys: [], partition: '', subscription: '', relations: {} } } } } })
    await flushPromises()
    const inline = view.get('[data-testid="assistant-message"]').find('[data-testid="key-suggestion"]').exists()
    view.unmount()
    expect(inline).toBe(true)
  })

  it('оформляет варианты ответа отдельными строками', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите название подписки таблицы transactions', question_position: { current: 7, total: 7 }, messages: [{ id: 'm1', role: 'assistant', text: 'Укажите название подписки таблицы transactions' }], progress: [], tables: { transactions: { schema: 'sales', attributes: { id: 'BIGINT' }, keys: ['id'], partition: 'нет', subscription: '', relations: {} } } } } })
    await flushPromises()
    const choices = view.findAll('.question-option').length
    view.unmount()
    expect(choices).toBe(2)
  })

  it('принимает название подписки, введённое пользователем', async () => {
    const view = mount(App)
    await flushPromises()
    streams[0].emit({ type: 'snapshot', version: 2, data: { state: { phase: 'sources', question: 'Укажите название подписки таблицы transactions', messages: [{ id: 'm1', role: 'assistant', text: 'Укажите название подписки таблицы transactions' }], progress: [], tables: { transactions: { schema: 'default', attributes: { id: 'BIGINT' }, keys: ['id'], partition: 'нет', subscription: '', relations: {} } } } } })
    await flushPromises()
    await view.get('[aria-label="Название подписки"]').setValue('unusual-feed.2026')
    await view.get('[data-testid="subscription-save"]').trigger('click')
    const proposal = JSON.parse(fetch.mock.calls.at(-1)[1].body).proposal
    view.unmount()
    expect(proposal.facts[0].value).toBe('unusual-feed.2026')
  })
})
