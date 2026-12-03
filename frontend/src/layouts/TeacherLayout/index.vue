<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { DataAnalysis, EditPen, CopyDocument, User, AlarmClock } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { useTermStore } from '@/stores/term'
import TermSwitcher from '@/components/TermSwitcher/index.vue'
import NoticeBell from '@/components/NoticeBell/index.vue'
import AccountSwitcher from '@/components/AccountSwitcher/index.vue'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()
const termStore = useTermStore()

/** 学期切换后自增，作为 router-view 的 key 强制重挂载以重新拉取本学期数据 */
const viewKey = ref(0)

function handleTermChange() {
  viewKey.value += 1
}

const userRole = computed(() => authStore.role)
const isLeader = computed(() => userRole.value === 'leader')

const isSidebarCollapsed = defineModel<boolean>('collapsed', { default: false })

const activeMenu = computed(() => {
  const path = route.path
  if (path.startsWith('/teacher/dashboard')) return '/teacher/dashboard'
  if (path.startsWith('/teacher/grading')) return '/teacher/grading'
  if (path.startsWith('/teacher/patrol')) return '/teacher/patrol'
  if (path.startsWith('/teacher/plagiarism')) return '/teacher/plagiarism'
  if (path.startsWith('/teacher/students')) return '/teacher/students'
  return path
})

const menuItems = [
  { index: '/teacher/dashboard', title: '学情看板', icon: DataAnalysis },
  { index: '/teacher/grading', title: '作业批阅', icon: EditPen },
  { index: '/teacher/patrol', title: '每日巡检', icon: AlarmClock },
  { index: '/teacher/plagiarism', title: '作业查重', icon: CopyDocument },
  { index: '/teacher/students', title: '学生管理', icon: User },
]

function handleMenuSelect(index: string) {
  router.push(index)
}
</script>

<template>
  <el-container class="teacher-layout">
    <el-aside :width="isSidebarCollapsed ? '64px' : '200px'" class="teacher-layout__aside">
      <div class="teacher-layout__logo">
        <span v-if="!isSidebarCollapsed" class="teacher-layout__logo-text">元·智体</span>
        <span v-else class="teacher-layout__logo-text teacher-layout__logo-text--collapsed"
          >元</span
        >
      </div>
      <el-menu
        :default-active="activeMenu"
        :collapse="isSidebarCollapsed"
        :collapse-transition="false"
        class="teacher-layout__menu"
        @select="handleMenuSelect"
      >
        <el-menu-item v-for="item in menuItems" :key="item.index" :index="item.index">
          <el-icon><component :is="item.icon" /></el-icon>
          <template #title>{{ item.title }}</template>
        </el-menu-item>

        <!-- Leader link (only visible for leaders) -->
        <el-menu-item
          v-if="isLeader"
          index="/leader/course-material"
          class="teacher-layout__leader-link"
        >
          <el-icon
            ><svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
              <path
                d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"
              /></svg
          ></el-icon>
          <template #title>组长管理</template>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container class="teacher-layout__main-container">
      <el-header class="teacher-layout__header" height="60px">
        <div class="teacher-layout__header-left">
          <el-icon
            class="teacher-layout__collapse-btn"
            @click="isSidebarCollapsed = !isSidebarCollapsed"
          >
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
              <path d="M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z" />
            </svg>
          </el-icon>
        </div>
        <div class="teacher-layout__header-right">
          <NoticeBell :key="termStore.selectedTermId" />
          <TermSwitcher @change="handleTermChange" />
          <AccountSwitcher />
        </div>
      </el-header>

      <el-main class="teacher-layout__main">
        <router-view :key="viewKey" />
      </el-main>
    </el-container>
  </el-container>
</template>

<style lang="scss" scoped>
.teacher-layout {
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

  &__leader-link {
    margin-top: $spacing-md;
    border-top: 1px solid $color-divider;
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
