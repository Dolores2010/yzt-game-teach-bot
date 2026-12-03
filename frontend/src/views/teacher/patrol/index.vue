<script setup lang="ts">
/**
 * 每日巡检（教师/组长）。
 *
 * 展示自主巡检的状态、触发方式与历史运行；「立即巡检」在后台执行，
 * 页面按 5 秒轮询直到本轮完成；「仅预览异常」只读，不写任何数据。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, View } from '@element-plus/icons-vue'
import { getPatrolRuns, getPatrolStatus, runPatrol } from '@/api/modules/patrol'
import { formatDate } from '@/utils/format'
import { useLoading } from '@/composables/useLoading'
import Pagination from '@/components/Pagination/index.vue'
import PatrolPreviewDialog from '@/components/PatrolPreviewDialog/index.vue'
import PatrolStatusBar from '@/components/PatrolStatusBar/index.vue'
import { PATROL_STATUS_META, patrolIsRunning, patrolPlannerText, patrolTriggerLabel } from './logic'

const router = useRouter()
const { loading, withLoading } = useLoading()

const status = ref<PatrolStatus | null>(null)
const runs = ref<PatrolRun[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const preview = ref<PatrolPreview | null>(null)
const previewVisible = ref(false)
const justStarted = ref(false)
let timer: number | null = null

const statusMeta = PATROL_STATUS_META

const isRunning = computed(() => patrolIsRunning(justStarted.value, status.value, runs.value))

async function fetchStatus() {
  const { data } = await getPatrolStatus()
  status.value = data.data
}

async function fetchRuns() {
  const { data } = await getPatrolRuns({ page: page.value, pageSize: pageSize.value })
  runs.value = data.data.list
  total.value = data.data.total
}

async function loadAll() {
  await withLoading(async () => {
    try {
      await Promise.all([fetchStatus(), fetchRuns()])
    } catch {
      ElMessage.error('加载巡检信息失败')
    }
  })
  ensurePolling()
}

/** 静默刷新：轮询期间不打断页面、不弹错 */
async function refreshQuiet() {
  try {
    await Promise.all([fetchStatus(), fetchRuns()])
    const stillRunning = patrolIsRunning(false, status.value, runs.value)
    if (!stillRunning) justStarted.value = false
  } catch {
    // 轮询失败保持现状，下一轮再试
  }
  ensurePolling()
}

function ensurePolling() {
  if (isRunning.value && timer === null) {
    timer = window.setInterval(refreshQuiet, 5000)
  }
  if (!isRunning.value && timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
}

async function handleRun() {
  try {
    const { data } = await runPatrol()
    if (data.code !== 0) {
      ElMessage.warning(data.msg || '巡检启动失败')
      return
    }
    justStarted.value = true
    ElMessage.success('巡检已开始，完成后页面会自动刷新')
    await refreshQuiet()
  } catch {
    ElMessage.error('触发巡检失败')
  }
}

async function handlePreview() {
  try {
    const { data } = await runPatrol({ dryRun: true })
    if (data.code !== 0) {
      ElMessage.warning(data.msg || '预览失败')
      return
    }
    preview.value = data.data as PatrolPreview
    previewVisible.value = true
  } catch {
    ElMessage.error('预览异常失败')
  }
}

function handlePageChange(value: number) {
  page.value = value
  fetchRuns()
}

function handleSizeChange(value: number) {
  pageSize.value = value
  page.value = 1
  fetchRuns()
}

function openDetail(row: PatrolRun) {
  router.push(`/teacher/patrol/${row.id}`)
}

onMounted(loadAll)
onUnmounted(() => {
  if (timer !== null) window.clearInterval(timer)
})
</script>

<template>
  <div v-loading="loading" class="patrol-page">
    <div class="patrol-page__header">
      <div>
        <h2 class="patrol-page__title">每日巡检</h2>
        <p class="patrol-page__desc">
          智能体每天 {{ status?.dailyHour ?? 2 }}:00 自主扫描学情，发现异常后规划并执行动作
        </p>
      </div>
      <div class="patrol-page__actions">
        <el-button :icon="View" @click="handlePreview">仅预览异常</el-button>
        <el-button
          type="primary"
          :icon="Refresh"
          :loading="isRunning"
          :disabled="isRunning || !status?.writable || !status?.enabled"
          @click="handleRun"
        >
          {{ isRunning ? '巡检执行中…' : '立即巡检' }}
        </el-button>
      </div>
    </div>

    <el-alert
      v-if="status && !status.writable"
      type="warning"
      :closable="false"
      show-icon
      class="patrol-page__alert"
      title="当前为归档学期：只能预览异常，不能执行巡检"
    />
    <el-alert
      v-if="status && !status.enabled"
      type="info"
      :closable="false"
      show-icon
      class="patrol-page__alert"
      title="每日巡检已在配置中关闭（PATROL_ENABLED=false）"
    />

    <PatrolStatusBar :status="status" />

    <div class="patrol-page__section-title">运行记录</div>

    <el-table :data="runs" stripe style="width: 100%">
      <el-table-column label="开始时间" min-width="150">
        <template #default="{ row }">{{ formatDate(row.createdAt) }}</template>
      </el-table-column>
      <el-table-column label="触发" min-width="90">
        <template #default="{ row }">
          <el-tag
            size="small"
            effect="plain"
            :type="row.trigger === 'scheduled' ? 'primary' : 'info'"
          >
            {{ patrolTriggerLabel(row.trigger) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" min-width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="statusMeta[row.status as PatrolRunStatus].type">
            {{ statusMeta[row.status as PatrolRunStatus].label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="规划" min-width="90">
        <template #default="{ row }">
          {{ patrolPlannerText(row.planner) }}
        </template>
      </el-table-column>
      <el-table-column prop="summary" label="摘要" min-width="280" show-overflow-tooltip>
        <template #default="{ row }">{{ row.summary || row.error || '—' }}</template>
      </el-table-column>
      <el-table-column label="操作" width="90" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link size="small" @click="openDetail(row as PatrolRun)">
            查看
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <Pagination
      :total="total"
      :page="page"
      :page-size="pageSize"
      @update:page="handlePageChange"
      @update:page-size="handleSizeChange"
    />

    <!-- 异常预览：只读，不落库 -->
    <PatrolPreviewDialog v-model="previewVisible" :preview="preview" />
  </div>
</template>

<style lang="scss" scoped>
.patrol-page {
  padding: $spacing-md;

  &__header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: $spacing-md;
    margin-bottom: $spacing-lg;
  }

  &__title {
    margin: 0 0 $spacing-xs;
    font-size: 22px;
    font-weight: 700;
    color: $color-text-primary;
  }

  &__desc {
    margin: 0;
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__actions {
    display: flex;
    gap: $spacing-sm;
  }

  &__alert {
    margin-bottom: $spacing-md;
  }

  &__section-title {
    margin-bottom: $spacing-sm;
    font-size: 15px;
    font-weight: 600;
    color: $color-text-primary;
  }
}
</style>
