import type { RouteRecordRaw } from 'vue-router'
import LeaderLayout from '@/layouts/LeaderLayout/index.vue'

const leaderRoutes: RouteRecordRaw[] = [
  {
    path: '/leader',
    component: LeaderLayout,
    meta: { requiresAuth: true, roles: ['leader'] },
    redirect: '/leader/course-material',
    children: [
      {
        path: 'course-material',
        name: 'LeaderCourseMaterial',
        component: () => import('@/views/leader/course-material/index.vue'),
        meta: { requiresAuth: true, roles: ['leader'], title: '课程资料' },
      },
      {
        path: 'level-config',
        name: 'LeaderLevelConfig',
        component: () => import('@/views/leader/level-config/index.vue'),
        meta: { requiresAuth: true, roles: ['leader'], title: '关卡配置' },
      },
      {
        path: 'level-config/edit/:id',
        name: 'LeaderLevelConfigEdit',
        component: () => import('@/views/leader/level-config/edit.vue'),
        meta: { requiresAuth: true, roles: ['leader'], title: '编辑关卡' },
      },
      {
        path: 'level-config/create',
        name: 'LeaderLevelConfigCreate',
        component: () => import('@/views/leader/level-config/edit.vue'),
        meta: { requiresAuth: true, roles: ['leader'], title: '创建关卡' },
      },
      {
        path: 'team',
        name: 'LeaderTeam',
        component: () => import('@/views/leader/team-manage/index.vue'),
        meta: { requiresAuth: true, roles: ['leader'], title: '教师团队' },
      },
    ],
  },
]

export default leaderRoutes
