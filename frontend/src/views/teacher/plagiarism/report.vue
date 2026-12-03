<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft } from '@element-plus/icons-vue'
import { getPlagiarismRecord, updatePlagiarismStatus } from '@/api/modules/plagiarism'
import { formatDate } from '@/utils/format'
import { useLoading } from '@/composables/useLoading'

const route = useRoute()
const router = useRouter()
const { loading, withLoading } = useLoading()

const record = ref<PlagiarismRecord | null>(null)

const statusMap: Record<string, { label: string; type: 'warning' | 'danger' | 'info' }> = {
  pending: { label: '待处理', type: 'warning' },
  confirmed: { label: '已确认抄袭', type: 'danger' },
  dismissed: { label: '已驳回', type: 'info' },
}

const riskMap: Record<string, { label: string; type: 'danger' | 'warning' | 'success' }> = {
  high: { label: '高风险', type: 'danger' },
  medium: { label: '中风险', type: 'warning' },
  low: { label: '低风险', type: 'success' },
}

function getSimilarityClass(similarity: number): string {
  if (similarity >= 0.8) return 'is-danger'
  if (similarity >= 0.6) return 'is-warning'
  return 'is-success'
}

async function fetchRecord() {
  const id = route.params.id as string
  await withLoading(async () => {
    try {
      const { data } = await getPlagiarismRecord(id)
      record.value = data.data
    } catch (err) {
      ElMessage.error((err as Error).message || '加载查重记录失败')
    }
  })
}

async function handleUpdateStatus(status: PlagiarismStatus) {
  if (!record.value) return
  try {
    await updatePlagiarismStatus(String(record.value.id), status)
    record.value.status = status
    ElMessage.success(status === 'confirmed' ? '已确认抄袭' : '已驳回')
  } catch {
    ElMessage.error('操作失败')
  }
}

onMounted(() => {
  fetchRecord()
})
</script>

<template>
  <div v-loading="loading" class="plagiarism-report">
    <div class="plagiarism-report__back">
      <el-button text @click="router.push({ path: '/teacher/plagiarism' })">
        <el-icon><ArrowLeft /></el-icon>
        返回作业查重
      </el-button>
    </div>

    <template v-if="record">
      <div class="plagiarism-report__info common-card">
        <div class="plagiarism-report__info-header">
          <h2 class="plagiarism-report__title">
            {{ riskMap[record.risk_level]?.label ?? record.risk_level }} · 查重详情
          </h2>
          <el-tag :type="statusMap[record.status]?.type ?? 'info'" size="small">
            {{ statusMap[record.status]?.label ?? record.status }}
          </el-tag>
        </div>
        <el-descriptions :column="3" border>
          <el-descriptions-item label="学生A">
            {{ record.student_a_name }}
            <span v-if="record.student_a_id" class="plagiarism-report__student-id">
              ({{ record.student_a_id }})
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="学生B">
            {{ record.student_b_name }}
            <span v-if="record.student_b_id" class="plagiarism-report__student-id">
              ({{ record.student_b_id }})
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="风险等级">
            <el-tag :type="riskMap[record.risk_level]?.type ?? 'info'" size="small">
              {{ riskMap[record.risk_level]?.label ?? record.risk_level }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="综合重复率">
            <span
              class="plagiarism-report__similarity"
              :class="getSimilarityClass(record.combined_similarity)"
            >
              {{ (record.combined_similarity * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="代码重复率">
            <span
              class="plagiarism-report__similarity"
              :class="getSimilarityClass(record.code_similarity)"
            >
              {{ (record.code_similarity * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="报告重复率">
            <span
              class="plagiarism-report__similarity"
              :class="getSimilarityClass(record.report_similarity)"
            >
              {{ (record.report_similarity * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="检测时间">
            {{ formatDate(record.created_at) }}
          </el-descriptions-item>
          <el-descriptions-item label="任务ID" :span="2">
            <code>{{ record.task_id }}</code>
          </el-descriptions-item>
        </el-descriptions>
        <div v-if="record.review_note" class="plagiarism-report__review-note">
          <span class="plagiarism-report__review-label">审核备注：</span>
          <span>{{ record.review_note }}</span>
        </div>
      </div>

      <div class="plagiarism-report__actions">
        <el-button
          type="danger"
          :disabled="record.status === 'confirmed'"
          @click="handleUpdateStatus('confirmed')"
        >
          确认抄袭
        </el-button>
        <el-button
          :disabled="record.status === 'dismissed'"
          @click="handleUpdateStatus('dismissed')"
        >
          驳回
        </el-button>
      </div>
    </template>
  </div>
</template>

<style lang="scss" scoped>
.plagiarism-report {
  padding: $spacing-md;
  max-width: 900px;
  margin: 0 auto;

  &__back {
    margin-bottom: $spacing-md;
  }

  &__info {
    margin-bottom: $spacing-lg;
  }

  &__info-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: $spacing-md;
  }

  &__title {
    font-size: 20px;
    font-weight: 700;
    color: $color-text-primary;
    margin: 0;
  }

  &__student-id {
    font-size: 12px;
    color: $color-text-secondary;
    margin-left: 4px;
  }

  &__similarity {
    font-size: 18px;
    font-weight: 700;

    &.is-danger {
      color: $color-danger;
    }

    &.is-warning {
      color: $color-warning;
    }

    &.is-success {
      color: $color-success;
    }
  }

  &__review-note {
    margin-top: $spacing-md;
    padding: $spacing-sm $spacing-md;
    background: rgba($color-primary, 0.05);
    border-radius: $radius-sm;
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__review-label {
    font-weight: 600;
    color: $color-text-primary;
  }

  &__actions {
    display: flex;
    gap: $spacing-md;
    justify-content: flex-end;
  }
}
</style>
