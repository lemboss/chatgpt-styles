<script setup>
import { computed } from 'vue'

const props = defineProps({ file: { type: Object, required: true }, removable: Boolean, draft: Boolean })
defineEmits(['remove'])
const busy = computed(() => ['queued', 'uploading', 'reading'].includes(props.file.status))
const sheet = computed(() => ['.csv', '.tsv', '.xlsx'].includes(props.file.extension))
const label = computed(() => props.file.extension === '.pdf' ? 'PDF' : sheet.value ? 'Таблица' : 'Документ')
const status = computed(() => props.file.status === 'error' ? props.file.error : props.file.status === 'reading' ? 'Читаем файл…' : props.file.status === 'queued' ? 'В очереди' : `Загрузка ${props.file.progress}%`)
</script>

<template>
  <div class="attachment-card" :class="{ 'attachment-card--draft': draft, 'attachment-card--sent': !draft, 'attachment-card--table': !draft && sheet && file.preview, 'attachment-card--error': file.status === 'error' }" data-testid="attachment-card" :aria-busy="busy" :title="file.name">
    <template v-if="draft">
      <div class="attachment-tile-preview" :class="{ 'attachment-tile-preview--busy': busy }" role="img" :aria-label="busy ? status : label">
        <div v-if="file.preview" class="attachment-tile-table"><span v-for="(column, index) in file.preview.columns" :key="index">{{ column }}</span><span v-for="(row, index) in file.preview.rows" :key="index">{{ row.join('  ') }}</span></div>
        <svg v-else-if="!busy" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M7 3.5h7l4 4V20a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z"/><path d="M14 3.5V8h4"/></svg>
      </div>
      <div class="attachment-tile-name"><span class="attachment-file-mark" :class="{ 'attachment-file-mark--sheet': sheet }" aria-hidden="true">{{ sheet ? '▦' : '▤' }}</span><span class="attachment-name">{{ file.name }}</span></div>
      <button v-if="removable" type="button" class="attachment-remove" :aria-label="`Удалить ${file.name}`" @click="$emit('remove')">×</button>
      <span v-if="busy || file.status === 'error'" class="attachment-status" role="status">{{ status }}</span>
    </template>
    <template v-else-if="sheet && file.preview">
      <div class="attachment-table-title">{{ file.preview.title }}</div>
      <table><thead><tr><th></th><th v-for="(column, index) in file.preview.columns" :key="index">{{ column }}</th></tr></thead><tbody><tr v-for="(row, index) in file.preview.rows" :key="index"><td>{{ index + 1 }}</td><td v-for="(cell, column) in row" :key="column">{{ cell }}</td></tr></tbody></table>
    </template>
    <template v-else>
      <span class="attachment-sent-icon" aria-hidden="true">{{ sheet ? '▦' : '▤' }}</span>
      <span class="attachment-sent-text"><span class="attachment-name">{{ file.name }}</span><span class="attachment-details">{{ label }}{{ file.truncated ? ' · Прочитано частично' : '' }}</span></span>
    </template>
  </div>
</template>
