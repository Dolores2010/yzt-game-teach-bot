<template>
  <div
    class="challenge-card"
    :class="[
      `challenge-card--${challenge.status}`,
      { 'challenge-card--clickable': challenge.status !== 'locked' },
    ]"
    @click="handleClick"
  >
    <LockOverlay v-if="!challenge.unlocked" :visible="true" />

    <div class="challenge-card__content">
      <div class="challenge-card__header">
        <h3 class="challenge-card__title">{{ challenge.title }}</h3>
        <el-tag
          :type="difficultyTagType"
          size="small"
          effect="dark"
          class="challenge-card__difficulty"
        >
          {{ difficultyLabel }}
        </el-tag>
      </div>

      <!-- Question preview -->
      <p class="challenge-card__desc">{{ challenge.question.title }}</p>

      <div class="challenge-card__footer">
        <el-tag size="small" :type="questionTypeTag" effect="plain">
          {{ questionTypeLabel }}
        </el-tag>
        <span class="challenge-card__category">{{ challenge.category }}</span>
        <el-tag :type="statusTagType" size="small" class="challenge-card__status">
          {{ statusLabel }}
        </el-tag>
        <span v-if="challenge.score" class="challenge-card__score">{{ challenge.score }}分</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import LockOverlay from './LockOverlay.vue'

const props = defineProps<{
  challenge: Challenge
}>()

const emit = defineEmits<{
  click: [challenge: Challenge]
}>()

const difficultyTagType = computed(() => {
  switch (props.challenge.difficulty) {
    case 'medium':
      return 'warning'
    case 'hard':
      return 'danger'
    case 'extreme':
      return 'primary'
    default:
      return 'info'
  }
})

const difficultyLabel = computed(() => {
  switch (props.challenge.difficulty) {
    case 'medium':
      return '中等'
    case 'hard':
      return '困难'
    case 'extreme':
      return '极限'
    default:
      return '未知'
  }
})

const questionTypeTag = computed(() => {
  switch (props.challenge.question.type) {
    case 'choice':
      return 'primary'
    case 'true-false':
      return 'warning'
    case 'code':
      return 'success'
    default:
      return 'info'
  }
})

const questionTypeLabel = computed(() => {
  switch (props.challenge.question.type) {
    case 'choice':
      return '选择题'
    case 'true-false':
      return '判断题'
    case 'code':
      return '代码题'
    default:
      return '未知'
  }
})

const statusTagType = computed(() => {
  switch (props.challenge.status) {
    case 'completed':
      return 'success'
    case 'active':
      return 'primary'
    case 'locked':
      return 'info'
    default:
      return 'info'
  }
})

const statusLabel = computed(() => {
  switch (props.challenge.status) {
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

function handleClick() {
  if (props.challenge.status !== 'locked' && props.challenge.unlocked) {
    emit('click', props.challenge)
  }
}
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.challenge-card {
  display: flex;
  align-items: flex-start;
  gap: $spacing-md;
  padding: $spacing-lg;
  background: $color-bg-card;
  border: 1px solid $color-border;
  border-radius: $radius-md;
  transition: all 0.25s ease;
  position: relative;
  border-left: 3px solid $color-challenge;

  &--clickable {
    cursor: pointer;

    &:hover {
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.1);
      transform: translateY(-2px);
    }
  }

  &--locked {
    opacity: 0.85;
  }

  &--completed {
    border-left-color: $color-success;
  }

  &__content {
    flex: 1;
    min-width: 0;
  }

  &__header {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    margin-bottom: $spacing-xs;
  }

  &__title {
    font-size: 15px;
    font-weight: 600;
    color: $color-text-primary;
    margin: 0;
  }

  &__desc {
    font-size: 13px;
    color: $color-text-secondary;
    margin: 0 0 $spacing-sm;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    line-height: 1.5;
  }

  &__footer {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    flex-wrap: wrap;
  }

  &__category {
    font-size: 12px;
    color: $color-text-secondary;

    &::before {
      content: '#';
      margin-right: 2px;
      color: $color-text-placeholder;
    }
  }

  &__score {
    margin-left: auto;
    font-size: 12px;
    font-weight: 700;
    color: $color-challenge;
  }

  &__difficulty {
    flex-shrink: 0;

    :deep(.el-tag__content) {
      font-weight: 600;
    }
  }
}
</style>
