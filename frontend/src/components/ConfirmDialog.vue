<template>
  <n-modal
    :show="true"
    preset="card"
    class="confirm-dialog"
    :title="title"
    :closable="false"
    :close-on-esc="false"
    style="width: 360px; max-width: calc(100vw - 40px)"
    @update:show="(v) => { if (!v) $emit('cancel') }"
  >
    <p class="confirm-message">{{ message }}</p>
    <template #footer>
      <div class="actions">
        <n-button quaternary @click="$emit('cancel')">{{ cancelText }}</n-button>
        <n-button type="error" @click="$emit('confirm')">{{ confirmText }}</n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { NButton, NModal }from 'naive-ui'

defineProps({
  title: { type: String, required: true },
  message: { type: String, required: true },
  confirmText: { type: String, default: '确定' },
  cancelText: { type: String, default: '取消' },
})
defineEmits(['confirm', 'cancel'])
</script>

<style scoped>
.confirm-message {
  margin: 0;
  color: var(--muted);
}

.actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
