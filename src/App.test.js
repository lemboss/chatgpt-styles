import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import App from './App.vue'

describe('Локальный чат', () => {
  it('показывает отправленное сообщение', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('Привет')
    await view.get('form').trigger('submit')
    const message = view.get('[data-testid="user-message"]').text()
    view.unmount()
    expect(message).toBe('Привет')
  })

  it('очищает переписку при создании нового чата', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('Тест')
    await view.get('form').trigger('submit')
    await view.get('[data-testid="new-chat"]').trigger('click')
    const count = view.findAll('[data-testid="user-message"]').length
    view.unmount()
    expect(count).toBe(0)
  })

  it('переключает светлую тему на тёмную', async () => {
    localStorage.clear()
    localStorage.setItem('chat-theme', 'light')
    const view = mount(App)
    await view.get('[data-testid="theme-toggle"]').trigger('click')
    const theme = view.get('[data-testid="app-shell"]').attributes('data-theme')
    view.unmount()
    expect(theme).toBe('dark')
  })

  it('запускает анимацию при переключении темы', async () => {
    localStorage.clear()
    vi.useFakeTimers()
    const view = mount(App)
    await view.get('[data-testid="theme-toggle"]').trigger('click')
    const changing = view.get('[data-testid="app-shell"]').classes().includes('app-shell--theme-changing')
    vi.runAllTimers()
    view.unmount()
    vi.useRealTimers()
    expect(changing).toBe(true)
  })

  it('завершает анимацию переключения темы', async () => {
    localStorage.clear()
    vi.useFakeTimers()
    const view = mount(App)
    await view.get('[data-testid="theme-toggle"]').trigger('click')
    await vi.runAllTimersAsync()
    await nextTick()
    const changing = view.get('[data-testid="app-shell"]').classes().includes('app-shell--theme-changing')
    view.unmount()
    vi.useRealTimers()
    expect(changing).toBe(false)
  })

  it('передаёт экранному диктору цельный текст ответа', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('Вопрос')
    await view.get('form').trigger('submit')
    const label = view.get('[data-testid="assistant-message"] .assistant-message').attributes('aria-label')
    view.unmount()
    expect(label).toBe('Понял вас. Давайте разберём это шаг за шагом.')
  })

  it('показывает варианты продолжения после ответа', async () => {
    localStorage.clear()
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
    localStorage.clear()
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
    localStorage.clear()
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

  it('добавляет названный диалог в левую панель', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('  План   запуска  ')
    await view.get('form').trigger('submit')
    const item = view.get('[data-testid="conversation-item"]')
    const state = [item.text(), item.attributes('aria-current')]
    view.unmount()
    expect(state).toEqual(['План запуска', 'page'])
  })

  it('хранит прежний диалог после создания нового', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('Первый')
    await view.get('form').trigger('submit')
    await view.get('[data-testid="new-chat"]').trigger('click')
    await view.get('textarea').setValue('Второй')
    await view.get('form').trigger('submit')
    const titles = view.findAll('[data-testid="conversation-item"]').map(item => item.text())
    view.unmount()
    expect(titles).toEqual(['Второй', 'Первый'])
  })

  it('открывает сохранённый диалог из левой панели', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('Первый')
    await view.get('form').trigger('submit')
    await view.get('[data-testid="new-chat"]').trigger('click')
    await view.get('textarea').setValue('Второй')
    await view.get('form').trigger('submit')
    await view.findAll('[data-testid="conversation-item"]').at(1).trigger('click')
    const message = view.get('[data-testid="user-message"]').text()
    view.unmount()
    expect(message).toBe('Первый')
  })

  it('восстанавливает диалог после повторного открытия страницы', async () => {
    localStorage.clear()
    const first = mount(App)
    await first.get('textarea').setValue('Сохранённый вопрос')
    await first.get('form').trigger('submit')
    first.unmount()
    const second = mount(App)
    const message = second.get('[data-testid="user-message"]').text()
    second.unmount()
    expect(message).toBe('Сохранённый вопрос')
  })

  it('сворачивает боковую панель', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('[data-testid="sidebar-collapse"]').trigger('click')
    const collapsed = view.get('[data-testid="app-shell"]').classes().includes('app-shell--collapsed')
    view.unmount()
    expect(collapsed).toBe(true)
  })

  it('открывает боковую панель после сворачивания', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('[data-testid="sidebar-collapse"]').trigger('click')
    await view.get('[data-testid="sidebar-expand"]').trigger('click')
    const collapsed = view.get('[data-testid="app-shell"]').classes().includes('app-shell--collapsed')
    view.unmount()
    expect(collapsed).toBe(false)
  })

  it('пересоздаёт область переписки при открытии другого диалога', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('Первый')
    await view.get('form').trigger('submit')
    await view.get('[data-testid="new-chat"]').trigger('click')
    await view.get('textarea').setValue('Второй')
    await view.get('form').trigger('submit')
    await view.findAll('[data-testid="conversation-item"]').at(1).trigger('click')
    const previous = view.get('[role="log"]').element
    await view.findAll('[data-testid="conversation-item"]').at(0).trigger('click')
    const opened = view.get('[role="log"]').element
    view.unmount()
    expect(opened).not.toBe(previous)
  })

  it('помечает новые сообщения для анимации', async () => {
    localStorage.clear()
    const view = mount(App)
    await view.get('textarea').setValue('Проверка')
    await view.get('form').trigger('submit')
    const count = view.findAll('.message--enter').length
    view.unmount()
    expect(count).toBe(2)
  })
})
