import { computed, reactive } from 'vue'

export const MAX_FILE_BYTES = 10 * 1024 * 1024
export const MAX_FILES = 5
export const FILE_ACCEPT = '.xlsx,.pdf,.txt,.csv,.tsv,.md,.json,.log,.sql'
const allowed = new Set(FILE_ACCEPT.split(','))

export function fileExtension(name) {
  const dot = name.lastIndexOf('.')
  return dot >= 0 ? name.slice(dot).toLowerCase() : ''
}

export function fileSize(bytes) {
  if (bytes < 1024) return `${bytes} Б`
  if (bytes < 1024 * 1024) return `${Math.ceil(bytes / 1024)} КБ`
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} МБ`
}

export function useAttachments(current) {
  const groups = reactive(new Map())
  const jobs = new Map()
  let disposed = false
  const files = computed(() => groups.get(current.value) || [])
  const pending = computed(() => files.value.some(file => file.status !== 'ready'))

  function rows(scope) {
    if (!groups.has(scope)) groups.set(scope, [])
    return groups.get(scope)
  }

  function pump() {
    if (disposed) return
    while (jobs.size < 2) {
      const item = [...groups.values()].flat().find(file => file.status === 'queued')
      if (!item) return
      upload(item)
    }
  }

  function upload(item) {
    const request = new XMLHttpRequest()
    jobs.set(item.key, request)
    item.status = 'uploading'
    request.open('POST', '/api/attachments')
    request.setRequestHeader('Content-Type', 'application/octet-stream')
    request.setRequestHeader('X-File-Name', encodeURIComponent(item.name))
    request.responseType = 'json'
    request.timeout = 40000
    request.upload.onprogress = event => {
      if (event.lengthComputable && event.total) {
        item.progress = Math.min(100, Math.round(event.loaded / event.total * 100))
        if (item.progress === 100) item.status = 'reading'
      }
    }
    request.upload.onload = () => { item.status = 'reading'; item.progress = 100 }
    function finish(error) {
      jobs.delete(item.key)
      if (error) { item.status = 'error'; item.error = error }
      pump()
    }
    request.onload = () => {
      const response = request.response
      if (request.status >= 200 && request.status < 300 && response?.id) {
        Object.assign(item, response, { status: 'ready', progress: 100, source: null })
        finish()
      } else finish(typeof response?.detail === 'string' ? response.detail : 'Не удалось прочитать файл')
    }
    request.onerror = () => finish('Не удалось загрузить файл')
    request.ontimeout = () => finish('Превышено время загрузки файла')
    request.onabort = () => { jobs.delete(item.key); pump() }
    request.send(item.source)
  }

  function add(selectedFiles) {
    const list = rows(current.value)
    const errors = []
    for (const file of selectedFiles) {
      const extension = fileExtension(file.name)
      if (list.length >= MAX_FILES) { errors.push('Не более пяти файлов в сообщении'); break }
      if (!allowed.has(extension)) { errors.push(`${file.name}: формат не поддерживается`); continue }
      if (!file.size || file.size > MAX_FILE_BYTES) { errors.push(`${file.name}: допустимый размер от 1 байта до 10 МиБ`); continue }
      list.push({ key: crypto.randomUUID(), name: file.name, size: file.size, extension, source: file, status: 'queued', progress: 0 })
    }
    pump()
    return errors.join('. ')
  }

  function remove(item, scope = current.value) {
    const list = groups.get(scope)
    if (!list) return
    const index = list.findIndex(file => file.key === item.key)
    if (index < 0) return
    list.splice(index, 1)
    jobs.get(item.key)?.abort()
    if (item.id) fetch(`/api/attachments/${item.id}`, { method: 'DELETE' }).catch(() => {})
    pump()
  }

  function move(from, to, list) {
    if (!list.length) return
    if (groups.get(from) === list) groups.delete(from)
    groups.set(to, list)
  }

  function consume(scope, ids) {
    const list = groups.get(scope)
    if (!list) return
    for (let index = list.length - 1; index >= 0; index--) {
      if (ids.includes(list[index].id)) list.splice(index, 1)
    }
  }

  function dispose() {
    disposed = true
    for (const request of jobs.values()) request.abort()
    jobs.clear()
  }

  return { files, pending, add, remove, move, consume, dispose }
}
