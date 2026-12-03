<template>
  <div class="page-container level-result-page">
    <div class="level-result-page__card common-card">
      <!-- Result icon -->
      <div class="level-result-page__icon" :class="iconClass">
        <el-icon :size="72">
          <CircleCheck v-if="isCorrect" />
          <CircleClose v-else />
        </el-icon>
      </div>

      <h1 class="level-result-page__verdict" :class="iconClass">
        {{ isCorrect ? '回答正确' : '回答错误' }}
      </h1>

      <p v-if="feedback" class="level-result-page__feedback">{{ feedback }}</p>

      <div v-if="!isCorrect" class="level-result-page__tip">
        💡 别灰心，仔细回顾知识点再试一次吧！
      </div>

      <div class="level-result-page__actions">
        <el-button v-if="!isCorrect" type="primary" @click="handleRetry"> 重新作答 </el-button>
        <el-button :type="isCorrect ? 'primary' : 'default'" @click="handleBack">
          {{ isCorrect ? (fromChallenge ? '返回挑战列表' : '继续闯关') : '返回列表' }}
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { CircleCheck, CircleClose } from '@element-plus/icons-vue'

const route = useRoute()
const router = useRouter()

const isCorrect = route.query.correct === 'true'
const feedback = (route.query.feedback as string) || ''
/** 本次结果来自隐藏挑战还是基础关卡（由提交方通过 query.from 传入） */
const fromChallenge = route.query.from === 'challenge'

const iconClass = computed(() =>
  isCorrect ? 'level-result-page--success' : 'level-result-page--fail',
)

function handleRetry() {
  const id = route.params.id as string
  // 隐藏题必须回挑战详情：/api/levels/{id} 只认基础关卡，
  // 用挑战 id 走基础关卡路由会报「关卡不存在」(4004)。
  router.push({
    name: fromChallenge ? 'StudentChallengeDetail' : 'StudentLevelDetail',
    params: { id },
  })
}

function handleBack() {
  router.push({ name: fromChallenge ? 'StudentChallenges' : 'StudentLevels' })
}
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.level-result-page {
  display: flex;
  justify-content: center;
  padding-top: $spacing-2xl;

  &__card {
    text-align: center;
    max-width: 440px;
    width: 100%;
  }

  &__icon {
    margin-bottom: $spacing-lg;

    &.level-result-page--success {
      color: $color-success;
      animation: bounce-in 0.5s ease;
    }

    &.level-result-page--fail {
      color: $color-danger;
      animation: shake 0.4s ease;
    }
  }

  &__verdict {
    font-size: 28px;
    font-weight: 700;
    margin: 0 0 $spacing-md;

    &.level-result-page--success {
      color: $color-success;
    }

    &.level-result-page--fail {
      color: $color-danger;
    }
  }

  &__feedback {
    font-size: 14px;
    color: $color-text-secondary;
    margin: 0 0 $spacing-md;
    line-height: 1.6;
  }

  &__tip {
    font-size: 13px;
    color: $color-text-secondary;
    padding: $spacing-sm $spacing-md;
    background: $color-bg-page;
    border-radius: $radius-md;
    margin-bottom: $spacing-lg;
  }

  &__actions {
    display: flex;
    justify-content: center;
    gap: $spacing-md;
  }
}

@keyframes bounce-in {
  0% {
    transform: scale(0.3);
    opacity: 0;
  }
  50% {
    transform: scale(1.1);
  }
  100% {
    transform: scale(1);
    opacity: 1;
  }
}

@keyframes shake {
  0%,
  100% {
    transform: translateX(0);
  }
  20% {
    transform: translateX(-8px);
  }
  40% {
    transform: translateX(8px);
  }
  60% {
    transform: translateX(-4px);
  }
  80% {
    transform: translateX(4px);
  }
}
</style>
