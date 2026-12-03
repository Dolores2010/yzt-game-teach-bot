import type { Router } from 'vue-router'
import { getToken } from '@/utils/storage'
import { useAuthStore } from '@/stores/auth'

export function setupRouterGuards(router: Router) {
  router.beforeEach((to, _from, next) => {
    // 1. If route doesn't require auth, allow
    if (to.meta.requiresAuth !== true) {
      next()
      return
    }

    // 2. If no token, redirect to login
    const token = getToken()
    if (!token) {
      next({
        path: '/login',
        query: { redirect: to.fullPath },
      })
      return
    }

    // 3. If route has roles restriction, check user's role
    const requiredRoles = to.meta.roles as string[] | undefined
    if (requiredRoles && requiredRoles.length > 0) {
      const authStore = useAuthStore()
      if (!requiredRoles.includes(authStore.role)) {
        next({ path: '/error/403' })
        return
      }
    }

    // 4. Otherwise allow
    next()
  })
}
