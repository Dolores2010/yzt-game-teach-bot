<script setup lang="ts">
import { computed } from 'vue'
import type { Component } from 'vue'

const props = withDefaults(
  defineProps<{
    title: string
    value: number | string
    icon: Component
    color?: string
  }>(),
  {
    color: '',
  },
)

const iconColor = computed(() => props.color || 'var(--color-primary)')
</script>

<template>
  <div class="stat-card">
    <div class="stat-card__icon" :style="{ backgroundColor: iconColor }">
      <el-icon :size="24">
        <component :is="icon" />
      </el-icon>
    </div>
    <div class="stat-card__content">
      <div class="stat-card__value">{{ value }}</div>
      <div class="stat-card__title">{{ title }}</div>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.stat-card {
  @include card-style;

  display: flex;
  align-items: center;
  gap: $spacing-md;

  &__icon {
    @include flex-center;

    width: 48px;
    height: 48px;
    border-radius: 50%;
    color: #fff;
    flex-shrink: 0;
  }

  &__content {
    flex: 1;
    min-width: 0;
  }

  &__value {
    font-size: 28px;
    font-weight: 700;
    color: $color-text-primary;
    line-height: 1.2;
  }

  &__title {
    font-size: 13px;
    color: $color-text-secondary;
    margin-top: $spacing-xs;
  }
}
</style>
