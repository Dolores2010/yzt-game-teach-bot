<script setup lang="ts">
/**
 * 巡检决策日志。
 *
 * 把一次巡检的 trace 渲染成时间线：它扫了什么、发现了什么、怎么规划的、
 * 哪些动作被安全闸/记忆拦下、每个工具执行结果如何。
 *
 * **被拒绝与被冷却跳过的动作同样展示**——这是答辩时最能说明「智能体在想什么」
 * 的部分，不做隐藏。
 */
import { computed, ref } from 'vue'
import {
  detailLines,
  hasDetail,
  itemType,
  statusLabel,
  statusTagType,
  toolLabel,
  totalElapsedMs,
} from './logic'

const props = defineProps<{
  steps: PatrolTraceStep[]
  /** 跨班级运行的明细已对教师脱敏 */
  redacted?: boolean
}>()

const open = ref<number[]>([])

const totalMs = computed(() => totalElapsedMs(props.steps))

function toggle(step: number) {
  open.value = open.value.includes(step)
    ? open.value.filter((value) => value !== step)
    : [...open.value, step]
}
</script>

<template>
  <div class="patrol-log common-card">
    <div class="patrol-log__head">
      <h3 class="patrol-log__title">决策日志</h3>
      <span class="patrol-log__total">共 {{ steps.length }} 步 · {{ totalMs }} ms</span>
    </div>

    <el-alert v-if="redacted" type="info" :closable="false" show-icon class="patrol-log__redacted">
      本次运行覆盖多个班级，与您所辖班级无关的明细已脱敏，仅保留结论。
    </el-alert>

    <el-empty v-if="!steps.length" description="暂无决策记录" :image-size="60" />

    <el-timeline v-else class="patrol-log__timeline">
      <el-timeline-item
        v-for="step in steps"
        :key="step.step"
        :type="itemType(step)"
        :hollow="step.tool !== 'plan'"
        size="normal"
      >
        <div class="patrol-log__step-head">
          <span class="patrol-log__step-index">#{{ step.step }}</span>
          <span class="patrol-log__step-tool">{{ toolLabel(step.tool) }}</span>
          <el-tag v-if="statusLabel(step)" size="small" effect="plain" :type="statusTagType(step)">
            {{ statusLabel(step) }}
          </el-tag>
          <span class="patrol-log__step-cost">{{ step.elapsedMs }} ms</span>
          <el-button
            v-if="hasDetail(step)"
            text
            type="primary"
            size="small"
            class="patrol-log__toggle"
            @click="toggle(step.step)"
          >
            {{ open.includes(step.step) ? '收起明细' : '查看明细' }}
          </el-button>
        </div>
        <p class="patrol-log__step-text">{{ step.observation }}</p>
        <ul v-if="open.includes(step.step)" class="patrol-log__detail">
          <li v-for="(line, index) in detailLines(step)" :key="index">{{ line }}</li>
        </ul>
      </el-timeline-item>
    </el-timeline>
  </div>
</template>

<style lang="scss" scoped>
.patrol-log {
  margin-bottom: $spacing-lg;

  &__head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-bottom: $spacing-md;
  }

  &__title {
    margin: 0;
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__total {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__redacted {
    margin-bottom: $spacing-md;
  }

  &__timeline {
    padding-left: $spacing-xs;
  }

  &__step-head {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
  }

  &__step-index {
    font-family: $font-family-code;
    font-size: 12px;
    color: $color-text-placeholder;
  }

  &__step-tool {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__step-cost {
    font-size: 12px;
    color: $color-text-placeholder;
  }

  &__toggle {
    margin-left: auto;
  }

  &__step-text {
    margin: $spacing-xs 0 0;
    font-size: 13px;
    line-height: 1.7;
    color: $color-text-secondary;
  }

  &__detail {
    margin: $spacing-sm 0 0;
    padding: $spacing-sm $spacing-md;
    list-style: none;
    background: $color-bg-page;
    border-radius: $radius-sm;
    font-size: 12px;
    line-height: 1.8;
    color: $color-text-primary;
    word-break: break-all;
  }
}
</style>
