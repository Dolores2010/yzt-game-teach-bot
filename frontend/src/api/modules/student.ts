import request from '@/utils/request'
import type { ApiResponse, PageResult } from '@/api/types'

/** 获取学生列表（任课老师班级内，含学情概览） */
export function getStudents(params?: { classId?: string; keyword?: string }) {
  return request.get<ApiResponse<PageResult<Student>>>('/teacher/students', { params })
}

/** 批量创建学生（Excel 导入，学号即登录用户名） */
export function batchCreateStudents(payload: StudentBatchPayload) {
  return request.post<
    ApiResponse<{ list: Student[]; total: number; skipped: number; enrolled: number }>
  >('/teacher/students/batch', payload, { timeout: 600000 })
}

/** 删除学生 */
export function deleteStudent(id: string) {
  return request.delete<ApiResponse<null>>(`/teacher/students/${id}`)
}

/** 批量移除学生（移出本学期名册；有其他学期记录时保留账号） */
export function batchDeleteStudents(ids: string[]) {
  return request.post<
    ApiResponse<{
      removed: number
      kept: number
      failed: number
      failures: { id: string; msg: string }[]
    }>
  >('/teacher/students/batch-delete', { ids })
}
