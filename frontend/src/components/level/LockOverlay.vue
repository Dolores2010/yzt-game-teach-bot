<template>
  <Transition name="fade">
    <div v-if="visible" class="lock-overlay">
      <div class="lock-overlay__content">
        <el-icon class="lock-overlay__icon" :size="48">
          <Lock />
        </el-icon>
        <p class="lock-overlay__text">完成全部基础关卡后解锁</p>
      </div>
    </div>
  </Transition>
</template>

<script setup lang="ts">
import { Lock } from '@element-plus/icons-vue'

defineProps<{
  visible: boolean
}>()
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.lock-overlay {
  position: absolute;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  border-radius: $radius-md;
  z-index: 10;
  @include flex-center;
  backdrop-filter: blur(2px);

  &__content {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: $spacing-sm;
  }

  &__icon {
    color: rgba(255, 255, 255, 0.8);
  }

  &__text {
    color: rgba(255, 255, 255, 0.9);
    font-size: 14px;
    font-weight: 500;
    margin: 0;
    white-space: nowrap;
  }
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.25s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
