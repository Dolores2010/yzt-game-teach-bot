<template>
  <div class="progress-ring" :style="{ width: `${size}px`, height: `${size}px` }">
    <svg :width="size" :height="size" :viewBox="`0 0 ${size} ${size}`">
      <circle
        class="progress-ring__bg"
        :cx="size / 2"
        :cy="size / 2"
        :r="radius"
        fill="none"
        :stroke-width="strokeWidth"
      />
      <circle
        class="progress-ring__bar"
        :cx="size / 2"
        :cy="size / 2"
        :r="radius"
        fill="none"
        :stroke="color"
        :stroke-width="strokeWidth"
        :stroke-dasharray="circumference"
        :stroke-dashoffset="dashOffset"
        stroke-linecap="round"
      />
    </svg>
    <span class="progress-ring__text">{{ Math.round(progress) }}%</span>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    progress: number
    size?: number
    color?: string
  }>(),
  {
    size: 80,
    color: '#409EFF',
  },
)

const strokeWidth = computed(() => Math.max(props.size * 0.1, 4))
const radius = computed(() => (props.size - strokeWidth.value) / 2)
const circumference = computed(() => 2 * Math.PI * radius.value)
const dashOffset = computed(() => {
  const pct = Math.min(Math.max(props.progress, 0), 100)
  return circumference.value * (1 - pct / 100)
})
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.progress-ring {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;

  &__bg {
    stroke: $color-border;
  }

  &__bar {
    transform: rotate(-90deg);
    transform-origin: center;
    transition: stroke-dashoffset 0.5s ease;
  }

  &__text {
    position: absolute;
    font-size: 14px;
    font-weight: 700;
    color: $color-text-primary;
  }
}
</style>
