import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import { setupRouterGuards } from './guards'
import studentRoutes from './modules/student'
import teacherRoutes from './modules/teacher'
import leaderRoutes from './modules/leader'

// Static routes (no auth required)
const constantRoutes: RouteRecordRaw[] = [
  {
    path: '/',
    redirect: '/login',
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/login/index.vue'),
    meta: { title: '登录' },
  },
  {
    path: '/error/403',
    name: 'Error403',
    component: () => import('@/views/error/403.vue'),
    meta: { title: '无访问权限' },
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'Error404',
    component: () => import('@/views/error/404.vue'),
    meta: { title: '页面不存在' },
  },
]

// Merge all route modules
const asyncRoutes: RouteRecordRaw[] = [...studentRoutes, ...teacherRoutes, ...leaderRoutes]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [...constantRoutes, ...asyncRoutes],
  scrollBehavior(_to, _from, savedPosition) {
    if (savedPosition) {
      return savedPosition
    }
    return { top: 0 }
  },
})

// Register navigation guards
setupRouterGuards(router)

export default router
