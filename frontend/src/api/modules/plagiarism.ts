import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'
import { LONG_REQUEST_TIMEOUT } from '@/constants/common'

export function getPlagiarismRecords(params?: {
  page?: number
  page_size?: number
  task_id?: string
}) {
  return request.get<ApiResponse<PaginatedResponse<PlagiarismRecord>>>('/plagiarism/records', {
    params,
  })
}

/** 获取单条查重记录（详情页按记录 ID 获取） */
export function getPlagiarismRecord(id: string) {
  return request.get<ApiResponse<PlagiarismRecord>>(`/plagiarism/records/${id}`)
}

export function getPlagiarismReport(task_id: string) {
  return request.get<ApiResponse<PlagiarismReport>>(`/plagiarism/tasks/${task_id}/report`)
}

export function updatePlagiarismStatus(id: string, status: PlagiarismStatus) {
  return request.put<ApiResponse<null>>(`/plagiarism/records/${id}/review`, { status })
}

export function flagPlagiarismRecord(id: string, flagged: number) {
  return request.put<ApiResponse<null>>(`/plagiarism/records/${id}/flag`, { flagged })
}

export function createPlagiarismTask(formData: FormData) {
  return request.post<ApiResponse<PlagiarismTask>>('/plagiarism/tasks', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: LONG_REQUEST_TIMEOUT,
  })
}

/** 从文件管理中选定的文件范围创建查重任务（按文件夹或多选文件，两两查重） */
export function createPlagiarismTaskFromFiles(data: {
  file_ids?: string[]
  folder_id?: string
  assignment_name?: string
  threshold?: number
  code_weight?: number
  report_weight?: number
  template_id?: string
}) {
  return request.post<ApiResponse<{ task_id: string; file_count: number }>>(
    '/plagiarism/tasks/from-files',
    data,
    // 触发整轮 Dolos 比对，耗时随文件数平方增长
    { timeout: LONG_REQUEST_TIMEOUT },
  )
}

/** 报告查重模板列表 */
export function getPlagiarismTemplates() {
  return request.get<ApiResponse<{ items: PlagiarismTemplate[] }>>('/plagiarism/templates')
}

/** 上传报告模板（.docx/.doc） */
export function uploadPlagiarismTemplate(formData: FormData) {
  return request.post<ApiResponse<PlagiarismTemplate>>('/plagiarism/templates', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: LONG_REQUEST_TIMEOUT,
  })
}

/** 删除报告模板 */
export function deletePlagiarismTemplate(template_id: string) {
  return request.delete<ApiResponse<null>>(`/plagiarism/templates/${template_id}`)
}

export function getPlagiarismTasks(params?: { page?: number; page_size?: number }) {
  return request.get<ApiResponse<PaginatedResponse<PlagiarismTask>>>('/plagiarism/tasks', {
    params,
  })
}

export function getPlagiarismTask(task_id: string) {
  return request.get<ApiResponse<PlagiarismTask>>(`/plagiarism/tasks/${task_id}`)
}

export function deletePlagiarismTask(task_id: string) {
  return request.delete<ApiResponse<null>>(`/plagiarism/tasks/${task_id}`)
}

export function getPlagiarismConfig() {
  return request.get<ApiResponse<PlagiarismConfig>>('/plagiarism/config')
}

export function updatePlagiarismConfig(key: string, value: number) {
  return request.put<ApiResponse<null>>(`/plagiarism/config/${key}`, { value })
}

export function getAssignmentFiles(params?: {
  page?: number
  page_size?: number
  assignment_id?: string
}) {
  return request.get<ApiResponse<PaginatedResponse<AssignmentFile>>>('/plagiarism/files', {
    params,
  })
}

export function uploadAssignmentFile(formData: FormData) {
  return request.post<ApiResponse<AssignmentFile>>('/plagiarism/files', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: LONG_REQUEST_TIMEOUT,
  })
}

export function deleteAssignmentFile(file_id: string) {
  return request.delete<ApiResponse<null>>(`/plagiarism/files/${file_id}`)
}

export function getFolders(params?: { parent_id?: string; assignment_id?: string }) {
  return request.get<ApiResponse<AssignmentFolder[]>>('/plagiarism/folders', { params })
}

export function createFolder(data: {
  folder_name: string
  parent_id?: string
  assignment_id?: string
}) {
  return request.post<ApiResponse<AssignmentFolder>>('/plagiarism/folders', data)
}

export function updateFolder(folder_id: string, data: { folder_name: string }) {
  return request.put<ApiResponse<null>>(`/plagiarism/folders/${folder_id}`, data)
}

export function deleteFolder(folder_id: string) {
  return request.delete<ApiResponse<null>>(`/plagiarism/folders/${folder_id}`)
}

/**
 * 按文件夹获取作业文件。
 * @param folder_id 文件夹 ID，留空表示根目录
 * @param recursive 是否递归包含子文件夹内的文件（「按文件夹整体查重」需为 true）
 */
export function getFilesByFolder(folder_id?: string, recursive = false) {
  const params: Record<string, string | boolean> = {}
  if (folder_id) params.folder_id = folder_id
  if (recursive) params.recursive = true
  return request.get<ApiResponse<{ items: AssignmentFile[] }>>('/plagiarism/files-by-folder', {
    params,
  })
}
