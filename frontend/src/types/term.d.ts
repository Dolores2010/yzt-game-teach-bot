/** 学期状态：active 进行中（可写） / archived 已归档（只读） */
type TermStatus = 'active' | 'archived'

/** 学期实体（本课程每学年仅第二学期授课，termId 形如 2025-2026-2） */
interface Term {
  termId: string
  /** 学年，如 2025-2026 */
  academicYear: string
  /** 学期序号：1 第一学期 / 2 第二学期 */
  semester: number
  /** 展示名，如「2025-2026学年 第二学期」 */
  name: string
  /** 是否为系统当前学期（全局唯一，仅当前学期可写） */
  isCurrent: boolean
  status: TermStatus
  createdAt: string
}

/** 某学期各业务域的数据量概况（继承对话框与归档提示用） */
interface TermSummary {
  term: Term
  studentCount: number
  teacherCount: number
  levelCount: number
  /** 课程资料文件数（material 体系） */
  materialFileCount: number
  /** 云盘文件数（course_files 体系） */
  courseFileCount: number
  assignmentFileCount: number
  plagiarismTaskCount: number
}

/** 课程资料跨学年继承的提交载荷 */
interface MaterialInheritPayload {
  /** 来源学期 ID */
  fromTermId: string
  /** 选中的源文件夹 ID（其祖先会自动补齐） */
  folderIds: string[]
  /** 选中的源文件 ID */
  fileIds: string[]
}

/** 继承结果统计 */
interface MaterialInheritResult {
  /** 新建的文件夹数 */
  folders: number
  /** 复制的文件数 */
  files: number
  /** 跳过数（重名或源文件缺失） */
  skipped: number
}
