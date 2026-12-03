<template>
  <el-dialog
    :model-value="visible"
    :title="title"
    width="420px"
    @update:model-value="(val: boolean) => emit('update:visible', val)"
    @close="emit('cancel')"
  >
    <p class="confirm-dialog__message">{{ message }}</p>
    <template #footer>
      <el-button @click="handleCancel">{{ cancelText }}</el-button>
      <el-button type="primary" @click="handleConfirm">{{ confirmText }}</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
defineProps<{
  visible: boolean
  title: string
  message: string
  confirmText?: string
  cancelText?: string
}>()

const emit = defineEmits<{
  confirm: []
  cancel: []
  'update:visible': [value: boolean]
}>()

function handleConfirm() {
  emit('confirm')
  emit('update:visible', false)
}

function handleCancel() {
  emit('cancel')
  emit('update:visible', false)
}
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.confirm-dialog__message {
  font-size: 14px;
  color: $color-text-primary;
  line-height: 1.6;
  margin: 0;
}
</style>
