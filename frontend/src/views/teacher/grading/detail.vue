<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft } from '@element-plus/icons-vue'
import { getSubmissionDetail, gradeSubmission, rerunAiReview } from '@/api/modules/grading'
import AiGradingPanel from '@/components/AiGradingPanel/index.vue'
import type { AdoptPayload } from '@/components/AiGradingPanel/types'
import { formatDate } from '@/utils/format'
import { useLoading } from '@/composables/useLoading'

const route = useRoute()
const router = useRouter()
const { loading, withLoading } = useLoading()

const submission = ref<CodeSubmission | null>(null)
const score = ref<number | undefined>(undefined)
const comment = ref('')
const submitting = ref(false)
const rerunning = ref(false)

const statusMap: Record<string, { label: string; type: 'warning' | 'success' }> = {
  pending: { label: '待批阅', type: 'warning' },
  graded: { label: '已批阅', type: 'success' },
}

async function fetchDetail() {
  const id = route.params.id as string
  await withLoading(async () => {
    const { data } = await getSubmissionDetail(id)
    submission.value = data.data
    if (submission.value.status === 'graded') {
      score.value = submission.value.score
      comment.value = submission.value.comment ?? ''
    }
  })
}

async function handleSubmitGrade() {
  if (!submission.value) return
  if (score.value === undefined || score.value === null) {
    ElMessage.warning('请输入评分')
    return
  }
  if (score.value < 0 || score.value > submission.value.maxScore) {
    ElMessage.warning(`评分应在 0 ~ ${submission.value.maxScore} 之间`)
    return
  }

  submitting.value = true
  try {
    await gradeSubmission(submission.value.id, {
      score: score.value,
      comment: comment.value,
    })
    ElMessage.success('评分提交成功')
    router.push({ name: 'TeacherGrading' })
  } catch {
    ElMessage.error('评分提交失败')
  } finally {
    submitting.value = false
  }
}

/** 采纳智能体的结论：仅回填表单，是否提交仍由教师决定 */
function handleAdopt(payload: AdoptPayload) {
  score.value = payload.score
  comment.value = payload.comment
  ElMessage.success('已填入评分表单，确认无误后提交')
}

/** 重跑批阅智能体（智能体当时不可用、或补填评分要点后重评） */
async function handleRerun() {
  if (!submission.value) return
  rerunning.value = true
  try {
    const { data } = await rerunAiReview(submission.value.id)
    submission.value = data.data
    ElMessage.success(data.msg || '批阅完成')
  } catch {
    ElMessage.error('重跑批阅失败')
  } finally {
    rerunning.value = false
  }
}

onMounted(() => {
  fetchDetail()
})
</script>

<template>
  <div v-loading="loading" class="grading-detail">
    <div class="grading-detail__back">
      <el-button text @click="router.push({ name: 'TeacherGrading' })">
        <el-icon><ArrowLeft /></el-icon>
        返回批阅列表
      </el-button>
    </div>

    <template v-if="submission">
      <!-- Info card -->
      <div class="grading-detail__info common-card">
        <div class="grading-detail__info-header">
          <h2 class="grading-detail__title">{{ submission.levelLabel }}</h2>
          <el-tag :type="statusMap[submission.status]?.type ?? 'info'" size="small">
            {{ statusMap[submission.status]?.label ?? submission.status }}
          </el-tag>
        </div>
        <el-descriptions :column="3" border>
          <el-descriptions-item label="学生姓名">{{ submission.studentName }}</el-descriptions-item>
          <el-descriptions-item label="知识点">{{ submission.levelCategory }}</el-descriptions-item>
          <el-descriptions-item label="题型">
            <el-tag type="success" size="small" effect="plain">代码题</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="满分">{{ submission.maxScore }}</el-descriptions-item>
          <el-descriptions-item label="提交时间">{{
            formatDate(submission.submittedAt)
          }}</el-descriptions-item>
          <el-descriptions-item label="得分">
            <span v-if="submission.status === 'graded'" class="grading-detail__score">
              {{ submission.score }}
            </span>
            <span v-else class="grading-detail__score grading-detail__score--pending">未评分</span>
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <!-- Question -->
      <div class="grading-detail__section common-card">
        <h3 class="grading-detail__section-title">题目要求</h3>
        <p class="grading-detail__question">{{ submission.questionTitle }}</p>
      </div>

      <!-- Student code -->
      <div class="grading-detail__section common-card">
        <h3 class="grading-detail__section-title">学生提交代码</h3>
        <pre class="grading-detail__code">{{ submission.code }}</pre>
      </div>

      <!-- AI grading agent -->
      <AiGradingPanel
        v-if="submission.aiAction"
        :submission="submission"
        :rerunning="rerunning"
        @adopt="handleAdopt"
        @rerun="handleRerun"
      />
      <div v-else class="grading-detail__section common-card grading-detail__no-ai">
        <span>该提交尚未经批阅智能体评估</span>
        <el-button type="primary" plain size="small" :loading="rerunning" @click="handleRerun">
          让智能体批阅
        </el-button>
      </div>

      <!-- Scoring -->
      <div class="grading-detail__section common-card">
        <h3 class="grading-detail__section-title">评分</h3>
        <el-form label-width="80px" class="grading-detail__form">
          <el-form-item :label="`分数`">
            <el-input-number
              v-model="score"
              :min="0"
              :max="submission.maxScore"
              :step="1"
              :placeholder="`0 ~ ${submission.maxScore}`"
            />
            <span class="grading-detail__max-hint">/ {{ submission.maxScore }}</span>
          </el-form-item>
          <el-form-item label="评语">
            <el-input
              v-model="comment"
              type="textarea"
              :rows="4"
              placeholder="请输入评语（可选）"
            />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="submitting" @click="handleSubmitGrade">
              {{ submission.status === 'graded' ? '更新评分' : '提交评分' }}
            </el-button>
          </el-form-item>
        </el-form>
      </div>
    </template>
  </div>
</template>

<style lang="scss" scoped>
.grading-detail {
  padding: $spacing-md;
  max-width: 960px;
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

  &__score {
    font-size: 18px;
    font-weight: 700;
    color: $color-success;

    &--pending {
      color: $color-text-placeholder;
      font-size: 14px;
      font-weight: 400;
    }
  }

  &__section {
    margin-bottom: $spacing-lg;
  }

  &__no-ai {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__section-title {
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
    margin: 0 0 $spacing-md;
  }

  &__question {
    font-size: 14px;
    color: $color-text-primary;
    line-height: 1.7;
    margin: 0;
  }

  &__code {
    margin: 0;
    padding: $spacing-md;
    font-family: $font-family-code;
    font-size: 13px;
    line-height: 1.6;
    color: #d4d4d4;
    background: #1e1e1e;
    border-radius: $radius-md;
    white-space: pre-wrap;
    word-break: break-all;
    overflow: auto;
    max-height: 480px;
  }

  &__form {
    max-width: 600px;
  }

  &__max-hint {
    margin-left: $spacing-sm;
    color: $color-text-secondary;
    font-size: 13px;
  }
}
</style>
