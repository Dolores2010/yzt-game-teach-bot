import { useAuthStore } from '@/stores/auth'

export function usePermission() {
  const authStore = useAuthStore()

  function hasRole(role: string): boolean {
    return authStore.role === role
  }

  function hasAnyRole(roles: string[]): boolean {
    return roles.includes(authStore.role)
  }

  return {
    hasRole,
    hasAnyRole,
  }
}
