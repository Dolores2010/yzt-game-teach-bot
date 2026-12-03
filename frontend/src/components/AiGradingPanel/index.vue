<script setup lang="ts">
/**
 * 批阅智能体决策面板。
 *
 * 展示智能体的结论、逐项评分证据与完整决策轨迹，供教师复核。
 * 面板本身不改数据：采纳只把分数与评语回填到父组件的评分表单，
 * 最终仍由教师点「提交评分」落库。
 */
import { computed } from 'vue'
import { DECISION_META, TOOL_LABELS } from './constants'
import type { DecisionMeta, AdoptPayload } from './types'

const props = defineProps<{
  submission: CodeSubmission
  /** 重跑批阅中 */
  rerunning?: boolean
}>()

const emit = defineEmits<{
  adopt: [payload: AdoptPayload]
  rerun: []
}>()

const trace = computed<AiGradingTrace | null>(() => props.submission.aiTrace ?? null)
const decision = computed<AiTraceDecision | null>(() => trace.value?.decision ?? null)
const action = computed<AiGradingAction>(() => props.submission.aiAction ?? 'failed')
const meta = computed<DecisionMeta>(() => DECISION_META[action.value] ?? DECISION_META.failed)
const criteria = computed<AiCriterionScore[]>(() => trace.value?.criteria ?? [])
const concerns = computed<string[]>(() => trace.value?.concerns ?? [])
const redFlags = computed<string[]>(() => decision.value?.redFlags ?? [])
const confidencePercent = computed(() => Math.round((decision.value?.confidence ?? 0) * 100))

/** 置信度条颜色：达阈值用主色，未达用预警色（取自 global.scss 暴露的设计令牌） */
const confidenceColor = computed(() => {
  const threshold = (decision.value?.threshold ?? 0.75) * 100
  return confidencePercent.value >= threshold ? 'var(--color-primary)' : 'var(--color-warning)'
})

function toolLabel(tool: string): string {
  return TOOL_LABELS[tool] ?? tool
}

function handleAdopt() {
  emit('adopt', {
    score: props.submission.aiScore ?? 0,
    comment: props.submission.aiComment ?? '',
  })
}
</script>

<template>
  <div class="ai-panel common-card">
    <div class="ai-panel__header">
      <h3 class="ai-panel__title">
        批阅智能体
        <el-tag :type="meta.type" size="small" effect="dark">{{ meta.label }}</el-tag>
      </h3>
      <el-button text type="primary" size="small" :loading="rerunning" @click="emit('rerun')">
        重跑批阅
      </el-button>
    </div>
    <p class="ai-panel__hint">{{ meta.hint }}</p>

    <!-- 结论区 -->
    <div class="ai-panel__summary">
      <div class="ai-panel__metric">
        <span class="ai-panel__metric-label">智能体给分</span>
        <span class="ai-panel__metric-value">
          {{ submission.aiScore ?? '—' }}
          <small>/ {{ submission.maxScore }}</small>
        </span>
      </div>
      <div class="ai-panel__metric ai-panel__metric--wide">
        <span class="ai-panel__metric-label">
          自评置信度
          <template v-if="decision?.threshold">（自动定分阈值 {{ decision.threshold }}）</template>
        </span>
        <el-progress :percentage="confidencePercent" :color="confidenceColor" :stroke-width="10" />
      </div>
    </div>

    <el-alert
      v-if="decision?.reason"
      :type="action === 'auto_graded' ? 'success' : 'warning'"
      :closable="false"
      show-icon
      class="ai-panel__reason"
    >
      {{ decision.reason }}
    </el-alert>

    <!-- 安全闸红旗：确定性规则否决了模型 -->
    <ul v-if="redFlags.length" class="ai-panel__flags">
      <li v-for="(flag, i) in redFlags" :key="i">{{ flag }}</li>
    </ul>

    <!-- 逐项评分 -->
    <template v-if="criteria.length">
      <h4 class="ai-panel__sub-title">逐项评分</h4>
      <el-table :data="criteria" size="small" border class="ai-panel__table">
        <el-table-column prop="name" label="评分要点" min-width="140" />
        <el-table-column label="得分" width="90" align="center">
          <template #default="{ row }">
            <span class="ai-panel__cell-score">{{ row.score }}</span>
            / {{ row.maxScore }}
          </template>
        </el-table-column>
        <el-table-column prop="evidence" label="代码证据" min-width="120" show-overflow-tooltip />
        <el-table-column prop="reason" label="扣分理由" min-width="160" show-overflow-tooltip />
      </el-table>
    </template>

    <template v-if="concerns.length">
      <h4 class="ai-panel__sub-title">智能体存疑之处</h4>
      <ul class="ai-panel__concerns">
        <li v-for="(item, i) in concerns" :key="i">{{ item }}</li>
      </ul>
    </template>

    <!-- 决策轨迹 -->
    <template v-if="trace?.steps?.length">
      <h4 class="ai-panel__sub-title">
        决策轨迹
        <small v-if="trace.durationMs"
          >（共 {{ trace.durationMs }} ms{{ trace.model ? `，模型 ${trace.model}` : '' }}）</small
        >
      </h4>
      <el-timeline class="ai-panel__timeline">
        <el-timeline-item
          v-for="step in trace.steps"
          :key="step.step"
          :type="step.tool === 'decide' ? 'primary' : 'info'"
          :hollow="step.tool !== 'decide'"
          size="normal"
        >
          <div class="ai-panel__step">
            <span class="ai-panel__step-tool">{{ toolLabel(step.tool) }}</span>
            <span class="ai-panel__step-cost">{{ step.elapsedMs }} ms</span>
          </div>
          <p class="ai-panel__step-text">{{ step.observation }}</p>
        </el-timeline-item>
      </el-timeline>
    </template>

    <el-button
      v-if="submission.aiScore !== null && submission.aiScore !== undefined"
      type="primary"
      plain
      class="ai-panel__adopt"
      @click="handleAdopt"
    >
      采纳为我的评分
    </el-button>
  </div>
</template>

<style lang="scss" scoped>
.ai-panel {
  margin-bottom: $spacing-lg;

  &__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  &__title {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
    margin: 0;
  }

  &__hint {
    font-size: 13px;
    color: $color-text-secondary;
    margin: $spacing-xs 0 $spacing-md;
  }

  &__summary {
    display: flex;
    align-items: center;
    gap: $spacing-xl;
    padding: $spacing-md;
    background: $color-bg-page;
    border-radius: $radius-md;
  }

  &__metric {
    display: flex;
    flex-direction: column;
    gap: $spacing-xs;

    &--wide {
      flex: 1;
    }
  }

  &__metric-label {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__metric-value {
    font-size: 24px;
    font-weight: 700;
    color: $color-primary;

    small {
      font-size: 13px;
      font-weight: 400;
      color: $color-text-secondary;
    }
  }

  &__reason {
    margin-top: $spacing-md;
  }

  &__flags {
    margin: $spacing-sm 0 0;
    padding-left: $spacing-lg;
    font-size: 13px;
    line-height: 1.8;
    color: $color-danger;
  }

  &__sub-title {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
    margin: $spacing-lg 0 $spacing-sm;

    small {
      font-weight: 400;
      color: $color-text-secondary;
    }
  }

  &__cell-score {
    font-weight: 700;
    color: $color-primary;
  }

  &__concerns {
    margin: 0;
    padding-left: $spacing-lg;
    font-size: 13px;
    line-height: 1.8;
    color: $color-warning;
  }

  &__step {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
  }

  &__step-tool {
    font-size: 13px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__step-cost {
    font-size: 12px;
    color: $color-text-placeholder;
  }

  &__step-text {
    margin: $spacing-xs 0 0;
    font-size: 13px;
    line-height: 1.6;
    color: $color-text-secondary;
  }

  &__adopt {
    margin-top: $spacing-md;
    transition: all 0.2s ease;
  }
}
</style>
