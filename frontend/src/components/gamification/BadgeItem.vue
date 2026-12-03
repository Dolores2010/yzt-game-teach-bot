<template>
  <el-tooltip :content="badge.description" placement="top">
    <div
      class="badge-item"
      :class="[`badge-item--${badge.category}`, { 'badge-item--locked': !badge.unlocked }]"
    >
      <div class="badge-item__icon">
        <el-icon :size="32">
          <component :is="categoryIcon" />
        </el-icon>
      </div>
      <span class="badge-item__name">{{ badge.name }}</span>
    </div>
  </el-tooltip>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Star, Lightning, Flag, Trophy } from '@element-plus/icons-vue'

const props = defineProps<{
  badge: Badge
}>()

const categoryIcon = computed(() => {
  switch (props.badge.category) {
    case 'level':
      return Star
    case 'challenge':
      return Trophy
    case 'streak':
      return Lightning
    case 'special':
      return Flag
    default:
      return Star
  }
})
</script>

<style scoped lang="scss">
@use 'sass:list';
@use '@/styles/variables' as *;

// 解锁后按徽章类别点亮：同一套浅色底 + 渐变图标，避免全站一片蓝
$badge-accents: (
  level: ($color-badge-level, $color-badge-level-deep),
  challenge: ($color-badge-challenge, $color-badge-challenge-deep),
  streak: ($color-badge-streak, $color-badge-streak-deep),
  special: ($color-badge-special, $color-badge-special-deep),
);

.badge-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: $spacing-xs;
  padding: $spacing-md;
  border-radius: $radius-md;
  background: $color-bg-card;
  border: 1px solid $color-border;
  transition: all 0.25s ease;
  cursor: default;

  &:hover {
    box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
  }

  &--locked {
    filter: grayscale(100%);
    opacity: 0.5;

    &:hover {
      box-shadow: none;
    }
  }

  &__icon {
    @include flex-center;
    width: $badge-size;
    height: $badge-size;
    border-radius: 50%;
    background: rgba($color-primary, 0.1);
    color: $color-primary;

    .badge-item--locked & {
      background: rgba($color-text-secondary, 0.1);
      color: $color-text-secondary;
    }
  }

  &__name {
    font-size: 12px;
    color: $color-text-primary;
    text-align: center;
    max-width: 80px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;

    .badge-item--locked & {
      color: $color-text-secondary;
    }
  }
}

@each $category, $pair in $badge-accents {
  $base: list.nth($pair, 1);
  $deep: list.nth($pair, 2);

  .badge-item--#{$category}:not(.badge-item--locked) {
    border-color: rgba($base, 0.35);
    background: linear-gradient(
      160deg,
      rgba($base, 0.16),
      rgba($base, 0.05) 55%,
      $color-bg-card 100%
    );
    box-shadow: 0 2px 10px rgba($base, 0.12);

    &:hover {
      transform: translateY(-2px);
      box-shadow: 0 6px 18px rgba($base, 0.2);
    }

    .badge-item__icon {
      background: linear-gradient(135deg, $deep, $base);
      color: $color-bg-card;
      box-shadow:
        0 4px 12px rgba($base, 0.35),
        inset 0 1px 0 rgba(255, 255, 255, 0.4);
    }

    .badge-item__name {
      color: $deep;
      font-weight: 600;
    }
  }
}
</style>
