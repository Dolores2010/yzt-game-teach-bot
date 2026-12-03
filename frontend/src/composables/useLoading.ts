import { ref } from 'vue'

export function useLoading(initialValue = false) {
  const loading = ref(initialValue)

  async function withLoading<T>(fn: () => Promise<T>): Promise<T> {
    loading.value = true
    try {
      return await fn()
    } finally {
      loading.value = false
    }
  }

  return {
    loading,
    withLoading,
  }
}
