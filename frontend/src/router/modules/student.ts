import type { RouteRecordRaw } from 'vue-router'
import StudentLayout from '@/layouts/StudentLayout/index.vue'

const studentRoutes: RouteRecordRaw[] = [
  {
    path: '/student',
    component: StudentLayout,
    meta: { requiresAuth: true, roles: ['student'] },
    redirect: '/student/levels',
    children: [
      {
        path: 'levels',
        name: 'StudentLevels',
        component: () => import('@/views/student/level/index.vue'),
        meta: { requiresAuth: true, roles: ['student'], title: '关卡列表' },
      },
      {
        path: 'levels/:id',
        name: 'StudentLevelDetail',
        component: () => import('@/views/student/level/detail.vue'),
        meta: { requiresAuth: true, roles: ['student'], title: '关卡详情' },
      },
      {
        path: 'levels/:id/result',
        name: 'StudentLevelResult',
        component: () => import('@/views/student/level/result.vue'),
        meta: { requiresAuth: true, roles: ['student'], title: '关卡结果' },
      },
      {
        path: 'challenges',
        name: 'StudentChallenges',
        component: () => import('@/views/student/challenge/index.vue'),
        meta: { requiresAuth: true, roles: ['student'], title: '隐藏挑战' },
      },
      {
        path: 'challenges/:id',
        name: 'StudentChallengeDetail',
        component: () => import('@/views/student/challenge/detail.vue'),
        meta: { requiresAuth: true, roles: ['student'], title: '挑战详情' },
      },
      {
        path: 'badges',
        name: 'StudentBadges',
        component: () => import('@/views/student/badge/index.vue'),
        meta: { requiresAuth: true, roles: ['student'], title: '徽章中心' },
      },
      {
        path: 'rag',
        name: 'StudentRag',
        component: () => import('@/views/student/rag/index.vue'),
        meta: { requiresAuth: true, roles: ['student'], title: '课堂小助手' },
      },
    ],
  },
]

export default studentRoutes
