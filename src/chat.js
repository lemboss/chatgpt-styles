const replies = Object.freeze([
  'Понял вас. Давайте разберём это шаг за шагом.',
  'Хорошая мысль. Могу помочь уточнить детали.',
  'Вот простой вариант: начните с самого важного и двигайтесь дальше.',
  'Интересный вопрос. Попробуем посмотреть на него с другой стороны.',
])

const effects = Object.freeze(['letter', 'word', 'fragment'])
const delays = Object.freeze({ letter: 34, word: 145, fragment: 260 })

export function reply(index) {
  return replies[index % replies.length]
}

export function title(text) {
  const value = text.trim().replace(/\s+/g, ' ')
  return value.length > 30 ? `${value.slice(0, 30).trimEnd()}…` : value
}

export function effect(random = Math.random) {
  return effects[Math.min(effects.length - 1, Math.floor(random() * effects.length))]
}

export function parts(text, mode) {
  if (mode === 'letter') return Array.from(text)
  const words = text.match(/\S+\s*/g) ?? []
  if (mode === 'word') return words
  const chunks = []
  for (let index = 0; index < words.length; index += 2) {
    chunks.push(words.slice(index, index + 2).join(''))
  }
  return chunks
}

export function animate(text, mode, emit, done, schedule = setTimeout, clear = clearTimeout) {
  const chunks = parts(text, mode)
  let index = 0
  let stopped = false
  let timer
  function next() {
    if (stopped) return
    emit(chunks[index])
    index += 1
    if (index < chunks.length) timer = schedule(next, delays[mode])
    else done()
  }
  timer = schedule(next, delays[mode])
  return () => {
    stopped = true
    clear(timer)
  }
}
