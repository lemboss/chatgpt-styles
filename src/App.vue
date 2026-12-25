<script setup>
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { animate, effect, reply, title } from './chat.js'

const choices = Object.freeze(['Расскажи подробнее', 'Приведи пример', 'Другой вариант'])

function initialTheme() {
  const saved = localStorage.getItem('chat-theme')
  if (saved === 'light' || saved === 'dark') return saved
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function restore() {
  try {
    const saved = JSON.parse(localStorage.getItem('chat-history') || '{"chats":[],"active":0}')
    return {
      chats: saved.chats.map(chat => ({
        ...chat,
        messages: chat.messages.map(message => message.role === 'assistant' ? { ...message, pieces: [message.text] } : message),
      })),
      active: saved.active,
    }
  } catch {
    return { chats: [], active: 0 }
  }
}

const saved = restore()
const theme = ref(initialTheme())
const changing = ref(false)
const sidebar = ref(false)
const expanded = ref(true)
const draft = ref('')
const conversations = ref(saved.chats)
const current = ref(saved.active)
const selected = computed(() => conversations.value.find(chat => chat.id === current.value))
const messages = computed(() => selected.value?.messages ?? [])
const busy = ref(false)
const transcript = ref(null)
const entrance = ref([])
let identifier = conversations.value.reduce((largest, chat) => Math.max(largest, chat.id, ...chat.messages.map(message => message.id)), 0)
let cancel = () => {}
let timer

function persist() {
  localStorage.setItem('chat-history', JSON.stringify({
    active: current.value,
    chats: conversations.value.map(chat => ({
      id: chat.id,
      title: chat.title,
      sequence: chat.sequence,
      messages: chat.messages.map(message => ({
        id: message.id,
        role: message.role,
        text: message.text,
        ...(message.role === 'assistant' ? { mode: message.mode, selected: message.selected } : {}),
      })),
    })),
  }))
}

function scroll() {
  nextTick(() => {
    if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
  })
}

function send() {
  const content = draft.value.trim()
  if (!content || busy.value) return
  if (!selected.value) {
    const id = ++identifier
    conversations.value.unshift({ id, title: title(content), sequence: 0, messages: [] })
    current.value = id
  }
  const chat = selected.value
  chat.messages.push({ id: ++identifier, role: 'user', text: content })
  chat.messages.push({ id: ++identifier, role: 'assistant', text: reply(chat.sequence++), pieces: [], mode: effect(), selected: '' })
  const answer = chat.messages.at(-1)
  entrance.value = [chat.messages.at(-2).id, answer.id]
  draft.value = ''
  busy.value = true
  persist()
  cancel = animate(answer.text, answer.mode, piece => {
    answer.pieces.push(piece)
    scroll()
  }, () => {
    busy.value = false
    persist()
    scroll()
  })
  scroll()
}

function choose(message, option) {
  message.selected = option
  persist()
  draft.value = option
  send()
}

function settle() {
  cancel()
  if (!busy.value) return
  const answer = messages.value.at(-1)
  if (answer?.role === 'assistant') answer.pieces = [answer.text]
  busy.value = false
  persist()
}

function fresh() {
  settle()
  current.value = 0
  entrance.value = []
  draft.value = ''
  sidebar.value = false
  persist()
}

function open(id) {
  settle()
  current.value = id
  entrance.value = []
  draft.value = ''
  sidebar.value = false
  persist()
  scroll()
}

function toggle() {
  theme.value = theme.value === 'light' ? 'dark' : 'light'
  localStorage.setItem('chat-theme', theme.value)
  changing.value = true
  clearTimeout(timer)
  timer = setTimeout(() => { changing.value = false }, 420)
}

function reveal() {
  expanded.value = true
  sidebar.value = true
}

onBeforeUnmount(() => {
  settle()
  clearTimeout(timer)
})
</script>

<template>
  <div class="app-shell" :class="{ 'app-shell--collapsed': !expanded, 'app-shell--theme-changing': changing }" :data-theme="theme" data-testid="app-shell">
    <Transition name="scrim"><div v-if="sidebar" class="sidebar-scrim" @click="sidebar = false"></div></Transition>
    <aside class="sidebar" :class="{ 'sidebar--open': sidebar }" aria-label="Боковая панель" :aria-hidden="!expanded && !sidebar ? 'true' : undefined" :inert="!expanded && !sidebar">
      <div class="sidebar-top">
        <div class="brand-row">
          <span class="brand">ChatGPT</span>
          <button class="icon-button sidebar-collapse" type="button" data-testid="sidebar-collapse" aria-label="Скрыть боковую панель" @click="expanded = false">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" /></svg>
          </button>
          <button class="icon-button sidebar-close" type="button" aria-label="Закрыть боковую панель" @click="sidebar = false">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M5 5l14 14M19 5 5 19" /></svg>
          </button>
        </div>
        <button class="sidebar-action" type="button" data-testid="new-chat" @click="fresh">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7" /><path d="M16 3h5v5M21 3l-9 9" /></svg>
          <span>Новый чат</span>
        </button>
        <div class="sidebar-links" aria-hidden="true">
          <div class="sidebar-link"><span class="link-symbol">▧</span><span>Изображения</span></div>
          <div class="sidebar-link"><span class="link-symbol">◉</span><span>Плагины</span></div>
          <div class="sidebar-link"><span class="link-symbol">✧</span><span>Глубокое исследование</span></div>
        </div>
        <nav v-if="conversations.length" class="conversation-list" aria-label="История чатов">
          <p class="history-title">Ваши чаты</p>
          <button v-for="chat in conversations" :key="chat.id" class="conversation-item" :class="{ 'conversation-item--active': current === chat.id }" type="button" data-testid="conversation-item" :aria-current="current === chat.id ? 'page' : undefined" :title="chat.title" @click="open(chat.id)">
            <span class="conversation-name">{{ chat.title }}</span>
          </button>
        </nav>
      </div>
      <div class="sidebar-bottom">
        <button class="sidebar-action theme-action" type="button" data-testid="theme-toggle" :aria-label="theme === 'light' ? 'Включить тёмную тему' : 'Включить светлую тему'" @click="toggle">
          <svg v-if="theme === 'light'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5 8.5 8.5 0 1 0 20.5 14.2Z" /></svg>
          <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" /></svg>
          <span>{{ theme === 'light' ? 'Тёмная тема' : 'Светлая тема' }}</span>
        </button>
        <p class="sidebar-note">Демонстрационный чат</p>
      </div>
    </aside>

    <main class="chat-main">
      <header class="topbar">
        <button class="icon-button menu-button" type="button" aria-label="Открыть боковую панель" @click="reveal">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
        </button>
        <button v-if="!expanded" class="icon-button desktop-open" type="button" data-testid="sidebar-expand" aria-label="Показать боковую панель" @click="expanded = true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" /></svg>
        </button>
        <span class="topbar-title">ChatGPT</span>
        <span class="demo-badge">Демо</span>
      </header>

      <div class="chat-stage" :class="{ 'chat-stage--empty': messages.length === 0 }">
        <div v-if="messages.length === 0" class="welcome">
          <h1>С чего начнем?</h1>
        </div>
        <div v-else :key="current" ref="transcript" class="message-list" role="log" aria-label="Переписка" aria-live="polite">
          <div class="message-column">
            <article v-for="message in messages" :key="message.id" class="message" :class="[`message--${message.role}`, { 'message--enter': entrance.includes(message.id) }]" :data-testid="`${message.role}-message`">
              <div v-if="message.role === 'user'" class="user-bubble">{{ message.text }}</div>
              <div v-else class="assistant-turn">
                <div class="assistant-message" :class="`assistant-message--${message.mode}`" role="status" :aria-label="message.text">
                  <span v-if="message.pieces.length === 0" class="thinking" aria-hidden="true"><i></i><i></i><i></i></span>
                  <span v-for="(piece, index) in message.pieces" :key="index" class="answer-piece" aria-hidden="true">{{ piece }}</span>
                  <span v-if="busy && message.id === messages[messages.length - 1].id" class="cursor" aria-hidden="true"></span>
                </div>
                <div v-if="message.selected || (!busy && message.id === messages[messages.length - 1].id)" class="choice-list" role="group" aria-label="Варианты продолжения">
                  <p class="choice-title">Что обсудим дальше?</p>
                  <button v-for="option in message.selected ? [message.selected] : choices" :key="option" class="choice-option" :class="{ 'choice-option--selected': message.selected === option }" type="button" :disabled="Boolean(message.selected)" @click="choose(message, option)">{{ option }}</button>
                </div>
              </div>
            </article>
          </div>
        </div>

        <div class="composer-area">
          <form class="composer" @submit.prevent="send">
            <span class="composer-plus" aria-hidden="true">+</span>
            <textarea v-model="draft" aria-label="Сообщение" placeholder="Спросите ChatGPT" rows="1" @keydown.enter.exact.prevent="send"></textarea>
            <button class="send-button" type="submit" data-testid="send" aria-label="Отправить сообщение" :disabled="!draft.trim() || busy">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5m-6 6 6-6 6 6" /></svg>
            </button>
          </form>
          <p v-if="messages.length > 0" class="composer-caption">Ответы заданы заранее и не создаются ИИ</p>
        </div>
      </div>
      <p v-if="messages.length === 0" class="page-caption">Ответы заданы заранее и не создаются ИИ</p>
    </main>
  </div>
</template>
