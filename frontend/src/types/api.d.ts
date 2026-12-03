/** 统一 API 响应格式 */
interface ApiResponse<T = unknown> {
  code: number
  message?: string
  /** 后端（FastAPI）使用 msg 字段 */
  msg?: string
  data: T
}

/** 分页查询参数 */
interface PageParams {
  page: number
  pageSize: number
}

/** 分页结果 */
interface PageResult<T> {
  list: T[]
  total: number
  page: number
  pageSize: number
}
