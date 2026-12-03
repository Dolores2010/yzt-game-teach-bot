<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  DataAnalysis,
  EditPen,
  CopyDocument,
  User,
  AlarmClock,
  FolderOpened,
  Setting,
  Avatar,
} from '@element-plus/icons-vue'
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
  // Teacher items
  if (path.startsWith('/teacher/dashboard')) return '/teacher/dashboard'
  if (path.startsWith('/teacher/grading')) return '/teacher/grading'
  if (path.startsWith('/teacher/patrol')) return '/teacher/patrol'
  if (path.startsWith('/teacher/plagiarism')) return '/teacher/plagiarism'
  if (path.startsWith('/teacher/students')) return '/teacher/students'
  // Leader items
  if (path.startsWith('/leader/course-material')) return '/leader/course-material'
  if (path.startsWith('/leader/level-config')) return '/leader/level-config'
  if (path.startsWith('/leader/team')) return '/leader/team'
  return path
})

// Teacher menu items (shared with TeacherLayout)
const teacherMenuItems = [
  {
    index: '/teacher/dashboard',
    title: '学情看板',
    icon: DataAnalysis,
    roles: ['teacher', 'leader'],
  },
  { index: '/teacher/grading', title: '作业批阅', icon: EditPen, roles: ['teacher', 'leader'] },
  { index: '/teacher/patrol', title: '每日巡检', icon: AlarmClock, roles: ['teacher', 'leader'] },
  {
    index: '/teacher/plagiarism',
    title: '作业查重',
    icon: CopyDocument,
    roles: ['teacher', 'leader'],
  },
  { index: '/teacher/students', title: '学生管理', icon: User, roles: ['teacher', 'leader'] },
]

// Leader-only menu items
const leaderMenuItems = [
  { index: '/leader/course-material', title: '课程资料', icon: FolderOpened },
  { index: '/leader/level-config', title: '关卡配置', icon: Setting },
  { index: '/leader/team', title: '教师团队', icon: Avatar },
]

function handleMenuSelect(index: string) {
  router.push(index)
}
</script>

<template>
  <el-container class="leader-layout">
    <el-aside :width="isSidebarCollapsed ? '64px' : '200px'" class="leader-layout__aside">
      <div class="leader-layout__logo">
        <span v-if="!isSidebarCollapsed" class="leader-layout__logo-text">元·智体</span>
        <span v-else class="leader-layout__logo-text leader-layout__logo-text--collapsed">元</span>
      </div>
      <el-menu
        :default-active="activeMenu"
        :collapse="isSidebarCollapsed"
        :collapse-transition="false"
        class="leader-layout__menu"
        @select="handleMenuSelect"
      >
        <!-- Teacher section -->
        <el-menu-item
          v-for="item in teacherMenuItems"
          v-permission="item.roles"
          :key="item.index"
          :index="item.index"
        >
          <el-icon><component :is="item.icon" /></el-icon>
          <template #title>{{ item.title }}</template>
        </el-menu-item>

        <!-- Leader-only section -->
        <el-menu-item-group v-permission="'leader'">
          <template #title>
            <span v-if="!isSidebarCollapsed" class="leader-layout__group-title">课程组长</span>
          </template>
          <el-menu-item v-for="item in leaderMenuItems" :key="item.index" :index="item.index">
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.title }}</template>
          </el-menu-item>
        </el-menu-item-group>
      </el-menu>
    </el-aside>

    <el-container class="leader-layout__main-container">
      <el-header class="leader-layout__header" height="60px">
        <div class="leader-layout__header-left">
          <el-icon
            class="leader-layout__collapse-btn"
            @click="isSidebarCollapsed = !isSidebarCollapsed"
          >
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
              <path d="M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z" />
            </svg>
          </el-icon>
        </div>
        <div class="leader-layout__header-right">
          <NoticeBell :key="termStore.selectedTermId" />
          <TermSwitcher @change="handleTermChange" />
          <AccountSwitcher />
        </div>
      </el-header>

      <el-main class="leader-layout__main">
        <router-view :key="viewKey" />
      </el-main>
    </el-container>
  </el-container>
</template>

<style lang="scss" scoped>
.leader-layout {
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

  &__group-title {
    font-size: 12px;
    color: $color-text-secondary;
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
