<template>
  <div
    class="level-card"
    :class="[`level-card--${level.status}`, { 'level-card--clickable': level.status !== 'locked' }]"
    @click="handleClick"
  >
    <div class="level-card__order">
      <span class="level-card__number">{{ level.order }}</span>
    </div>

    <div class="level-card__content">
      <h3 class="level-card__title">{{ level.title }}</h3>
      <p class="level-card__desc">{{ level.label }} · {{ level.category }}</p>
      <div class="level-card__footer">
        <el-tag :type="statusTagType" size="small" effect="dark" class="level-card__status">
          {{ statusLabel }}
        </el-tag>
        <span v-if="level.status === 'completed' && progress" class="level-card__score">
          {{ progress.score }}/{{ progress.maxScore }}
        </span>
      </div>
    </div>

    <el-icon v-if="level.status === 'locked'" class="level-card__lock">
      <Lock />
    </el-icon>
    <el-icon v-else-if="level.status === 'completed'" class="level-card__check">
      <Check />
    </el-icon>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Lock, Check } from '@element-plus/icons-vue'

const props = defineProps<{
  level: Level
  progress?: LevelProgress
}>()

const emit = defineEmits<{
  click: [level: Level]
}>()

const statusTagType = computed(() => {
  switch (props.level.status) {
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
  switch (props.level.status) {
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
  if (props.level.status !== 'locked') {
    emit('click', props.level)
  }
}
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.level-card {
  display: flex;
  align-items: center;
  gap: $spacing-md;
  padding: $spacing-lg;
  background: $color-bg-card;
  border: 1px solid $color-border;
  border-radius: $radius-md;
  transition: all 0.25s ease;
  position: relative;

  &--clickable {
    cursor: pointer;

    &:hover {
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.1);
      transform: translateY(-2px);
    }
  }

  &--locked {
    opacity: 0.6;
    cursor: not-allowed;
  }

  &--completed {
    border-left: 3px solid $color-success;
  }

  &--active {
    border-left: 3px solid $color-primary;
  }

  &__order {
    @include flex-center;
    width: 48px;
    height: 48px;
    border-radius: 50%;
    flex-shrink: 0;
    font-weight: 600;
    font-size: 18px;

    .level-card--completed & {
      background: rgba($color-success, 0.15);
      color: $color-success;
    }

    .level-card--active & {
      background: rgba($color-primary, 0.15);
      color: $color-primary;
    }

    .level-card--locked & {
      background: rgba($color-text-secondary, 0.1);
      color: $color-text-secondary;
    }
  }

  &__number {
    line-height: 1;
  }

  &__content {
    flex: 1;
    min-width: 0;
  }

  &__title {
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
    margin: 0 0 $spacing-xs;
  }

  &__desc {
    font-size: 13px;
    color: $color-text-secondary;
    margin: 0 0 $spacing-sm;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  &__footer {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
  }

  &__score {
    font-size: 13px;
    font-weight: 600;
    color: $color-success;
  }

  &__lock,
  &__check {
    font-size: 20px;
    flex-shrink: 0;
  }

  &__check {
    color: $color-success;
  }

  &__lock {
    color: $color-text-placeholder;
  }
}
</style>
