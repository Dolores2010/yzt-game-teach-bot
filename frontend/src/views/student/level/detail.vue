<template>
  <div class="page-container level-detail-page">
    <div v-if="loading" class="level-detail-page__loading">
      <el-skeleton :rows="8" animated />
    </div>

    <template v-else-if="level">
      <div class="level-detail-page__back">
        <el-button text @click="goBack">
          <el-icon><ArrowLeft /></el-icon>
          返回关卡列表
        </el-button>
      </div>

      <div class="level-detail-page__body">
        <!-- Question Card -->
        <div class="level-detail-page__card common-card">
          <!-- Header -->
          <div class="level-detail-page__header">
            <div class="level-detail-page__header-left">
              <el-tag :type="questionTypeTag" size="small" effect="plain">
                {{ questionTypeLabel }}
              </el-tag>
              <el-tag :type="difficultyTag" size="small" effect="dark">
                {{ difficultyLabel }}
              </el-tag>
            </div>
            <span class="level-detail-page__score-label">{{ level.score }} 分</span>
          </div>

          <!-- Category & Label -->
          <div class="level-detail-page__meta">
            <span class="level-detail-page__category">{{ level.category }}</span>
            <span class="level-detail-page__divider">·</span>
            <span class="level-detail-page__label">{{ level.label }}</span>
          </div>

          <!-- Question Title -->
          <h2 class="level-detail-page__question-title">{{ level.question.title }}</h2>

          <!-- Choice Question -->
          <div v-if="level.question.type === 'choice'" class="level-detail-page__answer-area">
            <el-radio-group v-model="answer" class="choice-group">
              <el-radio
                v-for="opt in level.question.options"
                :key="opt.value"
                :value="opt.value"
                class="choice-item"
                border
              >
                <span class="choice-item__label">{{ opt.value }}</span>
                <span class="choice-item__text">{{ opt.label }}</span>
              </el-radio>
            </el-radio-group>
          </div>

          <!-- True/False Question -->
          <div
            v-else-if="level.question.type === 'true-false'"
            class="level-detail-page__answer-area"
          >
            <el-radio-group v-model="answer" class="tf-group">
              <el-radio value="true" class="tf-item tf-item--true" border>
                <el-icon :size="20" color="#67C23A"><CircleCheck /></el-icon>
                <span>正确</span>
              </el-radio>
              <el-radio value="false" class="tf-item tf-item--false" border>
                <el-icon :size="20" color="#F56C6C"><CircleClose /></el-icon>
                <span>错误</span>
              </el-radio>
            </el-radio-group>
          </div>

          <!-- Code Question -->
          <div v-else-if="level.question.type === 'code'" class="level-detail-page__answer-area">
            <CodeEditor v-model="code" :readonly="false" />
          </div>

          <!-- Submit -->
          <div class="level-detail-page__actions">
            <el-button v-if="level.hints.length > 0" text @click="showHints = !showHints">
              <el-icon><QuestionFilled /></el-icon>
              {{ showHints ? '收起提示' : '查看提示' }}
            </el-button>
            <el-button
              type="primary"
              size="large"
              :disabled="!canSubmit || submitting"
              :loading="submitting"
              @click="handleSubmit"
            >
              {{ submitting ? '提交中...' : '提交答案' }}
            </el-button>
          </div>

          <!-- Hints (collapsible) -->
          <el-collapse-transition>
            <div v-if="showHints" class="level-detail-page__hints">
              <div
                v-for="(hint, index) in level.hints"
                :key="index"
                class="level-detail-page__hint"
              >
                <span class="level-detail-page__hint-index">{{ index + 1 }}</span>
                <span class="level-detail-page__hint-text">{{ hint }}</span>
              </div>
            </div>
          </el-collapse-transition>
        </div>
      </div>
    </template>

    <EmptyState v-else description="关卡不存在" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, CircleCheck, CircleClose, QuestionFilled } from '@element-plus/icons-vue'
import { useLevelStore } from '@/stores/level'
import CodeEditor from '@/components/level/CodeEditor.vue'
import EmptyState from '@/components/EmptyState/index.vue'

const route = useRoute()
const router = useRouter()
const levelStore = useLevelStore()

const loading = ref(true)
const submitting = ref(false)
const showHints = ref(false)
const answer = ref('')
const code = ref('')

const level = computed(() => levelStore.currentLevel)

const questionTypeTag = computed(() => {
  switch (level.value?.question.type) {
    case 'choice':
      return 'primary'
    case 'true-false':
      return 'warning'
    case 'code':
      return 'success'
    default:
      return 'info'
  }
})

const questionTypeLabel = computed(() => {
  switch (level.value?.question.type) {
    case 'choice':
      return '选择题'
    case 'true-false':
      return '判断题'
    case 'code':
      return '代码题'
    default:
      return '未知'
  }
})

const difficultyTag = computed(() => {
  switch (level.value?.difficulty) {
    case 'easy':
      return 'success'
    case 'medium':
      return 'warning'
    case 'hard':
      return 'danger'
    default:
      return 'info'
  }
})

const difficultyLabel = computed(() => {
  switch (level.value?.difficulty) {
    case 'easy':
      return '简单'
    case 'medium':
      return '中等'
    case 'hard':
      return '困难'
    default:
      return '未知'
  }
})

const canSubmit = computed(() => {
  if (!level.value) return false
  if (level.value.question.type === 'code') return !!code.value.trim()
  return !!answer.value
})

function goBack() {
  router.push({ name: 'StudentLevels' })
}

async function handleSubmit() {
  if (!level.value) return

  submitting.value = true
  try {
    const result = await levelStore.submitLevel({
      levelId: level.value.id,
      type: level.value.question.type,
      answer: level.value.question.type !== 'code' ? answer.value : undefined,
      code: level.value.question.type === 'code' ? code.value : undefined,
    })

    const unlocked = result.unlockedBadges ?? []
    const verdict = result.correct ? '回答正确！' : '回答错误'
    ElMessage.success(
      unlocked.length
        ? `${verdict} 解锁徽章：${unlocked.map((badge) => badge.name).join('、')}`
        : verdict,
    )
    router.push({
      name: 'StudentLevelResult',
      params: { id: level.value.id },
      query: {
        score: String(result.score),
        maxScore: String(result.maxScore),
        correct: String(result.correct),
        feedback: result.feedback,
        from: 'basic',
      },
    })
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '提交失败，请重试')
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  const id = route.params.id as string
  try {
    await levelStore.fetchLevelDetail(id)
    if (level.value?.question.type === 'code' && level.value.question.codeTemplate) {
      code.value = level.value.question.codeTemplate
    }
  } finally {
    loading.value = false
  }
})
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.level-detail-page {
  &__loading {
    padding: $spacing-xl 0;
  }

  &__back {
    margin-bottom: $spacing-md;
  }

  &__body {
    max-width: 720px;
    margin: 0 auto;
  }

  &__card {
    // Override common-card for this layout
  }

  &__header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: $spacing-sm;
  }

  &__header-left {
    display: flex;
    gap: $spacing-xs;
  }

  &__score-label {
    font-size: 14px;
    font-weight: 700;
    color: $color-warning;
  }

  &__meta {
    display: flex;
    align-items: center;
    gap: $spacing-xs;
    font-size: 13px;
    color: $color-text-secondary;
    margin-bottom: $spacing-lg;
  }

  &__divider {
    color: $color-text-placeholder;
  }

  &__label {
    font-weight: 500;
  }

  &__question-title {
    font-size: 18px;
    font-weight: 600;
    color: $color-text-primary;
    line-height: 1.6;
    margin: 0 0 $spacing-xl;
  }

  &__answer-area {
    margin-bottom: $spacing-lg;
  }

  &__actions {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-md;
  }

  &__hints {
    margin-top: $spacing-lg;
    padding-top: $spacing-md;
    border-top: 1px solid $color-divider;
    display: flex;
    flex-direction: column;
    gap: $spacing-sm;
  }

  &__hint {
    display: flex;
    align-items: flex-start;
    gap: $spacing-sm;
  }

  &__hint-index {
    @include flex-center;

    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: rgba($color-primary, 0.1);
    color: $color-primary;
    font-size: 11px;
    font-weight: 700;
    flex-shrink: 0;
  }

  &__hint-text {
    font-size: 13px;
    color: $color-text-secondary;
    line-height: 1.6;
  }
}

// ── Choice Group ──
.choice-group {
  display: flex;
  flex-direction: column;
  gap: $spacing-sm;
  width: 100%;
}

.choice-item {
  margin-right: 0 !important;
  width: 100%;
  border-radius: $radius-sm !important;
  transition: all 0.2s;

  &:hover {
    border-color: $color-primary !important;
  }

  &.is-checked {
    border-color: $color-primary !important;
    background: rgba($color-primary, 0.04) !important;
  }
}

.choice-item__label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: rgba($color-primary, 0.1);
  color: $color-primary;
  font-size: 12px;
  font-weight: 700;
  margin-right: $spacing-sm;
}

.choice-item__text {
  font-size: 14px;
}

// ── True/False Group ──
.tf-group {
  display: flex;
  gap: $spacing-md;
}

.tf-item {
  margin-right: 0 !important;
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: $spacing-sm;
  padding: $spacing-md !important;
  border-radius: $radius-sm !important;
  transition: all 0.2s;
  font-size: 15px;
  font-weight: 500;

  &:hover {
    border-color: $color-primary !important;
  }

  &.is-checked {
    border-width: 2px !important;
  }

  &--true.is-checked {
    border-color: $color-success !important;
    background: rgba($color-success, 0.04) !important;
  }

  &--false.is-checked {
    border-color: $color-danger !important;
    background: rgba($color-danger, 0.04) !important;
  }
}
</style>
