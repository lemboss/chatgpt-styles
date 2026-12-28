import { describe, expect, it } from 'vitest'
import { animate, effect, parts, reply } from './chat.js'

describe('Заранее заданные ответы', () => {
  it('повторяет фразы по кругу', () => {
    expect(reply(4)).toBe(reply(0))
  })

  it('выбирает эффект по заданному случайному числу', () => {
    expect(effect(() => 0.9)).toBe('fragment')
  })

  it('делит ответ на пары слов для появления фрагментами', () => {
    expect(parts('Один два три четыре', 'fragment')).toEqual(['Один два ', 'три четыре'])
  })

  it('останавливает выдачу фрагментов после отмены', () => {
    const tasks = []
    const received = []
    const cancel = animate('Привет', 'letter', part => received.push(part), () => {}, task => {
      tasks.push(task)
      return tasks.length
    }, () => {})
    cancel()
    tasks[0]()
    expect(received).toEqual([])
  })

})
