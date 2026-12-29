<script setup>
import { computed } from 'vue'
import { fileSize } from './attachments.js'

const props = defineProps({ file: { type: Object, required: true }, removable: Boolean })
defineEmits(['remove'])
const busy = computed(() => ['queued', 'uploading', 'reading'].includes(props.file.status))
const subtitle = computed(() => {
  const file = props.file
  if (file.status === 'queued') return 'В очереди'
  if (file.status === 'uploading') return `Загрузка ${file.progress}%`
  if (file.status === 'reading') return 'Читаем файл…'
  if (file.status === 'error') return file.error
  return `${fileSize(file.size)}${file.truncated ? ' · Прочитано частично' : ''}`
})
</script>

<template>
  <div class="attachment-card" :class="{ 'attachment-card--error': file.status === 'error' }" data-testid="attachment-card" :aria-busy="busy" :title="file.name">
    <span class="attachment-icon" :class="`attachment-icon--${file.extension?.slice(1)}`" aria-hidden="true">{{ file.extension?.slice(1).toUpperCase() }}</span>
    <div class="attachment-info">
      <span class="attachment-name">{{ file.name }}</span>
      <span class="attachment-details" :title="subtitle" aria-live="polite">{{ subtitle }}</span>
      <div v-if="busy" class="attachment-progress" :class="{ 'attachment-progress--reading': file.status !== 'uploading' }" role="progressbar" aria-label="Загрузка файла" :aria-valuenow="file.status === 'uploading' ? file.progress : undefined"><span :style="file.status === 'uploading' ? { width: `${file.progress}%` } : {}"></span></div>
    </div>
    <button v-if="removable" type="button" class="attachment-remove" :aria-label="`Удалить ${file.name}`" @click="$emit('remove')">×</button>
  </div>
</template>
