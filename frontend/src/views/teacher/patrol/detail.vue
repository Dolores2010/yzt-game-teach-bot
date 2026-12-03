<script setup lang="ts">
/**
 * 巡检运行详情：异常清单 + 动作结果 + 完整决策日志。
 *
 * 这一页是答辩时「让评委看见它想了什么」的落点：不仅展示结论，
 * 也展示被拒绝的规划、因记忆冷却而跳过的动作、每个工具的执行结果。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getPatrolRun } from '@/api/modules/patrol'
import { formatDate } from '@/utils/format'
import { useLoading } from '@/composables/useLoading'
import PatrolDecisionLog from '@/components/PatrolDecisionLog/index.vue'

const route = useRoute()
const router = useRouter()
const { loading, withLoading } = useLoading()

const run = ref<PatrolRun | null>(null)
let timer: number | null = null

const actionLabels: Record<PatrolActionType, string> = {
  alert_teacher: '教师预警',
  ingest_knowledge: '知识入库',
  push_material: '资料推送',
  observe: '仅观察',
}

const actionStatusMeta: Record<
  PatrolActionStatus,
  { label: string; type: 'success' | 'warning' | 'danger' | 'info' }
> = {
  executed: { label: '已执行', type: 'success' },
  skipped: { label: '已跳过', type: 'warning' },
  rejected: { label: '已拒绝', type: 'info' },
  failed: { label: '失败', type: 'danger' },
}

const runStatusMeta: Record<
  PatrolRunStatus,
  { label: string; type: 'primary' | 'success' | 'danger' }
> = {
  running: { label: '执行中', type: 'primary' },
  completed: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
}

const findings = computed<PatrolFinding[]>(() => run.value?.findings ?? [])
const actions = computed<PatrolAction[]>(() => run.value?.actions ?? [])
const trace = computed<PatrolTraceStep[]>(() => run.value?.trace ?? [])

function actionResult(action: PatrolAction): string {
  const result = action.result ?? {}
  const sent = result.sent
  const chunks = result.chunks
  if (typeof sent === 'number') return `发送 ${sent} 条通知`
  if (typeof chunks === 'number') return `写入 ${chunks} 个知识切片`
  if (result.observed === true) return '仅记录观察'
  if (typeof result.reason === 'string') return result.reason
  if (typeof result.error === 'string') return result.error
  return '—'
}

async function fetchRun(quiet = false) {
  try {
    const { data } = await getPatrolRun(String(route.params.runId))
    run.value = data.data
  } catch {
    if (!quiet) ElMessage.error('加载巡检详情失败')
  }
}

async function load() {
  await withLoading(async () => {
    await fetchRun()
  })
  // 运行中：每 3 秒刷新，完成后停止（决策日志会逐步长出来）
  if (run.value?.status === 'running' && timer === null) {
    timer = window.setInterval(async () => {
      await fetchRun(true)
      if (run.value?.status !== 'running' && timer !== null) {
        window.clearInterval(timer)
        timer = null
      }
    }, 3000)
  }
}

function goBack() {
  router.push('/teacher/patrol')
}

onMounted(load)
onUnmounted(() => {
  if (timer !== null) window.clearInterval(timer)
})
</script>

<template>
  <div v-loading="loading" class="patrol-detail">
    <div class="patrol-detail__header">
      <el-button :icon="ArrowLeft" text @click="goBack">返回列表</el-button>
      <div class="patrol-detail__title-row">
        <h2 class="patrol-detail__title">巡检详情</h2>
        <el-tag v-if="run" :type="runStatusMeta[run.status].type" size="small">
          {{ runStatusMeta[run.status].label }}
        </el-tag>
        <el-tag v-if="run" size="small" effect="plain">
          {{ run.trigger === 'scheduled' ? '定时自主触发' : '教师手动触发' }}
        </el-tag>
        <el-tag v-if="run" size="small" effect="plain">
          {{
            run.planner === 'llm' ? '大模型规划' : run.planner === 'rule' ? '规则兜底' : '未规划'
          }}
        </el-tag>
      </div>
      <p v-if="run" class="patrol-detail__meta">
        开始于 {{ formatDate(run.createdAt) }}
        <template v-if="run.finishedAt"> · 结束于 {{ formatDate(run.finishedAt) }}</template>
      </p>
    </div>

    <el-alert
      v-if="run?.error"
      type="error"
      :closable="false"
      show-icon
      class="patrol-detail__alert"
      :title="run.error"
    />
    <el-alert
      v-else-if="run"
      type="success"
      :closable="false"
      show-icon
      class="patrol-detail__alert"
      :title="run.summary || '巡检完成'"
    />

    <div v-if="run" class="patrol-detail__stats common-card">
      <div class="patrol-detail__stat">
        <span class="patrol-detail__stat-value">{{ run.stats.findings ?? 0 }}</span>
        <span class="patrol-detail__stat-label">发现异常</span>
      </div>
      <div class="patrol-detail__stat">
        <span class="patrol-detail__stat-value">{{ run.stats.executed ?? 0 }}</span>
        <span class="patrol-detail__stat-label">执行动作</span>
      </div>
      <div class="patrol-detail__stat">
        <span class="patrol-detail__stat-value">{{ run.stats.skipped ?? 0 }}</span>
        <span class="patrol-detail__stat-label">冷却跳过</span>
      </div>
      <div class="patrol-detail__stat">
        <span class="patrol-detail__stat-value">{{ run.stats.notices ?? 0 }}</span>
        <span class="patrol-detail__stat-label">发送通知</span>
      </div>
    </div>

    <div class="patrol-detail__section-title">异常清单</div>
    <el-empty v-if="!findings.length" description="本次未发现异常" :image-size="60" />
    <el-table v-else :data="findings" stripe size="small">
      <el-table-column label="严重度" width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="row.severity === 'danger' ? 'danger' : 'warning'">
            {{ row.severity === 'danger' ? '危险' : '关注' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="className" label="班级" min-width="90" />
      <el-table-column prop="levelTitle" label="关卡" min-width="110" show-overflow-tooltip />
      <el-table-column prop="title" label="异常" min-width="240" show-overflow-tooltip />
      <el-table-column prop="detail" label="说明" min-width="300" show-overflow-tooltip />
    </el-table>

    <div class="patrol-detail__section-title">动作与执行结果</div>
    <el-empty v-if="!actions.length" description="本次未执行动作" :image-size="60" />
    <el-table v-else :data="actions" stripe size="small">
      <el-table-column label="动作" width="100">
        <template #default="{ row }">
          {{ actionLabels[row.actionType as PatrolActionType] ?? row.actionType }}
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag
            size="small"
            :type="actionStatusMeta[row.status as PatrolActionStatus]?.type ?? 'info'"
          >
            {{ actionStatusMeta[row.status as PatrolActionStatus]?.label ?? row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="rationale" label="规划理由" min-width="300" show-overflow-tooltip />
      <el-table-column label="执行结果" min-width="200">
        <template #default="{ row }">{{ actionResult(row as PatrolAction) }}</template>
      </el-table-column>
    </el-table>

    <div class="patrol-detail__section-title">决策日志</div>
    <PatrolDecisionLog :steps="trace" :redacted="run?.traceRedacted" />

    <el-collapse v-if="trace.length" class="patrol-detail__raw">
      <el-collapse-item title="原始 trace（供复盘 / 答辩引用）" name="raw">
        <pre class="patrol-detail__json">{{ JSON.stringify(trace, null, 2) }}</pre>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<style lang="scss" scoped>
.patrol-detail {
  padding: $spacing-md;

  &__header {
    margin-bottom: $spacing-md;
  }

  &__title-row {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    margin-top: $spacing-xs;
  }

  &__title {
    margin: 0;
    font-size: 22px;
    font-weight: 700;
    color: $color-text-primary;
  }

  &__meta {
    margin: $spacing-xs 0 0;
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__alert {
    margin-bottom: $spacing-md;
  }

  &__stats {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: $spacing-md;
    margin-bottom: $spacing-lg;
  }

  &__stat {
    display: flex;
    flex-direction: column;
    gap: $spacing-xs;
  }

  &__stat-value {
    font-size: 22px;
    font-weight: 700;
    color: $color-primary;
  }

  &__stat-label {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__section-title {
    margin: $spacing-lg 0 $spacing-sm;
    font-size: 15px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__raw {
    margin-top: $spacing-md;
  }

  &__json {
    margin: 0;
    padding: $spacing-md;
    background: $color-bg-page;
    border-radius: $radius-sm;
    font-family: $font-family-code;
    font-size: 12px;
    line-height: 1.6;
    color: $color-text-primary;
    overflow-x: auto;
  }
}
</style>
