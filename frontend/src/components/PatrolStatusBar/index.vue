<script setup lang="ts">
/**
 * 巡检状态条：规划方式 / 下次自主巡检 / 上次运行 / 上次发现。
 *
 * 只读展示，数据由父页面轮询刷新后传入。
 */
import { computed } from 'vue'
import { formatDate } from '@/utils/format'

const props = defineProps<{ status: PatrolStatus | null }>()

const plannerLabel = computed(() =>
  props.status?.llmEnabled ? '大模型规划 + 规则兜底' : '确定性规则规划',
)

const lastStats = computed(() => props.status?.lastRun?.stats ?? {})
</script>

<template>
  <div class="patrol-status common-card">
    <div class="patrol-status__metric">
      <span class="patrol-status__metric-label">规划方式</span>
      <span class="patrol-status__metric-value">{{ plannerLabel }}</span>
    </div>
    <div class="patrol-status__metric">
      <span class="patrol-status__metric-label">下次自主巡检</span>
      <span class="patrol-status__metric-value">
        {{ status ? formatDate(status.nextDueAt, 'MM-DD HH:mm') : '—' }}
      </span>
    </div>
    <div class="patrol-status__metric">
      <span class="patrol-status__metric-label">上次运行</span>
      <span class="patrol-status__metric-value">
        {{ status?.lastRun ? formatDate(status.lastRun.createdAt, 'MM-DD HH:mm') : '尚未运行' }}
      </span>
    </div>
    <div class="patrol-status__metric">
      <span class="patrol-status__metric-label">上次发现</span>
      <span class="patrol-status__metric-value">
        {{ lastStats.findings ?? 0 }} 处异常 / {{ lastStats.executed ?? 0 }} 个动作
      </span>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.patrol-status {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: $spacing-md;
  margin-bottom: $spacing-lg;

  &__metric {
    display: flex;
    flex-direction: column;
    gap: $spacing-xs;
  }

  &__metric-label {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__metric-value {
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
  }
}
</style>
