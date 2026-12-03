<template>
  <div class="page-container challenge-detail-page">
    <div v-if="loading" class="challenge-detail-page__loading">
      <el-skeleton :rows="8" animated />
    </div>

    <template v-else-if="challenge">
      <div class="challenge-detail-page__back">
        <el-button text @click="goBack">
          <el-icon><ArrowLeft /></el-icon>
          返回挑战列表
        </el-button>
      </div>

      <div class="challenge-detail-page__body">
        <div class="challenge-detail-page__card common-card">
          <!-- Header -->
          <div class="challenge-detail-page__header">
            <div class="challenge-detail-page__header-left">
              <el-tag :type="questionTypeTag" size="small" effect="plain">
                {{ questionTypeLabel }}
              </el-tag>
              <el-tag :type="difficultyTag" size="small" effect="dark">
                {{ difficultyLabel }}
              </el-tag>
            </div>
            <span class="challenge-detail-page__score-label">{{ challenge.score }} 分</span>
          </div>

          <div class="challenge-detail-page__meta">
            <span class="challenge-detail-page__category">{{ challenge.category }}</span>
            <span class="challenge-detail-page__divider">·</span>
            <span class="challenge-detail-page__label">{{ challenge.label }}</span>
          </div>

          <h2 class="challenge-detail-page__question-title">{{ challenge.question.title }}</h2>

          <!-- Choice Question -->
          <div
            v-if="challenge.question.type === 'choice'"
            class="challenge-detail-page__answer-area"
          >
            <el-radio-group v-model="answer" class="choice-group">
              <el-radio
                v-for="opt in challenge.question.options"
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
            v-else-if="challenge.question.type === 'true-false'"
            class="challenge-detail-page__answer-area"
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
          <div
            v-else-if="challenge.question.type === 'code'"
            class="challenge-detail-page__answer-area"
          >
            <CodeEditor v-model="code" :readonly="false" />
          </div>

          <!-- Submit -->
          <div class="challenge-detail-page__actions">
            <el-button v-if="challenge.hints.length > 0" text @click="showHints = !showHints">
              <el-icon><QuestionFilled /></el-icon>
              {{ showHints ? '收起提示' : '查看提示' }}
            </el-button>
            <el-button
              type="primary"
              size="large"
              :disabled="!canSubmit || submitting"
              :loading="submitting"
              class="challenge-detail-page__submit"
              @click="handleSubmit"
            >
              {{ submitting ? '提交中...' : '提交挑战' }}
            </el-button>
          </div>

          <!-- Hints -->
          <el-collapse-transition>
            <div v-if="showHints" class="challenge-detail-page__hints">
              <div
                v-for="(hint, index) in challenge.hints"
                :key="index"
                class="challenge-detail-page__hint"
              >
                <span class="challenge-detail-page__hint-index">{{ index + 1 }}</span>
                <span class="challenge-detail-page__hint-text">{{ hint }}</span>
              </div>
            </div>
          </el-collapse-transition>
        </div>
      </div>
    </template>

    <EmptyState v-else description="挑战不存在" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, CircleCheck, CircleClose, QuestionFilled } from '@element-plus/icons-vue'
import { getChallengeDetail, submitChallenge } from '@/api/modules/level'
import CodeEditor from '@/components/level/CodeEditor.vue'
import EmptyState from '@/components/EmptyState/index.vue'

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const submitting = ref(false)
const showHints = ref(false)
const answer = ref('')
const code = ref('')
const challenge = ref<Challenge | null>(null)

const questionTypeTag = computed(() => {
  switch (challenge.value?.question.type) {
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
  switch (challenge.value?.question.type) {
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
  switch (challenge.value?.difficulty) {
    case 'medium':
      return 'warning'
    case 'hard':
      return 'danger'
    case 'extreme':
      return 'primary'
    default:
      return 'info'
  }
})

const difficultyLabel = computed(() => {
  switch (challenge.value?.difficulty) {
    case 'medium':
      return '中等'
    case 'hard':
      return '困难'
    case 'extreme':
      return '极限'
    default:
      return '未知'
  }
})

const canSubmit = computed(() => {
  if (!challenge.value) return false
  if (challenge.value.question.type === 'code') return !!code.value.trim()
  return !!answer.value
})

function goBack() {
  router.push({ name: 'StudentChallenges' })
}

async function handleSubmit() {
  if (!challenge.value) return

  submitting.value = true
  try {
    const { data } = await submitChallenge({
      levelId: challenge.value.id,
      type: challenge.value.question.type,
      answer: challenge.value.question.type !== 'code' ? answer.value : undefined,
      code: challenge.value.question.type === 'code' ? code.value : undefined,
    })
    const unlocked = data.data.unlockedBadges ?? []
    const verdict = data.data.correct ? '挑战成功！' : '挑战失败'
    ElMessage.success(
      unlocked.length
        ? `${verdict} 解锁徽章：${unlocked.map((badge) => badge.name).join('、')}`
        : verdict,
    )
    router.push({
      name: 'StudentLevelResult',
      params: { id: challenge.value.id },
      query: {
        score: String(data.data.score),
        maxScore: String(data.data.maxScore),
        correct: String(data.data.correct),
        feedback: data.data.feedback,
        // 结果页据此判断「重新作答 / 返回」该回挑战还是基础关卡
        from: 'challenge',
      },
    })
  } catch {
    ElMessage.error('提交失败，请重试')
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  const id = route.params.id as string
  try {
    const { data } = await getChallengeDetail(id)
    challenge.value = data.data
    if (challenge.value?.question.type === 'code' && challenge.value.question.codeTemplate) {
      code.value = challenge.value.question.codeTemplate
    }
  } finally {
    loading.value = false
  }
})
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.challenge-detail-page {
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
    border-top: 3px solid $color-challenge;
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
    color: $color-challenge;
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

  &__submit {
    background-color: $color-challenge;
    border-color: $color-challenge;

    &:hover {
      opacity: 0.9;
    }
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
    background: rgba($color-challenge, 0.1);
    color: $color-challenge;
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
    border-color: $color-challenge !important;
  }

  &.is-checked {
    border-color: $color-challenge !important;
    background: rgba($color-challenge, 0.04) !important;
  }
}

.choice-item__label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: rgba($color-challenge, 0.1);
  color: $color-challenge;
  font-size: 12px;
  font-weight: 700;
  margin-right: $spacing-sm;
}

.choice-item__text {
  font-size: 14px;
}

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
    border-color: $color-challenge !important;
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
