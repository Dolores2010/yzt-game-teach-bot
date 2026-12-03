<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()

function goHome() {
  router.push('/')
}
</script>

<template>
  <div class="error-page">
    <div class="error-page__content">
      <h1 class="error-page__code">404</h1>
      <h2 class="error-page__title">页面不存在</h2>
      <p class="error-page__description">您访问的页面不存在</p>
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

  &__code {
    font-size: 96px;
    font-weight: 700;
    color: $color-text-placeholder;
    margin: 0 0 $spacing-sm;
    line-height: 1;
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
