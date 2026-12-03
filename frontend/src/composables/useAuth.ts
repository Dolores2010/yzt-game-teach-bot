import { computed } from 'vue'
import { useAuthStore } from '@/stores/auth'

export function useAuth() {
  const authStore = useAuthStore()

  const user = computed(() => authStore.user)
  const role = computed(() => authStore.role)
  const isLoggedIn = computed(() => authStore.isLoggedIn)
  const isStudent = computed(() => authStore.role === 'student')
  const isTeacher = computed(() => authStore.role === 'teacher')
  const isLeader = computed(() => authStore.role === 'leader')

  return {
    user,
    role,
    isLoggedIn,
    isStudent,
    isTeacher,
    isLeader,
  }
}
