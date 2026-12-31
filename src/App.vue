<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import AttachmentCard from './AttachmentCard.vue'
import { FILE_ACCEPT, MAX_FILES, useAttachments } from './attachments.js'

const theme = ref(localStorage.getItem('chat-theme') || 'light')
const conversations = ref([])
const pendingRequests = reactive(new Map())
const queues = reactive(new Map())
const optimistic = reactive(new Map())
const steering = reactive(new Map())
const deferred = new Map()
const seenResponses = reactive(new Map())
const current = ref('')
const attachments = useAttachments(current)
const attachmentFiles = attachments.files
const attachmentPending = attachments.pending
const fileInput = ref(null)
const attachmentMenu = ref(false)
const state = ref(null)
const version = ref(0)
const draft = ref('')
const composerField = ref(null)
const composerExpanded = ref(false)
const composerMultiline = ref(false)
const composerOverflow = ref(false)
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
const messages = computed(() => {
  const saved = state.value?.messages ?? []
  return saved.concat([...optimistic.values()].filter(message => message.draftId === current.value && !saved.some(item => item.id === message.id)))
})
const progress = computed(() => (state.value?.progress ?? []).filter(item => item.turn))
const activity = computed(() => {
  if (state.value?.activity) return state.value.activity
  return ({ sources: 'Проверяю сведения об источниках', profiling: 'Профилирую источники', prototype: 'Создаю алгоритм витрины', physical: 'Формирую физическую модель', assembly: 'Собираю витрину', complete: 'Показываю готовую витрину' })[state.value?.phase] || 'Работаю над витриной'
})
const hasContent = computed(() => messages.value.length > 0 || progress.value.length > 0 || Boolean(Object.keys(state.value?.tables ?? {}).length))
const selected = computed(() => conversations.value.find(chat => chat.id === current.value))
const queuedItems = computed(() => (queues.get(current.value)?.items ?? []).filter(item => item.status === 'queued' && !optimistic.has(item.id)))
const queuePaused = computed(() => Boolean(queues.get(current.value)?.paused))
const queueError = computed(() => queues.get(current.value)?.error || '')
const choicesLocked = computed(() => locked.value || Boolean(queues.get(current.value)?.items.length))
const editing = ref('')
const editText = ref('')
const openingConversation = computed(() => Boolean(current.value) && !state.value && ![...optimistic.values()].some(message => message.draftId === current.value))
const activeTurn = computed(() => {
  const turns = state.value?.turns
  if (turns) {
    if (acceptedTurn.value && !turns[acceptedTurn.value]) return acceptedTurn.value
    const active = Object.values(turns).find(turn => turn.status === 'active')
    if (active) return active.id
    return ''
  }
  return state.value?.pending?.turn || state.value?.messages?.find(message => message.role === 'user' && message.status === 'pending')?.id || acceptedTurn.value
})
const stoppingCurrent = computed(() => Boolean(activeTurn.value) && stopping.value === `${current.value}/${activeTurn.value}`)
const locked = computed(() => openingConversation.value || sending.value || Boolean(waiting.value) || Boolean(waitingVersion.value) || Boolean(activeTurn.value) || Boolean(selected.value?.active_turn_id) || pendingRequests.has(current.value))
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
let draftsStream
let navigation = 0
let creating

function queue(id) {
  if (!queues.has(id)) queues.set(id, { items: [], version: 0, state: null, ready: false, paused: false, error: '', busy: false, stream: null, retries: 0 })
  return queues.get(id)
}

function persistQueue() {
  const saved = {}
  for (const [id, entry] of queues) if (entry.items.length) saved[id] = { items: entry.items, paused: entry.paused, error: entry.error }
  sessionStorage.setItem('mart-message-queues', JSON.stringify(saved))
}

function restoreQueues() {
  try {
    const saved = JSON.parse(sessionStorage.getItem('mart-message-queues') || '{}')
    for (const [id, entry] of Object.entries(saved)) if (id && Array.isArray(entry.items)) {
      const restored = queue(id)
      restored.items = entry.items.map(item => ({ ...item, status: item.status === 'accepted' ? 'accepted' : 'queued' }))
      restored.paused = Boolean(entry.paused)
      restored.error = entry.error || ''
    }
  } catch { sessionStorage.removeItem('mart-message-queues') }
}

function queueUpdate(id, event) {
  if (event.type !== 'snapshot' && event.type !== 'state') return
  const entry = queue(id)
  if (event.version < entry.version) return
  entry.version = event.version
  entry.state = event.data.state
  entry.ready = true
  const head = entry.items[0]
  if (head) {
    if (['failed', 'interrupted'].includes(entry.state?.turns?.[head.after]?.status)) entry.paused = true
    const recorded = entry.state?.messages?.some(message => message.id === head.id && message.role === 'user')
    if (recorded) head.status = 'accepted'
    const status = entry.state?.turns?.[head.id]?.status
    const replied = head.receiptVersion && event.version > head.receiptVersion && entry.state?.last_response_id && entry.state.last_response_id !== head.previousResponse && !entry.state?.active_turn_id
    if ((recorded && status === 'steered') || (recorded && ['completed', 'failed', 'interrupted'].includes(status) && !entry.state?.active_turn_id) || replied) {
      entry.items.shift()
      if (status === 'failed' || status === 'interrupted') entry.paused = true
      entry.retries = 0
    } else if (!recorded && !entry.busy && !entry.state?.active_turn_id && head.status === 'accepted' && (!head.receiptVersion || event.version >= head.receiptVersion)) head.status = 'queued'
  }
  persistQueue()
  pump(id)
  flushDeferred(id)
}

function background(id) {
  if (!id || id === current.value || !queues.get(id)?.items.length || queues.get(id).stream) return
  const entry = queue(id)
  entry.ready = false
  const connection = new EventSource(`/api/drafts/${id}/events`)
  entry.stream = connection
  connection.onmessage = message => {
    try { queueUpdate(id, JSON.parse(message.data)) } catch { entry.paused = true; persistQueue() }
  }
  connection.onerror = () => { entry.ready = false }
}

function refreshQueue(id) {
  const entry = queue(id)
  entry.ready = false
  if (id === current.value) open(id)
  else { entry.stream?.close(); entry.stream = null; background(id) }
}

async function pump(id) {
  const entry = queue(id)
  const head = entry.items[0]
  if (!head || head.status !== 'queued' || head.id === editing.value || entry.busy || entry.paused || !entry.ready || (sending.value && current.value === id) || entry.state?.active_turn_id || Object.values(entry.state?.turns ?? {}).some(turn => turn.status === 'active')) return
  entry.busy = true
  head.status = 'sending'
  head.previousResponse = entry.state?.last_response_id || ''
  persistQueue()
  beginRequest(id)
  try {
    const body = { event_id: head.id, expected_version: entry.version, text: head.text }
    if (head.attachments.length) body.attachment_ids = head.attachments.map(file => file.id)
    const receipt = await request(`/api/drafts/${id}/messages`, body, false)
    head.status = 'accepted'
    head.receiptVersion = receipt.version
    acceptRequest(id, receipt)
    if (current.value === id && entry.items.includes(head)) {
      waiting.value = head.id
      if (!state.value?.turns?.[head.id]) acceptedTurn.value = head.id
      waitingVersion.value = receipt.version
    }
    if (entry.state && entry.version >= receipt.version) queueUpdate(id, { type: 'state', version: entry.version, data: { state: entry.state } })
  } catch (failure) {
    head.status = 'queued'
    pendingRequests.delete(id)
    if (failure.status === 409 && entry.retries < 3) { entry.retries += 1; refreshQueue(id) }
    else {
      entry.paused = true
      entry.error = failure.message
      if (current.value === id) error.value = failure.message
      optimistic.delete(head.id)
      failDeferred(id)
    }
  } finally {
    entry.busy = false
    persistQueue()
    pump(id)
  }
}

function removeQueued(item) {
  const entry = queue(current.value)
  entry.items.splice(entry.items.indexOf(item), 1)
  for (const file of item.attachments) fetch(`/api/attachments/${file.id}`, { method: 'DELETE' }).catch(() => {})
  persistQueue()
  pump(current.value)
}

function moveQueued(item, offset) {
  const items = queue(current.value).items
  const index = items.indexOf(item)
  const target = index + offset
  if (target < 0 || target >= items.length || items[target].status !== 'queued') return
  items.splice(index, 1)
  items.splice(target, 0, item)
  persistQueue()
}

function prioritizeQueued(item) {
  const entry = queue(current.value)
  const index = entry.items.indexOf(item)
  if (index < 0 || item.status !== 'queued') return
  entry.items.splice(index, 1)
  entry.items.splice(entry.items[0] && entry.items[0].status !== 'queued' ? 1 : 0, 0, item)
  item.after = ''
  persistQueue()
  if (entry.paused) resumeQueue()
  else pump(current.value)
}

function saveEdit(item) {
  const text = editText.value.trim()
  if (!text && !item.attachments.length) return
  if (text !== item.text) { item.text = text; item.id = crypto.randomUUID() }
  editing.value = ''
  persistQueue()
  pump(current.value)
}

function cancelEdit() {
  editing.value = ''
  pump(current.value)
}

function resumeQueue() {
  const entry = queue(current.value)
  entry.paused = false
  entry.error = ''
  if (entry.items[0]?.status === 'queued') entry.items[0].after = ''
  persistQueue()
  if (current.value) pump(current.value)
  else createDraft()
}

function actions(message) {
  return progress.value.filter(item => item.turn === message.id)
}

function steered(message) {
  return state.value?.turns?.[message.id]?.status === 'steered' || [...optimistic.values()].some(item => item.draftId === current.value && item.steerTurn === message.id)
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

function sizeComposer() {
  const field = composerField.value
  if (!field) return
  field.style.height = 'auto'
  if (field.scrollHeight) field.style.height = `${field.scrollHeight}px`
  composerMultiline.value = field.scrollHeight > 36
  composerOverflow.value = field.scrollHeight > field.clientHeight
}

function toggleComposer() {
  composerExpanded.value = !composerExpanded.value
  nextTick(() => {
    sizeComposer()
    composerField.value?.focus()
  })
}

function rememberResponse(id, response) {
  if (seenResponses.get(id) === (response || '')) return
  seenResponses.set(id, response || '')
  localStorage.setItem(`mart-seen-response:${id}`, response || '')
}

function initializeReadState(chat, initial) {
  if (seenResponses.has(chat.id) || !Object.hasOwn(chat, 'last_response_id')) return
  const saved = localStorage.getItem(`mart-seen-response:${chat.id}`)
  if (saved !== null) seenResponses.set(chat.id, saved)
  else rememberResponse(chat.id, initial ? chat.last_response_id : '')
}

function markViewed() {
  const chat = selected.value
  const response = state.value?.last_response_id
  if (document.visibilityState !== 'hidden' && chat && response && response === chat.last_response_id) {
    rememberResponse(chat.id, response)
  }
}

function conversationStatus(chat) {
  if (pendingRequests.has(chat.id) || chat.active_turn_id) return 'loading'
  if (chat.last_response_id && seenResponses.get(chat.id) !== chat.last_response_id) return 'unread'
  return ''
}

function beginRequest(id) {
  pendingRequests.set(id, { minimumVersion: (conversations.value.find(chat => chat.id === id)?.version ?? 0) + 1, accepted: false })
}

function reconcileRequest(chat) {
  const pending = pendingRequests.get(chat.id)
  if (pending?.accepted && chat.version >= pending.minimumVersion) pendingRequests.delete(chat.id)
}

function acceptRequest(id, receipt) {
  const pending = pendingRequests.get(id)
  if (!pending) return
  pending.accepted = true
  pending.minimumVersion = Math.max(pending.minimumVersion, receipt.version ?? 0)
  const chat = conversations.value.find(entry => entry.id === id)
  if (chat) reconcileRequest(chat)
}

function updateChat(chat) {
  const item = conversations.value.find(entry => entry.id === chat.id)
  if (item && (chat.version ?? 0) < (item.version ?? 0)) return
  initializeReadState(chat, false)
  if (!item) conversations.value.unshift(chat)
  else Object.assign(item, chat)
  reconcileRequest(item || chat)
}

function update(event) {
  if (event.type !== 'snapshot' && event.type !== 'state') return
  if (event.version < version.value) return
  version.value = event.version
  state.value = event.data.state
  for (const [id, message] of optimistic) if (message.draftId === current.value && state.value?.messages?.some(item => item.id === id)) optimistic.delete(id)
  queueUpdate(current.value, event)
  if (waiting.value && messages.value.some(message => message.id === waiting.value && ['done', 'error', 'interrupted'].includes(message.status))) waiting.value = ''
  if (waitingVersion.value && version.value >= waitingVersion.value && !waiting.value) waitingVersion.value = 0
  if (acceptedTurn.value && state.value?.turns?.[acceptedTurn.value]) acceptedTurn.value = ''
  if (stopping.value && stopping.value !== `${current.value}/${activeTurn.value}`) stopping.value = ''
  const item = selected.value
  if (item && state.value) {
    const summary = { id: item.id, title: state.value.title || item.title, phase: state.value.phase, version: event.version }
    if (Object.hasOwn(state.value, 'active_turn_id')) summary.active_turn_id = state.value.active_turn_id
    if (Object.hasOwn(state.value, 'last_response_id')) summary.last_response_id = state.value.last_response_id
    updateChat(summary)
    markViewed()
  }
  scroll()
}

function open(id) {
  const previous = current.value
  attachmentMenu.value = false
  if (previous !== id) editing.value = ''
  navigation += 1
  stream?.close()
  current.value = id
  if (previous && previous !== id) background(previous)
  queue(id).stream?.close()
  queue(id).stream = null
  if (id) queue(id).ready = false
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
  connection.onerror = () => { if (stream === connection && current.value === id) { queue(id).ready = false; error.value = 'Соединение прервано. Восстанавливаем его' } }
  connection.onopen = () => { if (stream === connection && current.value === id) error.value = '' }
}

async function request(path, body, refresh = true) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!response.ok) {
    if (response.status === 409 && refresh && path.startsWith(`/api/drafts/${current.value}/`)) open(current.value)
    const detail = await response.json().catch(() => ({}))
    const failure = new Error(response.status === 409 ? 'Черновик изменился. Данные обновлены, повторите действие' : typeof detail.detail === 'string' ? detail.detail : 'Не удалось сохранить действие')
    failure.status = response.status
    throw failure
  }
  return response.json()
}

function selectFiles(event) {
  const files = [...event.target.files]
  event.target.value = ''
  if (!files.length) return
  error.value = attachments.add(files)
}

function dropFiles(event) {
  if (event.dataTransfer?.files?.length) error.value = attachments.add([...event.dataTransfer.files])
}

function chooseFiles() {
  attachmentMenu.value = false
  fileInput.value?.click()
}

function createDraft() {
  if (creating) return
  const startedNavigation = navigation
  creating = request('/api/drafts', {}).then(response => {
    const pending = queue('')
    queues.delete('')
    queues.set(response.id, pending)
    if (deferred.has('')) {
      deferred.set(response.id, deferred.get(''))
      deferred.delete('')
      attachments.move('', response.id, attachmentFiles.value)
    }
    for (const message of optimistic.values()) if (message.draftId === '') message.draftId = response.id
    pending.version = response.version
    pending.ready = true
    pending.state = { turns: {}, active_turn_id: null, messages: [] }
    updateChat({ id: response.id, title: 'Новая витрина', phase: 'sources', version: response.version, active_turn_id: null, last_response_id: null })
    if (navigation === startedNavigation) open(response.id)
    else background(response.id)
    pending.ready = true
    pending.paused = false
    pending.error = ''
    persistQueue()
    pump(response.id)
  }).catch(failure => {
    queue('').paused = true
    queue('').error = failure.message
    error.value = failure.message
    optimistic.delete(queue('').items[0]?.id)
    failDeferred('')
    persistQueue()
  }).finally(() => { creating = null })
}

function send() {
  const text = draft.value.trim()
  const files = attachmentFiles.value
  const attachmentIds = files.map(file => file.id)
  if ((!text && !attachmentIds.length) || openingConversation.value || attachmentPending.value || steering.has(current.value) || deferred.has(current.value)) return
  const id = current.value
  const entry = queue(id)
  if (entry.items.length && !entry.paused && !state.value?.active_turn_id) {
    deferred.set(id, { event: display(id, entry.items[0].id, text, files), text, files })
    return
  }
  if (id && activeTurn.value) {
    steer(id, activeTurn.value, text, files)
    return
  }
  const event = display(id, '', text, files)
  entry.items.push({ id: event, text, attachments: files.map(file => ({ id: file.id, name: file.name, size: file.size, extension: file.extension, truncated: file.truncated, preview: file.preview })), status: 'queued', after: entry.items.at(-1)?.id || entry.state?.active_turn_id || '' })
  attachments.consume(id, attachmentIds)
  persistQueue()
  error.value = ''
  if (id) pump(id)
  else createDraft()
}

function display(id, turn, text, files) {
  const event = crypto.randomUUID()
  attachmentMenu.value = false
  optimistic.set(event, { id: event, draftId: id, steerTurn: turn, role: 'user', text, status: 'pending', attachments: files.map(file => ({ id: file.id, name: file.name, size: file.size, extension: file.extension, truncated: file.truncated, preview: file.preview })) })
  draft.value = ''
  composerExpanded.value = false
  nextTick(sizeComposer)
  scroll()
  error.value = ''
  return event
}

function failDeferred(id) {
  const item = deferred.get(id)
  if (!item) return
  deferred.delete(id)
  optimistic.delete(item.event)
  if (current.value === id && !draft.value) draft.value = item.text
}

function flushDeferred(id) {
  const item = deferred.get(id)
  const entry = queue(id)
  if (!item || steering.has(id) || !entry.ready || (entry.items.length && !entry.state?.active_turn_id)) return
  deferred.delete(id)
  steer(id, entry.state?.active_turn_id || '', item.text, item.files, item.event)
}

async function steer(id, turn, text, files, event = display(id, turn, text, files)) {
  const ids = files.map(file => file.id)
  steering.set(id, event)
  beginRequest(id)
  try {
    const body = { event_id: event, expected_version: queue(id).version, text, steer_turn_id: turn }
    if (ids.length) body.attachment_ids = ids
    let receipt
    try { receipt = await request(`/api/drafts/${id}/messages`, body, false) }
    catch (failure) {
      if (failure.status && failure.status !== 409) throw failure
      const response = await fetch(`/api/drafts/${id}`)
      if (!response.ok) throw failure
      const latest = await response.json()
      if (current.value === id) update({ type: 'snapshot', version: latest.version, data: { state: latest.state } })
      if (latest.state.messages.some(message => message.id === event && message.role === 'user')) receipt = { version: latest.version }
      else {
        body.expected_version = latest.version
        body.steer_turn_id = latest.state.active_turn_id || ''
        receipt = await request(`/api/drafts/${id}/messages`, body, false)
      }
    }
    attachments.consume(id, ids)
    acceptRequest(id, receipt)
    if (current.value === id) {
      waiting.value = event
      waitingVersion.value = receipt.version
      if (!state.value?.turns?.[event]) acceptedTurn.value = event
    }
  } catch (failure) {
    optimistic.delete(event)
    pendingRequests.delete(id)
    if (current.value === id) {
      if (!draft.value) draft.value = text
      error.value = failure.message
    }
  } finally {
    steering.delete(id)
    flushDeferred(id)
  }
}

async function retry(message) {
  if (locked.value) return
  const draftId = current.value
  sending.value = true
  waiting.value = message.id
  error.value = ''
  beginRequest(draftId)
  try {
    const receipt = message.retry_reply
      ? await request(`/api/drafts/${draftId}/turns/${encodeURIComponent(message.id)}/retry-reply`, { event_id: crypto.randomUUID(), expected_version: version.value })
      : await request(`/api/drafts/${draftId}/messages`, { event_id: message.id, expected_version: version.value, text: message.text, ...(message.attachments?.length ? { attachment_ids: message.attachments.map(file => file.id) } : {}) })
    acceptRequest(draftId, receipt)
    if (current.value !== draftId) return
    if (message.retry_reply) {
      waitingVersion.value = receipt.version
      if (version.value >= waitingVersion.value && !waiting.value) waitingVersion.value = 0
    }
  } catch (failure) {
    pendingRequests.delete(draftId)
    if (current.value === draftId) {
      waiting.value = ''
      error.value = failure.message
    }
  } finally {
    sending.value = false
    pump(draftId)
  }
}

async function command(proposal) {
  if (!current.value || choicesLocked.value) return
  const draftId = current.value
  sending.value = true
  error.value = ''
  beginRequest(draftId)
  try {
    const id = crypto.randomUUID()
    const receipt = await request(`/api/drafts/${draftId}/commands`, { event_id: id, expected_version: version.value, proposal })
    acceptRequest(draftId, receipt)
    if (current.value !== draftId) return
    if (!state.value?.turns?.[id]) acceptedTurn.value = id
    waitingVersion.value = receipt.version
    if (version.value >= waitingVersion.value && !waiting.value) waitingVersion.value = 0
  } catch (failure) {
    pendingRequests.delete(draftId)
    if (current.value === draftId) error.value = failure.message
  } finally {
    sending.value = false
    pump(draftId)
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
  restoreQueues()
  document.addEventListener('visibilitychange', markViewed)
  window.addEventListener('resize', sizeComposer)
  try {
    const response = await fetch('/api/drafts')
    if (!response.ok) throw new Error('Список диалогов недоступен')
    conversations.value = await response.json()
    conversations.value.forEach(chat => initializeReadState(chat, true))
    const saved = localStorage.getItem('mart-active')
    open(conversations.value.some(chat => chat.id === saved) ? saved : conversations.value[0]?.id || '')
    for (const id of queues.keys()) background(id)
    if (queue('').items.length && !queue('').paused) createDraft()
    draftsStream = new EventSource('/api/drafts/events')
    draftsStream.onmessage = message => {
      try {
        JSON.parse(message.data).forEach(chat => updateChat(chat))
        markViewed()
      } catch { /* Снимок активного диалога остаётся доступен. */ }
    }
  } catch (failure) {
    error.value = failure.message
  }
})

onBeforeUnmount(() => {
  attachments.dispose()
  document.removeEventListener('visibilitychange', markViewed)
  window.removeEventListener('resize', sizeComposer)
  stream?.close()
  draftsStream?.close()
  for (const entry of queues.values()) entry.stream?.close()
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
            <span v-if="conversationStatus(chat)" class="conversation-indicator" :class="`conversation-indicator--${conversationStatus(chat)}`" data-testid="conversation-indicator" :data-status="conversationStatus(chat)" :aria-label="conversationStatus(chat) === 'loading' ? 'Ответ готовится' : 'Новый ответ'" :title="conversationStatus(chat) === 'loading' ? 'Ответ готовится' : 'Новый ответ'" role="img"></span>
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

      <div class="chat-viewport">
        <Transition name="chat-switch" @before-leave="element => element.inert = true" @before-enter="element => element.inert = false" @after-enter="scroll">
          <div :key="current" class="chat-stage" :class="{ 'chat-stage--empty': !openingConversation && !hasContent }" :aria-busy="openingConversation">
            <div v-if="openingConversation" class="chat-opening" role="status" aria-label="Загружаем диалог"><span aria-hidden="true" class="chat-opening-spinner"></span></div>
            <div v-else-if="!hasContent" class="welcome"><h1>Опишите задачу и источники витрины</h1></div>
            <div v-else ref="transcript" class="message-list" role="log" aria-label="Переписка" aria-live="polite">
              <div class="message-column">
                <article v-for="message in messages" :key="message.id" class="message" :class="`message--${message.role}`" :data-testid="`${message.role}-message`">
                  <div v-if="message.role === 'user'" class="user-bubble" :class="{ 'user-bubble--files': message.attachments?.length && !message.text }"><div v-if="message.attachments?.length" class="attachment-list attachment-list--sent"><AttachmentCard v-for="file in message.attachments" :key="file.id" :file="file" /></div><span v-if="message.text">{{ message.text }}</span><button v-if="message.status === 'error' && (!message.retry_reply || (clarification?.turn === message.id && lastUser?.id === message.id))" type="button" class="retry-button" :disabled="locked" @click="retry(message)">{{ message.retry_reply ? 'Повторить генерацию' : 'Повторить разбор' }}</button></div>
                  <div v-else class="assistant-turn">
                    <div class="assistant-message">{{ message.text }}</div>
                    <section v-if="currentQuestion(message) && keyTable" class="question-panel" aria-label="Выбор ключа">
                      <p class="question-help">Выберите поле таблицы {{ keyTable }}. Для составного ключа введите поля через запятую.</p>
                      <div class="question-options" role="group" aria-label="Возможные ключи"><button v-for="(name, index) in keyOptions" :key="name" type="button" class="question-option" :data-testid="index === 0 ? 'key-suggestion' : undefined" :disabled="choicesLocked" @click="saveKey(name)"><span>{{ name }}</span><span aria-hidden="true">›</span></button></div>
                      <div class="question-custom"><input v-model="key" aria-label="Поля ключа" placeholder="Другой ответ"><button type="button" class="question-submit" :disabled="choicesLocked || !key.trim()" @click="saveKey(key)">Отправить</button></div>
                    </section>
                    <section v-if="currentQuestion(message) && subscriptionTable" class="question-panel" aria-label="Выбор подписки">
                      <p class="question-help">Варианты для {{ subscriptionTable }} — предположения. Проверьте название перед выбором.</p>
                      <div class="question-options" role="group" aria-label="Возможные названия подписки"><button v-for="name in subscriptionOptions" :key="name" type="button" class="question-option" :disabled="choicesLocked" @click="saveSubscription(name)"><span>{{ name }}</span><span aria-hidden="true">›</span></button></div>
                      <div class="question-custom"><input v-model="subscription" aria-label="Название подписки" placeholder="Другой ответ"><button type="button" class="question-submit" data-testid="subscription-save" :disabled="choicesLocked || !subscription.trim()" @click="saveSubscription(subscription)">Отправить</button></div>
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
                      <button v-if="currentQuestion(message) && !state.confirmed && requires('CONFIRM_SOURCES')" type="button" class="choice-option" :disabled="choicesLocked" @click="command({ intent: 'confirm_sources' })">Подтвердить источники</button>
                    </section>
                  </div>
                  <div v-if="message.role === 'user' && (message.status === 'interrupted' || state?.turns?.[message.id]?.status === 'interrupted')" class="cancellation-status" data-testid="interrupted-turn">
                    <span>Ответ прерван</span>
                    <span v-for="item in cancellationActions(message)" :key="item.id" data-testid="cancel-outcome">{{ cancellationLabel(item) }}</span>
                  </div>
                  <p v-if="message.role === 'assistant' && message.status === 'interrupted' && state?.turns?.[message.turn]?.status !== 'steered'" class="cancellation-status">Ответ прерван</p>
                  <section v-if="message.role === 'user' && !steered(message) && actions(message).length" class="progress-section" :aria-label="action(message)">
                    <button type="button" class="disclosure-toggle progress-toggle" data-testid="progress-toggle" :aria-expanded="Boolean(progressOpen[message.id])" :aria-controls="`progress-${message.id}`" @click="progressOpen[message.id] = !progressOpen[message.id]"><span>{{ action(message) }}</span><span class="disclosure-chevron" aria-hidden="true"></span></button>
                    <ol :id="`progress-${message.id}`" class="progress-steps" data-testid="progress-body" :hidden="!progressOpen[message.id]"><li v-for="(item, index) in actions(message)" :key="index">{{ item.text }}</li></ol>
                  </section>
                </article>
                <section v-if="state?.profile" class="result-card">
                  <h2>Отчёт профилирования</h2><p>{{ state.profile.summary }}</p>
                  <button v-if="!state.profile_accepted" type="button" class="choice-option" :disabled="choicesLocked" @click="command({ intent: 'continue_profile', artifact_id: state.profile.id })">Продолжить</button>
                </section>
                <section v-if="state?.prototype" class="result-card">
                  <h2>Алгоритм</h2><p>{{ state.prototype.algorithm }}</p>
                  <div v-if="!state.algorithm_accepted" class="choice-list">
                    <button type="button" class="choice-option" :disabled="choicesLocked" @click="command({ intent: 'accept_algorithm', artifact_id: state.prototype.id })">Принять алгоритм</button>
                    <input v-model="revision" aria-label="Правка алгоритма" placeholder="Опишите правку">
                    <button type="button" class="choice-option" :disabled="choicesLocked || !revision.trim()" @click="command({ intent: 'revise_algorithm', artifact_id: state.prototype.id, revision }); revision = ''">Исправить</button>
                  </div>
                </section>
                <section v-if="state?.phase === 'assembly' && !state.target" class="result-card">
                  <h2>Имя целевой таблицы</h2>
                  <input v-model="target" aria-label="Имя целевой таблицы" placeholder="Например, mart_orders">
                  <button type="button" class="choice-option" :disabled="choicesLocked || !target.trim()" @click="command({ target }); target = ''">Сохранить имя</button>
                </section>
                <section v-if="state?.result" class="result-card"><h2>Витрина готова</h2><p>{{ state.result.summary }}: {{ state.result.target }}</p></section>
              </div>
            </div>
            <div class="composer-area">
              <p v-if="error" class="error-message" role="alert">{{ error }}</p>
              <p v-if="stoppingCurrent" class="cancellation-status" role="status">Останавливаем…</p>
              <section v-if="queuedItems.length" class="message-queue" aria-label="Очередь сообщений" data-testid="message-queue">
                <div class="queue-heading"><strong>В очереди · {{ queuedItems.length }}</strong><button v-if="queuePaused" type="button" @click="resumeQueue">Продолжить очередь</button></div>
                <p v-if="queueError" class="queue-error" role="alert">{{ queueError }}</p>
                <div v-for="(item, index) in queuedItems" :key="item.id" class="queue-item" data-testid="queued-message">
                  <template v-if="editing === item.id"><textarea v-model="editText" aria-label="Изменить сообщение"></textarea><button type="button" @click="saveEdit(item)">Сохранить</button><button type="button" @click="cancelEdit">Отмена</button></template>
                  <template v-else>
                    <div class="queue-body"><span>{{ item.text || 'Сообщение с файлами' }}</span><small v-if="item.attachments.length">{{ item.attachments.map(file => file.name).join(', ') }}</small></div>
                    <div class="queue-actions">
                      <button type="button" :aria-label="`Изменить сообщение ${index + 1}`" title="Изменить" @click="editing = item.id; editText = item.text">✎</button>
                      <button v-if="index > 0" type="button" :aria-label="`Отправить следующим сообщение ${index + 1}`" title="Отправить следующим" @click="prioritizeQueued(item)">Следующим</button>
                      <button v-if="index > 0" type="button" :aria-label="`Раньше сообщение ${index + 1}`" title="Раньше" @click="moveQueued(item, -1)">↑</button>
                      <button v-if="index < queuedItems.length - 1" type="button" :aria-label="`Позже сообщение ${index + 1}`" title="Позже" @click="moveQueued(item, 1)">↓</button>
                      <button type="button" :aria-label="`Удалить сообщение ${index + 1}`" title="Удалить" @click="removeQueued(item)">×</button>
                    </div>
                  </template>
                </div>
              </section>
              <form class="composer" :class="{ 'composer--expanded': composerExpanded }" @submit.prevent="send" @drop.prevent="dropFiles" @dragover.prevent @keydown.esc="attachmentMenu = false">
                <div v-if="attachmentFiles.length" class="attachment-list attachment-list--composer"><AttachmentCard v-for="file in attachmentFiles" :key="file.key" :file="file" :removable="!sending" draft @remove="attachments.remove(file)" /></div>
                <div class="composer-row" :class="{ 'composer-row--multiline': composerMultiline }">
                  <input ref="fileInput" class="attachment-input" type="file" :accept="FILE_ACCEPT" multiple data-testid="attachment-input" @change="selectFiles">
                  <button type="button" class="attach-button" aria-label="Прикрепить файлы" :aria-expanded="attachmentMenu" aria-controls="attachment-menu" title="Прикрепить файлы (до 10 МиБ каждый)" data-testid="attach" :disabled="openingConversation || sending || attachmentFiles.length >= MAX_FILES" @click="attachmentMenu = !attachmentMenu">＋</button>
                  <textarea ref="composerField" v-model="draft" aria-label="Сообщение" placeholder="Опишите задачу или ответьте на вопрос" rows="1" @input="sizeComposer" @keydown.enter.exact.prevent="send"></textarea>
                  <div class="composer-actions">
                    <button v-if="composerOverflow || composerExpanded" class="composer-expand" type="button" :aria-label="composerExpanded ? 'Свернуть поле ввода' : 'Развернуть поле ввода'" :aria-expanded="composerExpanded" @click="toggleComposer"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path v-if="composerExpanded" d="M4 10h6V4M20 14h-6v6M10 10 4 4M14 14l6 6"/><path v-else d="M10 4H4v6M14 20h6v-6M4 10l6-6M20 14l-6 6"/></svg></button>
                    <button v-if="activeTurn && !draft.trim() && !attachmentFiles.length" class="send-button stop-button" type="button" data-testid="stop" :aria-label="stoppingCurrent ? 'Останавливаем…' : 'Остановить'" :title="stoppingCurrent ? 'Останавливаем…' : 'Остановить'" :disabled="stoppingCurrent" @click="stop"><span aria-hidden="true" class="stop-symbol"></span></button>
                    <button v-if="!activeTurn || draft.trim() || attachmentFiles.length" class="send-button" type="submit" data-testid="send" aria-label="Отправить сообщение" :disabled="(!draft.trim() && !attachmentFiles.length) || attachmentPending || openingConversation || steering.has(current) || deferred.has(current)">↑</button>
                  </div>
                </div>
              </form>
              <div v-if="attachmentMenu" id="attachment-menu" class="attachment-menu" data-testid="attachment-menu"><button type="button" class="attachment-menu-item" @click="chooseFiles"><span class="attachment-menu-icon" aria-hidden="true">♧</span><span>Добавить файлы</span><small>Загрузить с компьютера</small></button><p>До {{ MAX_FILES }} файлов по 10 МиБ каждый</p></div>
              <p class="composer-caption">Сведения проверяются перед запуском каждого этапа</p>
            </div>
          </div>
        </Transition>
      </div>
    </main>
  </div>
</template>
