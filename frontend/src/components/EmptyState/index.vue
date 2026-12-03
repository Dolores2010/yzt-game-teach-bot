<template>
  <div class="empty-state">
    <el-icon v-if="icon" class="empty-state__icon" :size="64">
      <component :is="icon" />
    </el-icon>
    <el-empty v-else :description="description" :image-size="120" />
    <p v-if="icon" class="empty-state__text">{{ description }}</p>
  </div>
</template>

<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{
  description?: string
  icon?: Component
}>()
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: $spacing-2xl $spacing-lg;
  min-height: 200px;

  &__icon {
    color: $color-text-placeholder;
    margin-bottom: $spacing-md;
  }

  &__text {
    color: $color-text-secondary;
    font-size: 14px;
    margin: $spacing-sm 0 0;
  }
}
</style>
