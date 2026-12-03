import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'

/** 获取学情总览 */
export function getDashboardOverview(classId?: string) {
  return request.get<ApiResponse<DashboardOverview>>('/dashboard/overview', {
    params: classId ? { classId } : undefined,
  })
}

/** 获取班级进度 */
export function getClassProgress(classId?: string) {
  return request.get<ApiResponse<ClassProgress[]>>('/dashboard/class-progress', {
    params: classId ? { classId } : undefined,
  })
}

/** 获取风险学生列表 */
export function getRiskStudents(classId?: string) {
  return request.get<ApiResponse<StudentRisk[]>>('/dashboard/risk-students', {
    params: classId ? { classId } : undefined,
  })
}

/** 获取提交统计 */
export function getSubmitStats(classId?: string) {
  return request.get<ApiResponse<SubmitStat[]>>('/dashboard/submit-stats', {
    params: classId ? { classId } : undefined,
  })
}
