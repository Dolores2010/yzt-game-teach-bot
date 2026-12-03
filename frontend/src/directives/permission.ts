import type { Directive } from 'vue'
import { useAuthStore } from '@/stores/auth'

export const vPermission: Directive<HTMLElement, string | string[]> = {
  mounted(el, binding) {
    const authStore = useAuthStore()
    const requiredRoles = Array.isArray(binding.value) ? binding.value : [binding.value]
    if (!requiredRoles.includes(authStore.role)) {
      el.parentNode?.removeChild(el)
    }
  },
}
