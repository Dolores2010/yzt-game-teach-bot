import request from '@/utils/request'
import type { AxiosResponse } from 'axios'
import type { ApiResponse, PageResult } from '@/api/types'
import { LONG_REQUEST_TIMEOUT } from '@/constants/common'

/** 知识库入库结果（后端 /api/knowledge/ingest 返回） */
export interface IngestResult {
  /** 文档名 */
  doc: string
  /** 本次入库切片数 */
  chunks: number
  /** 向量库中总切片数 */
  total_in_store: number
}

/**
 * 上传课程资料并向量化入库（真实后端 RAG 数据源）。
 * 后端：POST /api/knowledge/ingest，multipart 字段名 file，可选 query background。
 */
export function ingestKnowledge(file: File, background = false) {
  const fd = new FormData()
  fd.append('file', file)
  return request.post<ApiResponse<IngestResult>>('/knowledge/ingest', fd, {
    params: { background },
    // 置空 Content-Type，让浏览器自动带上 multipart/form-data 的 boundary
    headers: { 'Content-Type': undefined as unknown as string },
    // 同步模式下要等解析 + 切片 + 全量 embedding 完成
    timeout: LONG_REQUEST_TIMEOUT,
  })
}

/** 已入库知识库文档（后端 /api/knowledge/documents 返回项） */
export interface KnowledgeDocument {
  /** 文档名 */
  doc: string
  /** 该文档在向量库中的切片数 */
  chunks: number
}

/** 获取已入库知识库文档列表（真实向量库数据源） */
export function getKnowledgeDocuments() {
  return request.get<ApiResponse<{ items: KnowledgeDocument[]; total_chunks: number }>>(
    '/knowledge/documents',
  )
}

/** 删除已入库知识库文档（按文档名删除其全部切片） */
export function deleteKnowledgeDocument(doc: string) {
  return request.delete<ApiResponse<{ doc: string; removed: number }>>(
    `/knowledge/documents/${encodeURIComponent(doc)}`,
  )
}

/** 获取关卡配置列表 */
export function getLevelConfigs() {
  return request.get<ApiResponse<PageResult<LevelConfig>>>('/course/level-configs', {
    params: { page: 1, page_size: 1000 },
  })
}

/** 新建关卡配置 */
export function createLevelConfig(payload: LevelConfig) {
  return request.post<ApiResponse<LevelConfig>>('/course/level-configs', payload)
}

/** 更新关卡配置 */
export function updateLevelConfig(id: string, payload: Partial<LevelConfig>) {
  return request.put<ApiResponse<LevelConfig>>(`/course/level-configs/${id}`, payload)
}

/** 删除关卡配置 */
export function deleteLevelConfig(id: string) {
  return request.delete<ApiResponse<null>>(`/course/level-configs/${id}`)
}

/**
 * 批量导入关卡配置。
 * @param onConflict 同名关卡已存在时的处理：create 新建 / skip 跳过 / overwrite 覆盖
 */
export function batchImportLevels(
  levels: LevelConfig[],
  onConflict: 'create' | 'skip' | 'overwrite' = 'create',
) {
  return request.post<
    ApiResponse<{
      count: number
      created: number
      updated: number
      skipped: number
      skippedTitles: string[]
      list: LevelConfig[]
    }>
  >('/course/level-configs/batch', { levels, onConflict })
}

/** 获取小节配置（组长视角，含已停用小节） */
export function getSectionConfigs() {
  return request.get<ApiResponse<Section[]>>('/course/sections')
}

/** 批量保存小节配置 */
export function saveSectionConfigs(sections: Partial<Section>[]) {
  return request.put<ApiResponse<{ count: number }>>('/course/sections', { sections })
}

/** 获取教师团队成员（某课程下所有导师） */
export function getTeamMembers() {
  return request.get<ApiResponse<PageResult<TeamMember>>>('/course/team', {
    params: { page: 1, page_size: 1000 },
  })
}

/** 新增教师账号（课程组长创建） */
export function createTeamMember(payload: {
  realName: string
  username: string
  email?: string
  classIds: string[]
  classNames: string[]
  password?: string
}) {
  return request.post<ApiResponse<TeamMember>>('/course/team', payload)
}

/** 教师资料更新入参：password 非空表示重置密码，留空不改 */
export interface TeamMemberUpdatePayload {
  realName?: string
  email?: string
  classIds?: string[]
  status?: 'active' | 'inactive'
  password?: string
}

/** 更新教师团队成员（学生数由后端实时聚合，不接受前端写入） */
export function updateTeamMember(userId: string, payload: TeamMemberUpdatePayload) {
  return request.put<ApiResponse<TeamMember>>(`/course/team/${userId}`, payload)
}

/** 批量启用 / 停用教师 */
export function batchUpdateTeamStatus(userIds: string[], status: 'active' | 'inactive') {
  return request.post<ApiResponse<{ updated: number; missing: number }>>(
    '/course/team/batch-status',
    { userIds, status },
  )
}

/** 获取课程信息 */
export function getCourseInfo() {
  return request.get<ApiResponse<CourseInfo>>('/course/info')
}

/** 获取课程下可选班级列表 */
export function getClasses() {
  return request.get<ApiResponse<ClassOption[]>>('/course/classes')
}

// ============================ 课程资料 · 文件夹/文件管理 ============================

/** 递归删除文件夹的返回结构 */
export interface MaterialFolderDeleteResult {
  removed_files: number
  removed_folders: number
  removed_chunks: number
}

/**
 * 获取全部课程资料文件夹（扁平数组，前端建树）。
 * `termId` 用于跨学年继承时浏览来源学期，缺省为当前查看学期。
 */
export function getMaterialFolders(termId?: string) {
  return request.get<ApiResponse<MaterialFolder[]>>('/course/materials/folders', {
    params: termId ? { termId } : {},
  })
}

/** 新建文件夹（parent_id 为空表示根目录） */
export function createMaterialFolder(payload: { folder_name: string; parent_id?: string }) {
  return request.post<ApiResponse<MaterialFolder>>('/course/materials/folders', {
    folder_name: payload.folder_name,
    parent_id: payload.parent_id || '',
  })
}

/** 重命名文件夹 */
export function updateMaterialFolder(folderId: string, folder_name: string) {
  return request.put<ApiResponse<MaterialFolder>>(`/course/materials/folders/${folderId}`, {
    folder_name,
  })
}

/** 删除文件夹（递归，同步清理知识库） */
export function deleteMaterialFolder(folderId: string) {
  return request.delete<ApiResponse<MaterialFolderDeleteResult>>(
    `/course/materials/folders/${folderId}`,
  )
}

/**
 * 按文件夹获取文件列表（folderId 为空表示根目录）。
 * `termId` 用于跨学年继承时浏览来源学期，缺省为当前查看学期。
 */
export function getMaterialFiles(folderId?: string, termId?: string) {
  return request.get<ApiResponse<{ items: MaterialFile[] }>>('/course/materials/files', {
    params: {
      ...(folderId ? { folder_id: folderId } : {}),
      ...(termId ? { termId } : {}),
    },
  })
}

/** 上传文件到指定文件夹（自动入知识库） */
export function uploadMaterialFile(file: File, folderId?: string) {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('folder_id', folderId || '')
  return request.post<ApiResponse<MaterialFile>>('/course/materials/files', fd, {
    // 置空 Content-Type，让浏览器自动带上 multipart/form-data 的 boundary
    headers: { 'Content-Type': undefined as unknown as string },
    // 上传后同步解析切片并调远程 embedding 入库，远超全局 15 秒
    timeout: LONG_REQUEST_TIMEOUT,
  })
}

/** 替换文件内容（自动重建知识库索引） */
export function replaceMaterialFile(fileId: string, file: File) {
  const fd = new FormData()
  fd.append('file', file)
  return request.put<ApiResponse<MaterialFile>>(`/course/materials/files/${fileId}/replace`, fd, {
    headers: { 'Content-Type': undefined as unknown as string },
    timeout: LONG_REQUEST_TIMEOUT,
  })
}

/** 对已上传文件重新执行知识库入库 */
export function reindexMaterialFile(fileId: string) {
  return request.post<ApiResponse<MaterialFile>>(
    `/course/materials/files/${fileId}/reindex`,
    {},
    // 整份文档重新切片 + 逐批调用 embedding
    { timeout: LONG_REQUEST_TIMEOUT },
  )
}

/** 重命名文件（含后缀） */
export function renameMaterialFile(fileId: string, file_name: string) {
  return request.put<ApiResponse<MaterialFile>>(`/course/materials/files/${fileId}`, { file_name })
}

/** 删除文件（同步清理知识库） */
export function deleteMaterialFile(fileId: string) {
  return request.delete<ApiResponse<{ removed_chunks: number; deleted: boolean }>>(
    `/course/materials/files/${fileId}`,
  )
}

/** 下载单个文件（二进制流） */
export function downloadMaterialFile(fileId: string) {
  return request.get(`/course/materials/files/${fileId}/download`, { responseType: 'blob' })
}

/** 下载整个文件夹（递归 zip 打包） */
export function downloadMaterialFolder(folderId: string) {
  return request.get(`/course/materials/folders/${folderId}/download`, { responseType: 'blob' })
}

/**
 * 将 blob 下载响应保存为文件。
 * 后端下载失败时会返回 JSON 错误体（Content-Type: application/json），此处探测并抛出错误
 * 供调用方以 ElMessage 提示，避免把错误 JSON 当作文件保存。
 */
export async function saveBlob(resp: AxiosResponse, fallbackName = 'download'): Promise<void> {
  const blob = resp.data as Blob
  // 探测 JSON 错误体
  if (blob.type && blob.type.includes('application/json')) {
    const text = await blob.text()
    let msg = '下载失败'
    try {
      msg = JSON.parse(text).msg || msg
    } catch {
      /* 忽略解析异常，使用默认文案 */
    }
    throw new Error(msg)
  }
  // 从 Content-Disposition 解析文件名（RFC 5987 filename*=UTF-8''xxx）
  let filename = fallbackName
  const cd = resp.headers['content-disposition'] as string | undefined
  if (cd) {
    const star = /filename\*=UTF-8''([^;]+)/i.exec(cd)
    const plain = /filename="?([^";]+)"?/i.exec(cd)
    if (star) filename = decodeURIComponent(star[1])
    else if (plain) filename = plain[1]
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

// ============================ 通用云盘课程资料（兼容接口） ============================

/** 视频上传大小上限：500MB */
export const VIDEO_MAX_SIZE = 500 * 1024 * 1024

/** 可手动加入知识库的扩展名（与后端 settings.SUPPORTED_EXTENSIONS 对齐） */
export const INGESTIBLE_EXT = [
  'pdf',
  'docx',
  'doc',
  'pptx',
  'ppt',
  'xlsx',
  'xls',
  'html',
  'htm',
  'txt',
  'md',
  'csv',
]

/** 视频扩展名（上传时必填标题和介绍） */
export const VIDEO_EXT = ['mp4', 'avi', 'mov', 'webm', 'mkv']

/** 列出通用云盘当前目录的文件和文件夹 */
export function getCourseFiles(parentId?: string) {
  return request.get<ApiResponse<CourseFileListResult>>('/course/files', {
    params: parentId ? { parentId } : {},
  })
}

/** 在通用云盘中新建文件夹 */
export function createCourseFolder(payload: { name: string; parentId?: string }) {
  return request.post<ApiResponse<CourseFile>>('/course/files/folder', payload)
}

/** 上传通用云盘文件；视频需提供标题和介绍 */
export function uploadCourseFile(
  file: File,
  options?: { parentId?: string; title?: string; description?: string },
) {
  const fd = new FormData()
  fd.append('file', file)
  if (options?.parentId) fd.append('parentId', options.parentId)
  if (options?.title) fd.append('title', options.title)
  if (options?.description) fd.append('description', options.description)
  return request.post<ApiResponse<CourseFile>>('/course/files/upload', fd, {
    timeout: LONG_REQUEST_TIMEOUT,
    headers: { 'Content-Type': undefined as unknown as string },
  })
}

/** 删除通用云盘文件或文件夹 */
export function deleteCourseFile(id: string) {
  return request.delete<ApiResponse<null>>(`/course/files/${id}`)
}

/** 移动通用云盘文件或文件夹 */
export function moveCourseFile(id: string, parentId: string | null) {
  return request.put<ApiResponse<CourseFile>>(`/course/files/${id}/move`, { parentId })
}

/** 将通用云盘文档手动加入知识库 */
export function ingestCourseFile(id: string) {
  return request.post<ApiResponse<{ doc: string; chunks: number; total_in_store: number }>>(
    `/course/files/${id}/ingest`,
    {},
    { timeout: LONG_REQUEST_TIMEOUT },
  )
}

/** 通用云盘文件下载地址 */
export function getCourseFileDownloadUrl(id: string) {
  return `${import.meta.env.VITE_API_BASE_URL}/course/files/${id}/download`
}
