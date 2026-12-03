<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { User, Lock, Right } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { getLastUsername } from '@/utils/storage'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

const formRef = ref<FormInstance>()
const loggingIn = ref(false)

const form = reactive({
  username: getLastUsername(),
  password: '',
})

const rules: FormRules = {
  username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

/** 根据角色返回默认跳转路径 */
function getRedirectPath(role: string): string {
  switch (role) {
    case 'student':
      return '/student/levels'
    case 'teacher':
      return '/teacher/dashboard'
    case 'leader':
      return '/leader/course-material'
    default:
      return '/'
  }
}

async function handleLogin() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loggingIn.value = true
  try {
    // Authenticate against the backend.
    await authStore.login({
      username: form.username,
      password: form.password,
    })

    const role = authStore.role
    ElMessage.success(`欢迎回来，${authStore.user?.realName}`)

    // 根据用户身份自动跳转
    const redirect = (route.query.redirect as string) || getRedirectPath(role)
    router.push(redirect)
  } catch (err) {
    ElMessage.error((err as Error)?.message || '账号或密码错误，请重试')
  } finally {
    loggingIn.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <!-- Decorative background -->
    <div class="login-page__bg">
      <div class="login-page__orb login-page__orb--1" />
      <div class="login-page__orb login-page__orb--2" />
      <div class="login-page__grid" />
    </div>

    <div class="login-card">
      <!-- Brand -->
      <div class="login-card__brand">
        <div class="login-card__logo">
          <span class="login-card__logo-text">元</span>
        </div>
        <h1 class="login-card__title">元·智体</h1>
        <p class="login-card__subtitle">关于智能体的智能体</p>
      </div>

      <!-- Login form -->
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="large"
        class="login-card__form"
        @keyup.enter="handleLogin"
      >
        <el-form-item prop="username">
          <el-input
            v-model="form.username"
            placeholder="请输入账号"
            :prefix-icon="User"
            clearable
          />
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            :prefix-icon="Lock"
            show-password
          />
        </el-form-item>
      </el-form>

      <!-- Single login button -->
      <el-button
        type="primary"
        size="large"
        :loading="loggingIn"
        class="login-card__login-btn"
        @click="handleLogin"
      >
        <el-icon v-if="!loggingIn"><Right /></el-icon>
        {{ loggingIn ? '登录中...' : '登 录' }}
      </el-button>

      <div class="login-card__footer">
        <span class="login-card__footer-text">全本地部署 · 数据安全保障</span>
        <span class="login-card__hint">
          同一浏览器可同时登录多个账号：登录后从右上角账号菜单切换，或在新标签页登录另一个账号
        </span>
      </div>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.login-page {
  @include flex-center;

  position: relative;
  min-height: 100vh;
  overflow: hidden;
  background: linear-gradient(135deg, #1e3a5f 0%, #2c5282 50%, #1e3a5f 100%);

  &__bg {
    position: absolute;
    inset: 0;
    overflow: hidden;
  }

  &__orb {
    position: absolute;
    border-radius: 50%;
    filter: blur(60px);
    opacity: 0.4;

    &--1 {
      width: 320px;
      height: 320px;
      background: rgba(64, 158, 255, 0.5);
      top: -100px;
      right: -60px;
      animation: orb-float 9s ease-in-out infinite;
    }

    &--2 {
      width: 280px;
      height: 280px;
      background: rgba(124, 58, 237, 0.45);
      bottom: -80px;
      left: -40px;
      animation: orb-float 11s ease-in-out infinite reverse;
    }
  }

  &__grid {
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(255, 255, 255, 0.04) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 255, 255, 0.04) 1px, transparent 1px);
    background-size: 40px 40px;
    mask-image: radial-gradient(ellipse at center, rgba(0, 0, 0, 0.8), transparent 75%);
  }
}

.login-card {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 400px;
  background: rgba(255, 255, 255, 0.98);
  backdrop-filter: blur(20px);
  border-radius: $radius-lg;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.25);
  padding: $spacing-2xl $spacing-xl $spacing-xl;

  &__brand {
    text-align: center;
    margin-bottom: $spacing-xl;
  }

  &__logo {
    @include flex-center;

    width: 56px;
    height: 56px;
    margin: 0 auto $spacing-md;
    border-radius: $radius-md;
    background: linear-gradient(135deg, #409eff, #7c3aed);
    box-shadow: 0 6px 18px rgba(64, 158, 255, 0.35);
  }

  &__logo-text {
    font-size: 28px;
    font-weight: 800;
    color: #fff;
  }

  &__title {
    font-size: 26px;
    font-weight: 800;
    color: $color-text-primary;
    margin: 0 0 $spacing-xs;
    letter-spacing: 1px;
  }

  &__subtitle {
    font-size: 13px;
    color: $color-text-secondary;
    margin: 0;
  }

  &__form {
    margin-bottom: $spacing-lg;

    :deep(.el-form-item) {
      margin-bottom: $spacing-md;
    }

    :deep(.el-input__wrapper) {
      border-radius: $radius-md;
      padding: 4px 12px;
    }
  }

  &__login-btn {
    width: 100%;
    height: 48px;
    font-size: 16px;
    font-weight: 600;
    letter-spacing: 4px;
    background: linear-gradient(135deg, #409eff, #7c3aed);
    border: none;
    box-shadow: 0 4px 14px rgba(64, 158, 255, 0.35);

    &:hover {
      opacity: 0.92;
      transform: translateY(-1px);
      box-shadow: 0 6px 18px rgba(64, 158, 255, 0.45);
    }

    :deep(.el-icon) {
      margin-right: $spacing-xs;
    }
  }

  &__footer {
    display: flex;
    flex-direction: column;
    gap: $spacing-xs;
    text-align: center;
    margin-top: $spacing-lg;
  }

  &__footer-text {
    font-size: 12px;
    color: $color-text-placeholder;
  }

  &__hint {
    font-size: 12px;
    line-height: 1.5;
    color: $color-text-secondary;
  }
}

@keyframes orb-float {
  0%,
  100% {
    transform: translate(0, 0);
  }
  50% {
    transform: translate(24px, -18px);
  }
}
</style>
