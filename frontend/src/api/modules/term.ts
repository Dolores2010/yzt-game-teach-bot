import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'

/**
 * 获取可见学期列表。
 * 教师 / 组长可见全部学期；学生仅可见自己有选课记录的学期。
 */
export function getTermList() {
  return request.get<ApiResponse<Term[]>>('/terms')
}

/** 获取系统当前学期 */
export function getCurrentTerm() {
  return request.get<ApiResponse<Term>>('/terms/current')
}

/** 切换系统当前学期（教师 / 组长）；原学期自动归档为只读 */
export function switchCurrentTerm(termId: string) {
  return request.post<ApiResponse<Term>>('/terms/current', { termId })
}

/** 新建学期（组长），默认归档态，需显式切换后才可写入数据 */
export function createTerm(payload: { academicYear: string; semester?: number; name?: string }) {
  return request.post<ApiResponse<Term>>('/terms', payload)
}

/** 获取某学期的数据概况（继承对话框的来源预览、归档只读提示） */
export function getTermSummary(termId: string) {
  return request.get<ApiResponse<TermSummary>>(`/terms/${termId}/summary`)
}

/**
 * 从旧学年继承课程资料到当前学期（复制而非引用）。
 * 幂等：重名文件夹复用、重名文件跳过，可分批多次执行。
 */
export function inheritMaterials(payload: MaterialInheritPayload) {
  return request.post<ApiResponse<MaterialInheritResult>>('/course/materials/inherit', payload, {
    // 含磁盘复制与向量重建，耗时较长
    timeout: 10 * 60 * 1000,
  })
}
