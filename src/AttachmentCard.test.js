import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import AttachmentCard from './AttachmentCard.vue'

it('показывает документ плиткой до отправки', () => {
  const view = mount(AttachmentCard, { props: { file: { name: 'one.txt', extension: '.txt', size: 37, status: 'ready' }, removable: true, draft: true } })
  expect(view.find('.attachment-card--draft').exists()).toBe(true)
})

it('показывает отправленный документ горизонтальной карточкой', () => {
  const view = mount(AttachmentCard, { props: { file: { name: 'one.txt', extension: '.txt', size: 37 }, removable: false } })
  expect(view.text()).toContain('Документ')
})

it('показывает предпросмотр отправленной таблицы', () => {
  const view = mount(AttachmentCard, { props: { file: { name: 'table.csv', extension: '.csv', size: 21, preview: { title: 'Table', columns: ['field', 'value'], rows: [['alpha', '1']] } } } })
  expect(view.find('table').text()).toContain('alpha')
})
