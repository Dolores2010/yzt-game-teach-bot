<script setup lang="ts">
import { useRouter } from 'vue-router'
import { WarningFilled } from '@element-plus/icons-vue'

const router = useRouter()

function goHome() {
  router.push('/')
}
</script>

<template>
  <div class="error-page">
    <div class="error-page__content">
      <el-icon class="error-page__icon" :size="72">
        <WarningFilled />
      </el-icon>
      <h1 class="error-page__title">服务异常</h1>
      <p class="error-page__description">服务器开小差了，请稍后再试</p>
      <el-button type="primary" size="large" @click="goHome">返回首页</el-button>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.error-page {
  @include flex-center;

  min-height: 100vh;
  background: $color-bg-page;

  &__content {
    text-align: center;
  }

  &__icon {
    color: $color-danger;
    margin-bottom: $spacing-lg;
  }

  &__title {
    font-size: 24px;
    font-weight: 600;
    color: $color-text-primary;
    margin: 0 0 $spacing-md;
  }

  &__description {
    font-size: 14px;
    color: $color-text-secondary;
    margin: 0 0 $spacing-xl;
  }
}
</style>
