import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'
import { LONG_REQUEST_TIMEOUT } from '@/constants/common'

/** 获取待批阅的代码题提交列表 */
export function getSubmissions() {
  return request.get<ApiResponse<CodeSubmission[]>>('/grading/submissions')
}

/** 获取提交详情 */
export function getSubmissionDetail(id: string) {
  return request.get<ApiResponse<CodeSubmission>>(`/grading/submissions/${id}`)
}

/** 提交评分 */
export function gradeSubmission(id: string, payload: GradePayload) {
  return request.post<ApiResponse<CodeSubmission>>(`/grading/submissions/${id}/grade`, payload)
}

/**
 * 手动重跑批阅智能体。
 *
 * 用于智能体当时不可用（aiAction=failed）、或组长补填评分要点后重评。
 * 批阅为同步执行，含大模型评判，远超 15 秒默认超时，故走长超时。
 */
export function rerunAiReview(id: string) {
  return request.post<ApiResponse<CodeSubmission>>(
    `/grading/submissions/${id}/ai-review`,
    undefined,
    { timeout: LONG_REQUEST_TIMEOUT },
  )
}
