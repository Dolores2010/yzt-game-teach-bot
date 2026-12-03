<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { Grid, Trophy, Medal, ChatDotRound } from '@element-plus/icons-vue'
import { useTermStore } from '@/stores/term'
import TermSwitcher from '@/components/TermSwitcher/index.vue'
import NoticeBell from '@/components/NoticeBell/index.vue'
import AccountSwitcher from '@/components/AccountSwitcher/index.vue'

const router = useRouter()
const route = useRoute()
const termStore = useTermStore()

/** 学期切换后自增，作为 router-view 的 key 强制重挂载以重新拉取本学期数据 */
const viewKey = ref(0)

function handleTermChange() {
  viewKey.value += 1
}

const isSidebarCollapsed = defineModel<boolean>('collapsed', { default: false })

const activeMenu = computed(() => {
  const path = route.path
  // Match the top-level menu item based on current path
  if (path.startsWith('/student/levels')) return '/student/levels'
  if (path.startsWith('/student/challenges')) return '/student/challenges'
  if (path.startsWith('/student/badges')) return '/student/badges'
  if (path.startsWith('/student/rag')) return '/student/rag'
  return path
})

const menuItems = [
  { index: '/student/levels', title: '关卡列表', icon: Grid },
  { index: '/student/challenges', title: '隐藏挑战', icon: Trophy },
  { index: '/student/badges', title: '徽章中心', icon: Medal },
  { index: '/student/rag', title: '课堂小助手', icon: ChatDotRound },
]

function handleMenuSelect(index: string) {
  router.push(index)
}
</script>

<template>
  <el-container class="student-layout">
    <el-aside :width="isSidebarCollapsed ? '64px' : '200px'" class="student-layout__aside">
      <div class="student-layout__logo">
        <span v-if="!isSidebarCollapsed" class="student-layout__logo-text">元·智体</span>
        <span v-else class="student-layout__logo-text student-layout__logo-text--collapsed"
          >元</span
        >
      </div>
      <el-menu
        :default-active="activeMenu"
        :collapse="isSidebarCollapsed"
        :collapse-transition="false"
        class="student-layout__menu"
        @select="handleMenuSelect"
      >
        <el-menu-item v-for="item in menuItems" :key="item.index" :index="item.index">
          <el-icon><component :is="item.icon" /></el-icon>
          <template #title>{{ item.title }}</template>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container class="student-layout__main-container">
      <el-header class="student-layout__header" height="60px">
        <div class="student-layout__header-left">
          <el-icon
            class="student-layout__collapse-btn"
            @click="isSidebarCollapsed = !isSidebarCollapsed"
          >
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
              <path d="M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z" />
            </svg>
          </el-icon>
        </div>
        <div class="student-layout__header-right">
          <NoticeBell :key="termStore.selectedTermId" />
          <TermSwitcher @change="handleTermChange" />
          <AccountSwitcher />
        </div>
      </el-header>

      <el-main class="student-layout__main">
        <router-view :key="viewKey" />
      </el-main>
    </el-container>
  </el-container>
</template>

<style lang="scss" scoped>
.student-layout {
  height: 100vh;
  overflow: hidden;

  &__aside {
    background: $color-bg-card;
    border-right: 1px solid $color-divider;
    transition: width 0.28s ease;
    overflow: hidden;
  }

  &__logo {
    @include flex-center;

    height: 60px;
    border-bottom: 1px solid $color-divider;
  }

  &__logo-text {
    font-size: 18px;
    font-weight: 700;
    color: $color-primary;
    white-space: nowrap;

    &--collapsed {
      font-size: 20px;
    }
  }

  &__menu {
    border-right: none;

    &:not(.el-menu--collapse) {
      width: 200px;
    }
  }

  &__main-container {
    flex-direction: column;
    overflow: hidden;
  }

  &__header {
    @include flex-between;

    background: $color-bg-card;
    border-bottom: 1px solid $color-divider;
    padding: 0 $spacing-lg;
  }

  &__header-left {
    display: flex;
    align-items: center;
  }

  &__collapse-btn {
    cursor: pointer;
    color: $color-text-secondary;
    transition: color 0.2s;

    &:hover {
      color: $color-primary;
    }
  }

  &__header-right {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
  }

  &__main {
    background: $color-bg-page;
    overflow-y: auto;
  }
}
</style>
