import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'

/** 登录 */
export function login(payload: LoginPayload) {
  return request.post<ApiResponse<LoginResult>>('/user/login', payload)
}

/** 登出 */
export function logout() {
  return request.post<ApiResponse<null>>('/user/logout')
}

/** 获取当前用户信息 */
export function getUserInfo() {
  return request.get<ApiResponse<User>>('/user/info')
}
