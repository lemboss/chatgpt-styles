import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import App from './App.vue'

describe('Локальный чат', () => {
  it('показывает отправленное сообщение', async () => {
    const view = mount(App)
    await view.get('textarea').setValue('Привет')
    await view.get('form').trigger('submit')
    const message = view.get('[data-testid="user-message"]').text()
    view.unmount()
    expect(message).toBe('Привет')
  })

  it('очищает переписку при создании нового чата', async () => {
    const view = mount(App)
    await view.get('textarea').setValue('Тест')
    await view.get('form').trigger('submit')
    await view.get('[data-testid="new-chat"]').trigger('click')
    const count = view.findAll('[data-testid="user-message"]').length
    view.unmount()
    expect(count).toBe(0)
  })

  it('переключает светлую тему на тёмную', async () => {
    localStorage.setItem('chat-theme', 'light')
    const view = mount(App)
    await view.get('[data-testid="theme-toggle"]').trigger('click')
    const theme = view.get('[data-testid="app-shell"]').attributes('data-theme')
    view.unmount()
    expect(theme).toBe('dark')
  })

  it('передаёт экранному диктору цельный текст ответа', async () => {
    const view = mount(App)
    await view.get('textarea').setValue('Вопрос')
    await view.get('form').trigger('submit')
    const label = view.get('[data-testid="assistant-message"] .assistant-message').attributes('aria-label')
    view.unmount()
    expect(label).toBe('Понял вас. Давайте разберём это шаг за шагом.')
  })

  it('показывает варианты продолжения после ответа', async () => {
    vi.useFakeTimers()
    const view = mount(App)
    await view.get('textarea').setValue('Вопрос')
    await view.get('form').trigger('submit')
    await vi.runAllTimersAsync()
    await nextTick()
    const labels = view.findAll('.choice-option').map(option => option.text())
    view.unmount()
    vi.useRealTimers()
    expect(labels).toEqual(['Расскажи подробнее', 'Приведи пример', 'Другой вариант'])
  })

  it('отправляет выбранный вариант как новое сообщение', async () => {
    vi.useFakeTimers()
    const view = mount(App)
    await view.get('textarea').setValue('Вопрос')
    await view.get('form').trigger('submit')
    await vi.runAllTimersAsync()
    await nextTick()
    await view.get('.choice-option').trigger('click')
    const message = view.findAll('[data-testid="user-message"]').at(-1).text()
    view.unmount()
    vi.useRealTimers()
    expect(message).toBe('Расскажи подробнее')
  })

  it('отмечает выбранный вариант', async () => {
    vi.useFakeTimers()
    const view = mount(App)
    await view.get('textarea').setValue('Вопрос')
    await view.get('form').trigger('submit')
    await vi.runAllTimersAsync()
    await nextTick()
    await view.get('.choice-option').trigger('click')
    const label = view.get('.choice-option--selected').text()
    view.unmount()
    vi.useRealTimers()
    expect(label).toBe('Расскажи подробнее')
  })
})
