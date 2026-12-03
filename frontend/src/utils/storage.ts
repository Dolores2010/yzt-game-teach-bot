import { TOKEN_KEY, USER_KEY, TERM_KEY } from '@/constants/common'

/**
 * 多账号会话存储。
 *
 * 设计目标：同一个浏览器里可以同时登录多个账号（不同标签页各用一个），
 * 互不覆盖 token / 用户 / 学期视角。
 *
 * - **账号池**：`yzt_accounts`（localStorage）以 userId 为键保存多个账号的
 *   token 与用户信息。刷新、切标签页都不会丢；退出只删当前账号。
 * - **当前账号**：`yzt_active_account`（sessionStorage）由每个标签页各自持有，
 *   所以 A 标签页登录教师、B 标签页登录学生时互不影响。
 * - **学期视角**：`yzt_term`（sessionStorage）同样是标签页级——教师在一个
 *   标签页看历史学期，另一个标签页仍可看当前学期。
 *
 * 旧版本只有单账号（token/user/term 都在 localStorage）。首次加载时自动
 * 迁移为一个账号并清掉旧键，用户无感。
 */
const ACCOUNTS_KEY = 'yzt_accounts'
const ACTIVE_ACCOUNT_KEY = 'yzt_active_account'
const LAST_USERNAME_KEY = 'yzt_last_username'

export interface StoredAccount {
  token: string
  user: User
  updatedAt: number
}

type AccountMap = Record<string, StoredAccount>

/** 从 localStorage 获取值，自动 JSON 反序列化 */
export function getStorage<T = unknown>(key: string): T | null {
  const raw = localStorage.getItem(key)
  if (raw === null) {
    return null
  }
  try {
    return JSON.parse(raw) as T
  } catch {
    return raw as unknown as T
  }
}

/** 向 localStorage 设置值，自动 JSON 序列化 */
export function setStorage(key: string, value: unknown): void {
  localStorage.setItem(key, JSON.stringify(value))
}

/** 从 localStorage 移除指定 key */
export function removeStorage(key: string): void {
  localStorage.removeItem(key)
}

/** 解析 JWT 过期时间（毫秒）；无法解析返回 null。仅用于清理本地过期账号。 */
function tokenExpiry(token: string): number | null {
  const payload = token.split('.')[1]
  if (!payload) return null
  try {
    const base64 = payload.replace(/-/g, '+').replace(/_/g, '/')
    const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4)
    const data = JSON.parse(atob(padded)) as { exp?: number }
    return typeof data.exp === 'number' ? data.exp * 1000 : null
  } catch {
    return null
  }
}

function readAccounts(): AccountMap {
  const raw = getStorage<AccountMap>(ACCOUNTS_KEY)
  if (!raw || typeof raw !== 'object') return {}
  const now = Date.now()
  const accounts: AccountMap = {}
  for (const [id, account] of Object.entries(raw)) {
    if (!account || typeof account.token !== 'string' || !account.user) continue
    const exp = tokenExpiry(account.token)
    if (exp !== null && exp <= now) continue // 过期账号不再展示，避免切换后立刻 401
    accounts[id] = account
  }
  return accounts
}

function writeAccounts(accounts: AccountMap): void {
  setStorage(ACCOUNTS_KEY, accounts)
}

/**
 * 旧版单账号迁移：localStorage 的 token/user/term → 账号池 + 本标签页会话。
 * 幂等，多次调用无副作用。
 */
function migrateLegacySession(): void {
  const legacyToken = getStorage<string>(TOKEN_KEY)
  const legacyUser = getStorage<User>(USER_KEY)
  const accounts = readAccounts()

  if (legacyToken && legacyUser?.id && !accounts[legacyUser.id]) {
    accounts[legacyUser.id] = {
      token: legacyToken,
      user: legacyUser,
      updatedAt: Date.now(),
    }
    writeAccounts(accounts)
  }
  if (legacyToken || legacyUser) {
    removeStorage(TOKEN_KEY)
    removeStorage(USER_KEY)
  }

  const legacyTerm = getStorage<string>(TERM_KEY)
  if (legacyTerm) {
    if (!sessionStorage.getItem(TERM_KEY)) {
      sessionStorage.setItem(TERM_KEY, JSON.stringify(legacyTerm))
    }
    removeStorage(TERM_KEY)
  }

  if (!sessionStorage.getItem(ACTIVE_ACCOUNT_KEY) && accounts[legacyUser?.id ?? '']) {
    sessionStorage.setItem(ACTIVE_ACCOUNT_KEY, legacyUser!.id)
  }
}

migrateLegacySession()

/** 当前标签页绑定的账号 ID（未登录返回 null） */
export function getActiveAccountId(): string | null {
  return sessionStorage.getItem(ACTIVE_ACCOUNT_KEY)
}

/** 当前标签页的账号实体；账号已被退出或 token 过期时返回 null */
export function getActiveAccount(): StoredAccount | null {
  const id = getActiveAccountId()
  if (!id) return null
  const account = readAccounts()[id]
  if (!account) return null
  const exp = tokenExpiry(account.token)
  if (exp !== null && exp <= Date.now()) return null
  return account
}

/**
 * 登录成功后写入账号池，并把本标签页切到该账号。
 * 同一账号重复登录时更新 token，不产生重复条目。
 */
export function createAccountSession(token: string, user: User): void {
  const accounts = readAccounts()
  accounts[user.id] = { token, user, updatedAt: Date.now() }
  writeAccounts(accounts)
  sessionStorage.setItem(ACTIVE_ACCOUNT_KEY, user.id)
  setStorage(LAST_USERNAME_KEY, user.username)
}

/** 切换本标签页使用的账号（其它标签页不受影响）。 */
export function switchAccount(accountId: string): boolean {
  if (!readAccounts()[accountId]) return false
  sessionStorage.setItem(ACTIVE_ACCOUNT_KEY, accountId)
  return true
}

/** 账号列表（供切换器展示；不暴露 token）。 */
export function listAccounts(): Array<{ id: string; user: User; active: boolean }> {
  const activeId = getActiveAccountId()
  return Object.entries(readAccounts())
    .map(([id, account]) => ({ id, user: account.user, active: id === activeId }))
    .sort((a, b) => Number(b.active) - Number(a.active))
}

/** 从账号池移除指定账号；若它正是本标签页账号，同时清空当前会话。 */
export function removeAccount(accountId: string): boolean {
  const accounts = readAccounts()
  if (!accounts[accountId]) return false
  delete accounts[accountId]
  writeAccounts(accounts)
  if (getActiveAccountId() === accountId) {
    sessionStorage.removeItem(ACTIVE_ACCOUNT_KEY)
    removeTermId()
  }
  return true
}

/** 退出当前标签页的账号：只从账号池移除这一个，其他账号照常可用。 */
export function removeActiveAccount(): void {
  const id = getActiveAccountId()
  if (id) {
    const accounts = readAccounts()
    delete accounts[id]
    writeAccounts(accounts)
  }
  sessionStorage.removeItem(ACTIVE_ACCOUNT_KEY)
  removeTermId()
}

/** 获取 Token（当前标签页账号） */
export function getToken(): string | null {
  return getActiveAccount()?.token ?? null
}

/** 更新当前账号的 Token */
export function setToken(token: string): void {
  const id = getActiveAccountId()
  if (!id) return
  const accounts = readAccounts()
  if (!accounts[id]) return
  accounts[id] = { ...accounts[id], token, updatedAt: Date.now() }
  writeAccounts(accounts)
}

/** 移除当前账号（兼容旧调用，等同 removeActiveAccount） */
export function removeToken(): void {
  removeActiveAccount()
}

/** 获取用户信息（当前标签页账号） */
export function getUser<T = User>(): T | null {
  return (getActiveAccount()?.user as T | undefined) ?? null
}

/** 更新当前账号的用户信息 */
export function setUser(user: unknown): void {
  const id = getActiveAccountId()
  if (!id) return
  const accounts = readAccounts()
  if (!accounts[id]) return
  accounts[id] = {
    ...accounts[id],
    user: user as User,
    updatedAt: Date.now(),
  }
  writeAccounts(accounts)
}

/** 移除用户信息（等同退出当前账号） */
export function removeUser(): void {
  removeActiveAccount()
}

/** 登录页回填上次使用的账号名 */
export function getLastUsername(): string {
  return getStorage<string>(LAST_USERNAME_KEY) ?? ''
}

/**
 * 获取当前标签页选中的学期 ID。
 * 请求拦截器据此注入 X-Term-Id，故直接读 storage 而非 Pinia，避免循环依赖。
 */
export function getTermId(): string | null {
  const raw = sessionStorage.getItem(TERM_KEY)
  if (raw === null) return null
  try {
    return JSON.parse(raw) as string
  } catch {
    return raw
  }
}

/** 设置当前标签页的学期 ID */
export function setTermId(termId: string): void {
  sessionStorage.setItem(TERM_KEY, JSON.stringify(termId))
}

/** 移除当前标签页的学期选择（退出登录时清理） */
export function removeTermId(): void {
  sessionStorage.removeItem(TERM_KEY)
}
