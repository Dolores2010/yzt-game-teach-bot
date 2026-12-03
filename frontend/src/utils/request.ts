import axios from 'axios'
import type { AxiosInstance, InternalAxiosRequestConfig, AxiosResponse } from 'axios'
import { ElMessage } from 'element-plus'
import { getToken, getTermId, removeActiveAccount } from '@/utils/storage'

/** 归档学期写操作被拒的业务码（后端 term_write_guard） */
const TERM_READONLY_CODE = 4003
/** 未登录 / token 失效的业务码（后端统一 200 + code=4010 返回） */
const UNAUTHORIZED_CODE = 4010

/** 正在进行的请求 Map，用于取消重复的只读请求 */
const pendingRequests = new Map<string, AbortController>()
/** 4010 可能同时击中多个并发请求，只跳转一次 */
let redirectingToLogin = false

/**
 * 生成请求唯一 key。
 *
 * 必须带查询参数：原来只用 `method-url`，同一接口不同筛选条件会互相取消，
 * 教师切换班级时前一次请求被中止，页面反而停在旧数据。写请求不参与去重
 * （双击提交是两次真实提交，取消掉会静默丢一次）。
 */
function getRequestKey(config: InternalAxiosRequestConfig): string {
  const { method, url, params } = config
  const query = params ? JSON.stringify(params) : ''
  return `${String(method ?? 'get').toUpperCase()}-${url}-${query}`
}

/** 只对幂等读取请求去重；POST/PUT/DELETE 一律放行 */
function isDedupable(config: InternalAxiosRequestConfig): boolean {
  const method = String(config.method ?? 'get').toLowerCase()
  return method === 'get' || method === 'head'
}

/** 添加请求到 pending 列表，取消同 key 的旧请求 */
function addPendingRequest(config: InternalAxiosRequestConfig): void {
  if (!isDedupable(config)) return
  const key = getRequestKey(config)
  pendingRequests.get(key)?.abort()
  const controller = new AbortController()
  config.signal = controller.signal
  pendingRequests.set(key, controller)
}

/** 移除已完成的请求（仅当它仍是该 key 的当前请求时） */
function removePendingRequest(config: InternalAxiosRequestConfig): void {
  if (!isDedupable(config)) return
  const key = getRequestKey(config)
  if (pendingRequests.get(key)?.signal === config.signal) {
    pendingRequests.delete(key)
  }
}

/** 登录失效：清掉本标签页账号并回登录页（账号池中其他账号不受影响） */
function handleUnauthorized(): void {
  removeActiveAccount()
  if (redirectingToLogin) return
  redirectingToLogin = true
  if (!window.location.pathname.startsWith('/login')) {
    ElMessage.error('登录已过期，请重新登录')
    window.location.href = '/login'
  }
}

/** 创建 Axios 实例 */
const service: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
})

/** 请求拦截器 */
service.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    // token 在 storage 层以 JSON 序列化存储（带引号），必须经 getToken() 反序列化，
    // 否则取到带引号的原始串会导致后端 JWT 解析失败 (401)
    const token = getToken()
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`
    }
    // 学期维度：所有业务数据按 X-Term-Id 隔离，缺省时后端回落到系统当前学期
    const termId = getTermId()
    if (termId && config.headers) {
      config.headers['X-Term-Id'] = termId
    }
    addPendingRequest(config)
    return config
  },
  (error) => {
    return Promise.reject(error)
  },
)

/** 响应拦截器 */
service.interceptors.response.use(
  (response: AxiosResponse) => {
    removePendingRequest(response.config as InternalAxiosRequestConfig)

    // 二进制下载（responseType: 'blob'）直接放行：其 data 是 Blob 而非 {code,data,msg}，
    // 不能走下面的业务码校验（否则会被误判为失败）。JSON 错误体由调用方在 saveBlob 中探测。
    if (response.config.responseType === 'blob') {
      return response
    }

    const res = response.data as ApiResponse

    if (res.code !== 0) {
      const msg = res.msg || res.message || '请求失败'
      // 后端鉴权失败统一走 200 + 4010，不会触发下面的 HTTP 401 分支
      if (res.code === UNAUTHORIZED_CODE) {
        handleUnauthorized()
        return Promise.reject(new Error(msg))
      }
      // 归档学期只读：调用方通常不单独处理，统一提示，避免静默失败
      if (res.code === TERM_READONLY_CODE) {
        ElMessage.warning(msg)
      }
      // 业务错误：仅提示，不自动跳转，交由调用方处理（如登录失败由表单提示）
      return Promise.reject(new Error(msg))
    }

    return response
  },
  (error) => {
    if (error.config) {
      removePendingRequest(error.config as InternalAxiosRequestConfig)
    }

    if (error.name === 'CanceledError') {
      return Promise.reject(error)
    }

    const status = error.response?.status
    if (status === 401) {
      handleUnauthorized()
    } else if (status === 403) {
      ElMessage.error('没有权限访问该资源')
    } else if (status === 404) {
      ElMessage.error('请求的资源不存在')
    } else if (status === 429) {
      ElMessage.error('操作过于频繁，请稍后再试')
    } else if (status && status >= 500) {
      ElMessage.error('服务器错误，请稍后重试')
    } else {
      ElMessage.error(error.message || '网络错误')
    }

    return Promise.reject(error)
  },
)

export default service
