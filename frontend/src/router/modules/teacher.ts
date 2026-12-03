import type { RouteRecordRaw } from 'vue-router'
import TeacherLayout from '@/layouts/TeacherLayout/index.vue'

const teacherRoutes: RouteRecordRaw[] = [
  {
    path: '/teacher',
    component: TeacherLayout,
    meta: { requiresAuth: true, roles: ['teacher', 'leader'] },
    redirect: '/teacher/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'TeacherDashboard',
        component: () => import('@/views/teacher/dashboard/index.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '学情看板' },
      },
      {
        path: 'grading',
        name: 'TeacherGrading',
        component: () => import('@/views/teacher/grading/index.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '作业批阅' },
      },
      {
        path: 'grading/:id',
        name: 'TeacherGradingDetail',
        component: () => import('@/views/teacher/grading/detail.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '批阅详情' },
      },
      {
        path: 'patrol',
        name: 'TeacherPatrol',
        component: () => import('@/views/teacher/patrol/index.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '每日巡检' },
      },
      {
        path: 'patrol/:runId',
        name: 'TeacherPatrolDetail',
        component: () => import('@/views/teacher/patrol/detail.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '巡检详情' },
      },
      {
        path: 'plagiarism',
        name: 'TeacherPlagiarism',
        component: () => import('@/views/teacher/plagiarism/index.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '作业查重' },
      },
      {
        path: 'plagiarism/report/:id',
        name: 'TeacherPlagiarismReport',
        component: () => import('@/views/teacher/plagiarism/report.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '查重详情' },
      },
      {
        path: 'students',
        name: 'TeacherStudents',
        component: () => import('@/views/teacher/student-manage/index.vue'),
        meta: { requiresAuth: true, roles: ['teacher', 'leader'], title: '学生管理' },
      },
    ],
  },
]

export default teacherRoutes
