import { defineStore } from 'pinia'
import {
  login as loginApi,
  logout as logoutApi,
  getUserInfo as getUserInfoApi,
} from '@/api/modules/user'
import {
  createAccountSession,
  getActiveAccount,
  getToken,
  getUser,
  removeActiveAccount,
  setUser,
  switchAccount,
} from '@/utils/storage'

interface AuthState {
  token: string | null
  user: User | null
  role: string
}

export const useAuthStore = defineStore('auth', {
  state: (): AuthState => ({
    token: getToken(),
    user: getUser(),
    role: getUser()?.role ?? '',
  }),

  getters: {
    isLoggedIn: (state): boolean => !!state.token && !!state.user,
    currentRole: (state): string => state.role,
  },

  actions: {
    async login(payload: LoginPayload) {
      const { data } = await loginApi(payload)
      const result = data.data

      this.token = result.token
      this.user = result.user
      this.role = result.user.role

      // 写入多账号池，并把本标签页绑定到该账号（其它标签页不受影响）
      createAccountSession(result.token, result.user)
    },

    /**
     * 切换本标签页使用的账号。
     *
     * 只改 sessionStorage 中的当前账号标识，不动账号池里其它账号的 token，
     * 因此另一个标签页里登录的教师 / 学生不会被顶掉。
     * 返回是否切换成功（账号可能已在其他标签页被退出）。
     */
    switchTo(accountId: string): boolean {
      if (!switchAccount(accountId)) return false
      const account = getActiveAccount()
      if (!account) return false

      this.token = account.token
      this.user = account.user
      this.role = account.user.role
      return true
    },

    async logout() {
      try {
        await logoutApi()
      } finally {
        this.token = null
        this.user = null
        this.role = ''

        // 只退出当前标签页的账号；账号池中的其他账号保留，可随时切回
        removeActiveAccount()
      }
    },

    async getUserInfo() {
      const { data } = await getUserInfoApi()
      const user = data.data

      this.user = user
      this.role = user.role

      setUser(user)
    },
  },
})
