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
const progressOpen = ref({})
const sourcesOpen = ref({})
const sidebarOpen = ref(false)
const expanded = ref(true)
const transcript = ref(null)
const messages = computed(() => state.value?.messages ?? [])
const progress = computed(() => (state.value?.progress ?? []).filter(item => item.turn))
const activity = computed(() => {
  if (state.value?.activity) return state.value.activity
  if (state.value?.phase === 'sources' && state.value?.question?.startsWith('Укажите ')) return `Уточняю ${state.value.question.slice(8).split(' или явно')[0]}`
  return ({ sources: 'Проверяю сведения об источниках', profiling: 'Профилирую источники', prototype: 'Создаю алгоритм витрины', physical: 'Формирую физическую модель', assembly: 'Собираю витрину', complete: 'Показываю готовую витрину' })[state.value?.phase] || 'Работаю над витриной'
})
const hasContent = computed(() => messages.value.length > 0 || progress.value.length > 0 || Boolean(Object.keys(state.value?.tables ?? {}).length))
const selected = computed(() => conversations.value.find(chat => chat.id === current.value))
const locked = computed(() => sending.value || Boolean(waiting.value) || Boolean(waitingVersion.value) || Boolean(state.value?.pending))
const keyTable = computed(() => state.value?.question?.match(/^Укажите ключ таблицы (.+)$/)?.[1] || '')
const subscriptionTable = computed(() => state.value?.question?.match(/^Укажите название подписки таблицы (.+)$/)?.[1] || '')
const keyOptions = computed(() => Object.keys(state.value?.tables?.[keyTable.value]?.attributes ?? {}).sort((left, right) => {
  const rank = name => /^id$/i.test(name) ? 0 : /(?:^|_)id$|Id$|Key$|^key$/i.test(name) ? 1 : 2
  return rank(left) - rank(right)
}).slice(0, 4))
const subscriptionOptions = computed(() => subscriptionTable.value ? [subscriptionTable.value, `${subscriptionTable.value}_feed`] : [])
let stream

function actions(message) {
  return progress.value.filter(item => item.turn === message.id)
}

function action(message) {
  return message.status === 'pending' || state.value?.pending?.turn === message.id ? activity.value : actions(message).at(-1)?.text || activity.value
}

function sources(message) {
  if (message.role !== 'assistant') return null
  if (message.sources) return message.sources
  if (message.id === messages.value.at(-1)?.id && state.value?.question === 'Проверьте и подтвердите сведения об источниках') return state.value.tables
  return null
}

function scroll() {
  nextTick(() => {
    if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
  })
}

function update(event) {
  if (event.type !== 'snapshot' && event.type !== 'state') return
  if (event.version < version.value) return
  version.value = event.version
  state.value = event.data.state
  if (waiting.value && messages.value.some(message => message.id === waiting.value && ['done', 'error'].includes(message.status))) waiting.value = ''
  if (waitingVersion.value && version.value >= waitingVersion.value && !waiting.value) waitingVersion.value = 0
  const item = selected.value
  if (item && state.value) {
    item.title = state.value.title || item.title
    item.phase = state.value.phase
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
  error.value = ''
  key.value = ''
  subscription.value = ''
  if (!id) return
  stream = new EventSource(`/api/drafts/${id}/events`)
  stream.onmessage = message => {
    try { update(JSON.parse(message.data)) } catch { error.value = 'Не удалось прочитать событие сервера' }
  }
  stream.onerror = () => { error.value = 'Соединение прервано. Восстанавливаем его' }
  stream.onopen = () => { error.value = '' }
}

async function request(path, body) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!response.ok) {
    if (response.status === 409) open(current.value)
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
      conversations.value.unshift({ id: response.id, title: 'Новая витрина', phase: 'sources' })
      open(response.id)
    }
    const id = crypto.randomUUID()
    waiting.value = id
    const receipt = await request(`/api/drafts/${current.value}/messages`, { event_id: id, expected_version: version.value, text })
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
    await request(`/api/drafts/${current.value}/messages`, { event_id: message.id, expected_version: version.value, text: message.text })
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
    const receipt = await request(`/api/drafts/${current.value}/commands`, { event_id: crypto.randomUUID(), expected_version: version.value, proposal })
    waitingVersion.value = receipt.version
    if (version.value >= waitingVersion.value) waitingVersion.value = 0
  } catch (failure) {
    error.value = failure.message
  } finally {
    sending.value = false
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
  } catch (failure) {
    error.value = failure.message
  }
})

onBeforeUnmount(() => stream?.close())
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
              <div v-if="message.role === 'user'" class="user-bubble">{{ message.text }}<button v-if="message.status === 'error'" type="button" class="retry-button" :disabled="locked" @click="retry(message)">Повторить разбор</button></div>
              <div v-else class="assistant-turn">
                <p v-if="message.id === messages.at(-1)?.id && state?.question_position" class="question-position" data-testid="question-position">Вопрос {{ state.question_position.current }} из {{ state.question_position.total }}</p>
                <div class="assistant-message">{{ message.text }}</div>
                <section v-if="message.id === messages.at(-1)?.id && keyTable" class="question-panel" aria-label="Выбор ключа">
                  <p class="question-help">Выберите поле таблицы {{ keyTable }}. Для составного ключа введите поля через запятую.</p>
                  <div class="question-options" role="group" aria-label="Возможные ключи"><button v-for="(name, index) in keyOptions" :key="name" type="button" class="question-option" :data-testid="index === 0 ? 'key-suggestion' : undefined" :disabled="locked" @click="saveKey(name)"><span>{{ name }}</span><span aria-hidden="true">›</span></button></div>
                  <div class="question-custom"><input v-model="key" aria-label="Поля ключа" placeholder="Другой ответ"><button type="button" class="question-submit" :disabled="locked || !key.trim()" @click="saveKey(key)">Отправить</button></div>
                </section>
                <section v-if="message.id === messages.at(-1)?.id && subscriptionTable" class="question-panel" aria-label="Выбор подписки">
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
                  <button v-if="message.id === messages.at(-1)?.id && !state.confirmed && state.question === 'Проверьте и подтвердите сведения об источниках'" type="button" class="choice-option" :disabled="locked" @click="command({ intent: 'confirm_sources' })">Подтвердить источники</button>
                </section>
              </div>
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
          <form class="composer" @submit.prevent="send">
            <textarea v-model="draft" aria-label="Сообщение" placeholder="Опишите задачу или ответьте на вопрос" rows="2" @keydown.enter.exact.prevent="send"></textarea>
            <button class="send-button" type="submit" data-testid="send" aria-label="Отправить сообщение" :disabled="!draft.trim() || locked">↑</button>
          </form>
          <p class="composer-caption">Сведения проверяются перед запуском каждого этапа</p>
        </div>
      </div>
    </main>
  </div>
</template>
