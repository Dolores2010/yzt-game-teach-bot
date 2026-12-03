<template>
  <el-icon :size="size">
    <component :is="iconComponent" />
  </el-icon>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Star, Trophy, Medal, Lock, Check, Setting } from '@element-plus/icons-vue'
import type { Component } from 'vue'

const iconMap: Record<string, Component> = {
  star: Star,
  trophy: Trophy,
  medal: Medal,
  lock: Lock,
  check: Check,
  setting: Setting,
}

const props = defineProps<{
  name: string
  size?: number
}>()

const iconComponent = computed(() => {
  return iconMap[props.name] || Star
})
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;
</style>
