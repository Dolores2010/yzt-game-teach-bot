<template>
  <div class="level-progress">
    <div class="level-progress__header">
      <span class="level-progress__label">关卡进度</span>
      <span class="level-progress__score" :class="scoreClass">
        {{ progress.score }} / {{ progress.maxScore }}
      </span>
    </div>

    <el-progress
      :percentage="percentage"
      :color="progressColor"
      :stroke-width="12"
      :show-text="false"
    />

    <div class="level-progress__meta">
      <span class="level-progress__status">{{ statusText }}</span>
      <span class="level-progress__attempts">尝试次数: {{ progress.attempts }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  progress: LevelProgress
}>()

const percentage = computed(() => {
  if (props.progress.maxScore === 0) return 0
  return Math.round((props.progress.score / props.progress.maxScore) * 100)
})

const progressColor = computed(() => {
  const pct = percentage.value
  if (pct >= 90) return '#67C23A'
  if (pct >= 70) return '#409EFF'
  return '#E6A23C'
})

const scoreClass = computed(() => {
  const pct = percentage.value
  if (pct >= 90) return 'level-progress__score--green'
  if (pct >= 70) return 'level-progress__score--blue'
  return 'level-progress__score--orange'
})

const statusText = computed(() => {
  switch (props.progress.status) {
    case 'completed':
      return '已完成'
    case 'active':
      return '进行中'
    case 'locked':
      return '未解锁'
    default:
      return '未知'
  }
})
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.level-progress {
  padding: $spacing-md;
  background: $color-bg-card;
  border: 1px solid $color-border;
  border-radius: $radius-md;

  &__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: $spacing-sm;
  }

  &__label {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__score {
    font-size: 14px;
    font-weight: 700;

    &--green {
      color: $color-success;
    }

    &--blue {
      color: $color-primary;
    }

    &--orange {
      color: $color-warning;
    }
  }

  &__meta {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: $spacing-sm;
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__status,
  &__attempts {
    font-size: 12px;
  }
}
</style>
