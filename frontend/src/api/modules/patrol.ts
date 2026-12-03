import request from '@/utils/request'
import type { ApiResponse, PageResult } from '@/api/types'
import { LONG_REQUEST_TIMEOUT } from '@/constants/common'

/** 触发一次巡检（真实运行在后台执行，立即返回 runId） */
export function runPatrol(options: { dryRun?: boolean; force?: boolean } = {}) {
  return request.post<ApiResponse<PatrolPreview | PatrolRunAccepted>>(
    '/patrol/run',
    { dryRun: options.dryRun ?? false, force: options.force ?? false },
    { timeout: LONG_REQUEST_TIMEOUT },
  )
}

/** 巡检运行列表 */
export function getPatrolRuns(params: { page?: number; pageSize?: number; status?: string } = {}) {
  return request.get<ApiResponse<PageResult<PatrolRun>>>('/patrol/runs', { params })
}

/** 巡检运行详情（含异常、动作与决策轨迹） */
export function getPatrolRun(id: string) {
  return request.get<ApiResponse<PatrolRun>>(`/patrol/runs/${id}`)
}

/** 巡检状态（开关、上次运行、下次触发时间） */
export function getPatrolStatus() {
  return request.get<ApiResponse<PatrolStatus>>('/patrol/status')
}

/** 本人站内通知（教师预警 / 学生资料推送） */
export function getPatrolNotices(
  params: { unread?: boolean; page?: number; pageSize?: number } = {},
) {
  return request.get<ApiResponse<PageResult<PatrolNotice> & { unreadCount: number }>>(
    '/patrol/notices',
    { params },
  )
}

/** 标记通知已读 */
export function markPatrolNoticeRead(id: string) {
  return request.put<ApiResponse<{ id: string; read: boolean }>>(`/patrol/notices/${id}/read`)
}
