<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

const theme = ref(localStorage.getItem('chat-theme') || 'light')
const conversations = ref([])
const current = ref('')
const state = ref(null)
const version = ref(0)
const draft = ref('')
const revision = ref('')
const target = ref('')
const key = ref('')
const subscription = ref('')
const error = ref('')
const sending = ref(false)
const waiting = ref('')
const waitingVersion = ref(0)
const acceptedTurn = ref('')
const stopping = ref('')
const cancellationIds = new Map()
const progressOpen = ref({})
const sourcesOpen = ref({})
const sidebarOpen = ref(false)
const expanded = ref(true)
const transcript = ref(null)
const messages = computed(() => state.value?.messages ?? [])
const progress = computed(() => (state.value?.progress ?? []).filter(item => item.turn))
const activity = computed(() => {
  if (state.value?.activity) return state.value.activity
  return ({ sources: 'Проверяю сведения об источниках', profiling: 'Профилирую источники', prototype: 'Создаю алгоритм витрины', physical: 'Формирую физическую модель', assembly: 'Собираю витрину', complete: 'Показываю готовую витрину' })[state.value?.phase] || 'Работаю над витриной'
})
const hasContent = computed(() => messages.value.length > 0 || progress.value.length > 0 || Boolean(Object.keys(state.value?.tables ?? {}).length))
const selected = computed(() => conversations.value.find(chat => chat.id === current.value))
const activeTurn = computed(() => {
  const turns = state.value?.turns
  if (turns) {
    const active = Object.values(turns).find(turn => turn.status === 'active')
    if (active) return active.id
    if (acceptedTurn.value && !turns[acceptedTurn.value]) return acceptedTurn.value
    return ''
  }
  return state.value?.pending?.turn || messages.value.find(message => message.role === 'user' && message.status === 'pending')?.id || acceptedTurn.value
})
const stoppingCurrent = computed(() => Boolean(activeTurn.value) && stopping.value === `${current.value}/${activeTurn.value}`)
const locked = computed(() => sending.value || Boolean(waiting.value) || Boolean(waitingVersion.value) || Boolean(activeTurn.value))
const clarification = computed(() => state.value?.clarification)
const reasons = computed(() => clarification.value?.reasons ?? [])
const lastUser = computed(() => messages.value.findLast(message => message.role === 'user'))
const requires = code => reasons.value.some(reason => reason.code === code)
const keyTable = computed(() => reasons.value.find(reason => reason.code === 'MISSING_KEY')?.table || '')
const subscriptionTable = computed(() => reasons.value.find(reason => reason.code === 'MISSING_SUBSCRIPTION')?.table || '')
const currentQuestion = message => message.id === messages.value.at(-1)?.id && Boolean(state.value?.question)
  && !message.technical && (message.turn === clarification.value?.turn || !message.turn)

const keyOptions = computed(() => Object.keys(state.value?.tables?.[keyTable.value]?.attributes ?? {}).sort((left, right) => {
  const rank = name => /^id$/i.test(name) ? 0 : /(?:^|_)id$|Id$|Key$|^key$/i.test(name) ? 1 : 2
  return rank(left) - rank(right)
}).slice(0, 4))
const subscriptionOptions = computed(() => subscriptionTable.value ? [subscriptionTable.value, `${subscriptionTable.value}_feed`] : [])
let stream
let titlesStream

function actions(message) {
  return progress.value.filter(item => item.turn === message.id)
}

function cancellationActions(message) {
  return Object.values(state.value?.actions ?? {}).filter(item => item.turn === message.id && ['cancel_requested', 'cancelled', 'cancel_unconfirmed', 'finished_after_interrupt'].includes(item.status))
}

function cancellationLabel(item) {
  if (item.kind === 'title') {
    return ({ cancel_requested: 'Прерываем генерацию названия', cancelled: 'Генерация названия остановлена', cancel_unconfirmed: 'Остановка генерации названия не подтверждена', finished_after_interrupt: 'Запоздалое название отклонено' })[item.status]
  }
  if (['model', 'reply'].includes(item.kind)) {
    return ({ cancel_requested: 'Прерываем генерацию', cancelled: 'Генерация остановлена', cancel_unconfirmed: 'Остановка генерации у провайдера не подтверждена', finished_after_interrupt: 'Запоздалый ответ отклонён' })[item.status]
  }
  return ({ cancel_requested: 'Отменяем задание', cancelled: 'Задание остановлено', cancel_unconfirmed: 'Не удалось подтвердить остановку задания', finished_after_interrupt: 'Задание завершилось после прерывания; результат отклонён' })[item.status]
}

function action(message) {
  if (state.value?.turns?.[message.id]?.status === 'interrupted' || message.status === 'interrupted') return 'Ответ прерван'
  return message.status === 'pending' || state.value?.pending?.turn === message.id ? activity.value : actions(message).at(-1)?.text || activity.value
}

function sources(message) {
  if (message.role !== 'assistant') return null
  if (message.sources) return message.sources
  if (currentQuestion(message) && requires('CONFIRM_SOURCES')) return state.value.tables
  return null
}

function scroll() {
  nextTick(() => {
    if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
  })
}

function updateChat(chat) {
  const item = conversations.value.find(entry => entry.id === chat.id)
  if (!item) {
    conversations.value.unshift(chat)
  } else if ((chat.version ?? 0) >= (item.version ?? 0)) {
    Object.assign(item, chat)
  }
}

function update(event) {
  if (event.type !== 'snapshot' && event.type !== 'state') return
  if (event.version < version.value) return
  version.value = event.version
  state.value = event.data.state
  if (waiting.value && messages.value.some(message => message.id === waiting.value && ['done', 'error', 'interrupted'].includes(message.status))) waiting.value = ''
  if (waitingVersion.value && version.value >= waitingVersion.value && !waiting.value) waitingVersion.value = 0
  if (acceptedTurn.value && state.value?.turns?.[acceptedTurn.value]) acceptedTurn.value = ''
  if (stopping.value && stopping.value !== `${current.value}/${activeTurn.value}`) stopping.value = ''
  const item = selected.value
  if (item && state.value) {
    updateChat({ id: item.id, title: state.value.title || item.title, phase: state.value.phase, version: event.version })
  }
  scroll()
}

function open(id) {
  stream?.close()
  current.value = id
  localStorage.setItem('mart-active', id)
  state.value = null
  version.value = 0
  progressOpen.value = {}
  sourcesOpen.value = {}
  sidebarOpen.value = false
  waiting.value = ''
  waitingVersion.value = 0
  acceptedTurn.value = ''
  stopping.value = ''
  error.value = ''
  key.value = ''
  subscription.value = ''
  if (!id) return
  const connection = new EventSource(`/api/drafts/${id}/events`)
  stream = connection
  connection.onmessage = message => {
    if (stream !== connection || current.value !== id) return
    try { update(JSON.parse(message.data)) } catch { error.value = 'Не удалось прочитать событие сервера' }
  }
  connection.onerror = () => { if (stream === connection && current.value === id) error.value = 'Соединение прервано. Восстанавливаем его' }
  connection.onopen = () => { if (stream === connection && current.value === id) error.value = '' }
}

async function request(path, body, refresh = true) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!response.ok) {
    if (response.status === 409 && refresh) open(current.value)
    throw new Error(response.status === 409 ? 'Черновик изменился. Данные обновлены, повторите действие' : 'Не удалось сохранить действие')
  }
  return response.json()
}

async function send() {
  const text = draft.value.trim()
  if (!text || locked.value) return
  sending.value = true
  error.value = ''
  try {
    if (!current.value) {
      const response = await request('/api/drafts', {})
      updateChat({ id: response.id, title: 'Новая витрина', phase: 'sources', version: response.version })
      open(response.id)
    }
    const id = crypto.randomUUID()
    waiting.value = id
    const draftId = current.value
    const receipt = await request(`/api/drafts/${draftId}/messages`, { event_id: id, expected_version: version.value, text })
    if (current.value !== draftId) return
    if (!state.value?.turns?.[id]) acceptedTurn.value = id
    waitingVersion.value = receipt.version
    if (version.value >= waitingVersion.value && !waiting.value) waitingVersion.value = 0
    draft.value = ''
  } catch (failure) {
    waiting.value = ''
    error.value = failure.message
  } finally {
    sending.value = false
  }
}

async function retry(message) {
  if (locked.value) return
  sending.value = true
  waiting.value = message.id
  error.value = ''
  try {
    if (message.retry_reply) {
      const receipt = await request(`/api/drafts/${current.value}/turns/${encodeURIComponent(message.id)}/retry-reply`, { event_id: crypto.randomUUID(), expected_version: version.value })
      waitingVersion.value = receipt.version
      if (version.value >= waitingVersion.value && !waiting.value) waitingVersion.value = 0
    } else {
      await request(`/api/drafts/${current.value}/messages`, { event_id: message.id, expected_version: version.value, text: message.text })
    }
  } catch (failure) {
    waiting.value = ''
    error.value = failure.message
  } finally {
    sending.value = false
  }
}

async function command(proposal) {
  if (!current.value || locked.value) return
  sending.value = true
  error.value = ''
  try {
    const id = crypto.randomUUID()
    const draftId = current.value
    const receipt = await request(`/api/drafts/${draftId}/commands`, { event_id: id, expected_version: version.value, proposal })
    if (current.value !== draftId) return
    if (!state.value?.turns?.[id]) acceptedTurn.value = id
    waitingVersion.value = receipt.version
    if (version.value >= waitingVersion.value) waitingVersion.value = 0
  } catch (failure) {
    error.value = failure.message
  } finally {
    sending.value = false
  }
}

async function stop() {
  const draftId = current.value
  const turn = activeTurn.value
  if (!draftId || !turn || stoppingCurrent.value) return
  const token = `${draftId}/${turn}`
  const event = cancellationIds.get(token) || crypto.randomUUID()
  cancellationIds.set(token, event)
  stopping.value = token
  error.value = ''
  try {
    await request(`/api/drafts/${draftId}/turns/${encodeURIComponent(turn)}/cancel`, { event_id: event }, false)
    // Квитанция не является подтверждением остановки — ожидаем снимок/SSE.
  } catch (failure) {
    if (current.value === draftId && stopping.value === token) {
      stopping.value = ''
      if (activeTurn.value === turn) error.value = failure.message
    }
  }
}

function saveKey(value) {
  const names = value.split(',').map(name => name.trim()).filter(Boolean)
  if (!names.length) return
  command({ facts: names.map(name => ({ kind: 'key', table: keyTable.value, name, value: 'ключ' })) })
}

function saveSubscription(value) {
  if (!value.trim()) return
  command({ facts: [{ kind: 'subscription', table: subscriptionTable.value, name: '', value: value.trim() }] })
}

function toggleTheme() {
  theme.value = theme.value === 'light' ? 'dark' : 'light'
  localStorage.setItem('chat-theme', theme.value)
}

onMounted(async () => {
  try {
    const response = await fetch('/api/drafts')
    if (!response.ok) throw new Error('Список диалогов недоступен')
    conversations.value = await response.json()
    const saved = localStorage.getItem('mart-active')
    open(conversations.value.some(chat => chat.id === saved) ? saved : conversations.value[0]?.id || '')
    titlesStream = new EventSource('/api/drafts/events')
    titlesStream.onmessage = message => {
      try { JSON.parse(message.data).forEach(updateChat) } catch { /* Снимок активного диалога остаётся доступен. */ }
    }
  } catch (failure) {
    error.value = failure.message
  }
})

onBeforeUnmount(() => {
  stream?.close()
  titlesStream?.close()
})
</script>

<template>
  <div class="app-shell" :class="{ 'app-shell--collapsed': !expanded }" :data-theme="theme" data-testid="app-shell">
    <div v-if="sidebarOpen" class="sidebar-scrim" @click="sidebarOpen = false"></div>
    <aside class="sidebar" :class="{ 'sidebar--open': sidebarOpen }" aria-label="Боковая панель" :aria-hidden="!expanded && !sidebarOpen ? 'true' : undefined" :inert="!expanded && !sidebarOpen">
      <div class="sidebar-top">
        <div class="brand-row">
          <span class="brand">Витрина</span>
          <button class="icon-button sidebar-collapse" aria-label="Скрыть боковую панель" type="button" @click="expanded = false">☰</button>
        </div>
        <button class="sidebar-action" type="button" data-testid="new-chat" @click="open('')">＋ <span>Новая витрина</span></button>
        <nav class="conversation-list" aria-label="История диалогов">
          <p class="history-title">Черновики</p>
          <button v-for="chat in conversations" :key="chat.id" class="conversation-item" :class="{ 'conversation-item--active': current === chat.id }" type="button" data-testid="conversation-item" :aria-current="current === chat.id ? 'page' : undefined" @click="open(chat.id)">
            <span class="conversation-name">{{ chat.title }}</span>
          </button>
        </nav>
      </div>
      <div class="sidebar-bottom">
        <button class="sidebar-action" type="button" data-testid="theme-toggle" @click="toggleTheme">{{ theme === 'light' ? 'Тёмная тема' : 'Светлая тема' }}</button>
        <p class="sidebar-note">Диалоговое создание витрины</p>
      </div>
    </aside>

    <main class="chat-main">
      <header class="topbar">
        <button class="icon-button menu-button" type="button" aria-label="Открыть боковую панель" @click="sidebarOpen = true">☰</button>
        <button v-if="!expanded" class="icon-button desktop-open" type="button" aria-label="Показать боковую панель" @click="expanded = true">☰</button>
        <span class="topbar-title">{{ selected?.title || 'Новая витрина' }}</span>
        <span v-if="state" class="demo-badge">{{ state.phase }}</span>
      </header>

      <div class="chat-stage" :class="{ 'chat-stage--empty': !hasContent }">
        <div v-if="!hasContent" class="welcome"><h1>Опишите задачу и источники витрины</h1></div>
        <div v-else :key="current" ref="transcript" class="message-list" role="log" aria-label="Переписка" aria-live="polite">
          <div class="message-column">
            <article v-for="message in messages" :key="message.id" class="message" :class="`message--${message.role}`" :data-testid="`${message.role}-message`">
              <div v-if="message.role === 'user'" class="user-bubble">{{ message.text }}<button v-if="message.status === 'error' && (!message.retry_reply || (clarification?.turn === message.id && lastUser?.id === message.id))" type="button" class="retry-button" :disabled="locked" @click="retry(message)">{{ message.retry_reply ? 'Повторить генерацию' : 'Повторить разбор' }}</button></div>
              <div v-else class="assistant-turn">
                <div class="assistant-message">{{ message.text }}</div>
                <section v-if="currentQuestion(message) && keyTable" class="question-panel" aria-label="Выбор ключа">
                  <p class="question-help">Выберите поле таблицы {{ keyTable }}. Для составного ключа введите поля через запятую.</p>
                  <div class="question-options" role="group" aria-label="Возможные ключи"><button v-for="(name, index) in keyOptions" :key="name" type="button" class="question-option" :data-testid="index === 0 ? 'key-suggestion' : undefined" :disabled="locked" @click="saveKey(name)"><span>{{ name }}</span><span aria-hidden="true">›</span></button></div>
                  <div class="question-custom"><input v-model="key" aria-label="Поля ключа" placeholder="Другой ответ"><button type="button" class="question-submit" :disabled="locked || !key.trim()" @click="saveKey(key)">Отправить</button></div>
                </section>
                <section v-if="currentQuestion(message) && subscriptionTable" class="question-panel" aria-label="Выбор подписки">
                  <p class="question-help">Варианты для {{ subscriptionTable }} — предположения. Проверьте название перед выбором.</p>
                  <div class="question-options" role="group" aria-label="Возможные названия подписки"><button v-for="name in subscriptionOptions" :key="name" type="button" class="question-option" :disabled="locked" @click="saveSubscription(name)"><span>{{ name }}</span><span aria-hidden="true">›</span></button></div>
                  <div class="question-custom"><input v-model="subscription" aria-label="Название подписки" placeholder="Другой ответ"><button type="button" class="question-submit" data-testid="subscription-save" :disabled="locked || !subscription.trim()" @click="saveSubscription(subscription)">Отправить</button></div>
                </section>
                <section v-if="sources(message) && Object.keys(sources(message)).length" class="sources-section" aria-label="Сведения об источниках">
                  <button type="button" class="disclosure-toggle sources-toggle" data-testid="sources-toggle" :aria-expanded="Boolean(sourcesOpen[message.id])" :aria-controls="`sources-${message.id}`" @click="sourcesOpen[message.id] = !sourcesOpen[message.id]"><span>Сведения об источниках</span><span class="disclosure-chevron" aria-hidden="true"></span></button>
                  <div :id="`sources-${message.id}`" class="sources-body" data-testid="sources-body" :hidden="!sourcesOpen[message.id]">
                    <div v-for="(table, name) in sources(message)" :key="name" class="source-table">
                      <strong>{{ table.schema || 'Схема не указана' }}.{{ name }}</strong>
                      <p>Поля: {{ Object.entries(table.attributes).map(([field, type]) => `${field} ${type}`).join(', ') || 'не указаны' }}</p>
                      <p>Ключ: {{ table.keys.join(', ') || 'не указан' }}</p>
                      <p>Партиция: {{ table.partition || 'не указана' }} · Подписка: {{ table.subscription || 'не указана' }}</p>
                      <p v-if="Object.keys(table.relations).length">Связи: {{ Object.entries(table.relations).map(([name, condition]) => `${name}: ${condition}`).join('; ') }}</p>
                    </div>
                  </div>
                  <button v-if="currentQuestion(message) && !state.confirmed && requires('CONFIRM_SOURCES')" type="button" class="choice-option" :disabled="locked" @click="command({ intent: 'confirm_sources' })">Подтвердить источники</button>
                </section>
              </div>
              <div v-if="message.role === 'user' && (message.status === 'interrupted' || state?.turns?.[message.id]?.status === 'interrupted')" class="cancellation-status" data-testid="interrupted-turn">
                <span>Ответ прерван</span>
                <span v-for="item in cancellationActions(message)" :key="item.id" data-testid="cancel-outcome">{{ cancellationLabel(item) }}</span>
              </div>
              <p v-if="message.role === 'assistant' && message.status === 'interrupted'" class="cancellation-status">Ответ прерван</p>
              <section v-if="message.role === 'user' && actions(message).length" class="progress-section" :aria-label="action(message)">
                <button type="button" class="disclosure-toggle progress-toggle" data-testid="progress-toggle" :aria-expanded="Boolean(progressOpen[message.id])" :aria-controls="`progress-${message.id}`" @click="progressOpen[message.id] = !progressOpen[message.id]"><span>{{ action(message) }}</span><span class="disclosure-chevron" aria-hidden="true"></span></button>
                <ol :id="`progress-${message.id}`" class="progress-steps" data-testid="progress-body" :hidden="!progressOpen[message.id]"><li v-for="(item, index) in actions(message)" :key="index">{{ item.text }}</li></ol>
              </section>
            </article>
            <section v-if="state?.profile" class="result-card">
              <h2>Отчёт профилирования</h2><p>{{ state.profile.summary }}</p>
              <button v-if="!state.profile_accepted" type="button" class="choice-option" :disabled="locked" @click="command({ intent: 'continue_profile', artifact_id: state.profile.id })">Продолжить</button>
            </section>
            <section v-if="state?.prototype" class="result-card">
              <h2>Алгоритм</h2><p>{{ state.prototype.algorithm }}</p>
              <div v-if="!state.algorithm_accepted" class="choice-list">
                <button type="button" class="choice-option" :disabled="locked" @click="command({ intent: 'accept_algorithm', artifact_id: state.prototype.id })">Принять алгоритм</button>
                <input v-model="revision" aria-label="Правка алгоритма" placeholder="Опишите правку">
                <button type="button" class="choice-option" :disabled="locked || !revision.trim()" @click="command({ intent: 'revise_algorithm', artifact_id: state.prototype.id, revision }); revision = ''">Исправить</button>
              </div>
            </section>
            <section v-if="state?.phase === 'assembly' && !state.target" class="result-card">
              <h2>Имя целевой таблицы</h2>
              <input v-model="target" aria-label="Имя целевой таблицы" placeholder="Например, mart_orders">
              <button type="button" class="choice-option" :disabled="locked || !target.trim()" @click="command({ target }); target = ''">Сохранить имя</button>
            </section>
            <section v-if="state?.result" class="result-card"><h2>Витрина готова</h2><p>{{ state.result.summary }}: {{ state.result.target }}</p></section>
          </div>
        </div>
        <div class="composer-area">
          <p v-if="error" class="error-message" role="alert">{{ error }}</p>
          <p v-if="stoppingCurrent" class="cancellation-status" role="status">Останавливаем…</p>
          <form class="composer" @submit.prevent="send">
            <textarea v-model="draft" aria-label="Сообщение" placeholder="Опишите задачу или ответьте на вопрос" rows="2" @keydown.enter.exact.prevent="send"></textarea>
            <button v-if="activeTurn" class="send-button stop-button" type="button" data-testid="stop" :aria-label="stoppingCurrent ? 'Останавливаем…' : 'Остановить'" :title="stoppingCurrent ? 'Останавливаем…' : 'Остановить'" :disabled="stoppingCurrent" @click="stop"><span aria-hidden="true" class="stop-symbol"></span></button>
            <button v-else class="send-button" type="submit" data-testid="send" aria-label="Отправить сообщение" :disabled="!draft.trim() || locked">↑</button>
          </form>
          <p class="composer-caption">Сведения проверяются перед запуском каждого этапа</p>
        </div>
      </div>
    </main>
  </div>
</template>
