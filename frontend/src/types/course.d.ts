/** 课程资料类型 */
type MaterialType = 'textbook' | 'slides' | 'assignment' | 'other'

/** 课程资料文件夹（后端 material_folders，支持 parent_id 嵌套） */
interface MaterialFolder {
  id: number
  folder_id: string
  folder_name: string
  /** 父文件夹 ID，null 表示根目录 */
  parent_id: string | null
  created_at: string
  updated_at: string
  /** 前端建树时填充的子文件夹 */
  children?: MaterialFolder[]
}

/** 课程资料文件（后端 material_files） */
interface MaterialFile {
  id: number
  file_id: string
  file_name: string
  file_path: string
  file_size: number
  /** 所属文件夹 ID，null 表示根目录 */
  folder_id: string | null
  suffix: string
  /** 入库状态：pending 处理中 / indexed 已入库 / skipped 未入库(不可解析类型) / failed 失败 */
  status: 'pending' | 'indexed' | 'skipped' | 'failed'
  /** 该文件在向量库中的切片数 */
  chunk_count: number
  uploaded_by: string
  uploaded_at: string
  updated_at: string
}

/** 班级选项（课程下可选班级，供教师分配/学生归属） */
interface ClassOption {
  classId: string
  className: string
}

/** 课程资料 */
interface CourseMaterial {
  id: string
  title: string
  type: MaterialType
  fileName: string
  fileSize: number
  uploadedBy: string
  uploadedAt: string
  description?: string
}

/** 关卡配置（与 level.d.ts 的 Level 对齐，一关一题） */
interface LevelConfig {
  id: string
  title: string
  /** 简短标签，如"数组第一题" */
  label: string
  /** 知识点分类，如"数组"、"链表" */
  category: string
  type: LevelType
  order: number
  status: LevelStatus
  difficulty: Difficulty
  /** 分值，由难度推算：easy=10, medium=20, hard=30 */
  score: number
  hints: string[]
  question: Question
  enabled: boolean
  /** 隐藏题所属的小节名；后端据此生成 question.sectionKey */
  sectionTitle?: string
}

/** Excel 导入单行原始数据 */
interface LevelImportRow {
  title: string
  category: string
  type: string
  difficulty: string
  questionTitle: string
  optionA?: string
  optionB?: string
  optionC?: string
  optionD?: string
  answer?: string
  codeTemplate?: string
  hints?: string
  /** 「是否为隐藏关卡」原值（是/否） */
  hidden?: string
  /** 「所属小节」：普通题与隐藏题都靠它归组；隐藏题必填 */
  sectionTitle?: string
}

/** 导入预览项（含校验结果） */
interface LevelImportPreview {
  row: LevelImportRow
  valid: boolean
  error?: string
  /** 解析成功时填充的关卡配置 */
  config?: LevelConfig
}

/** 教师团队成员 */
interface TeamMember {
  userId: string
  realName: string
  username: string
  role: Role
  email?: string
  classIds: string[]
  classNames: string[]
  studentCount: number
  status: 'active' | 'inactive'
}

/** 课程信息 */
interface CourseInfo {
  id: string
  name: string
  studentCount: number
  teacherCount: number
}

// ============================ 云盘式课程资料 ============================
/** 文件/文件夹类型 */
type CourseFileType = 'folder' | 'file'

/** 面包屑节点（从根到当前目录的祖先链） */
interface FileBreadcrumb {
  id: string
  name: string
}

/** 课程资料文件/文件夹（云盘管理对象） */
interface CourseFile {
  id: string
  name: string
  type: CourseFileType
  /** 父文件夹 id，根目录为 null */
  parentId: string | null
  /** 扩展名类别（folder 时空），如 pdf / docx / mp4 / xlsx */
  fileType: string
  /** 字节数（文件夹为 0） */
  fileSize: number
  /** 实体相对路径（前端一般不用） */
  filePath: string | null
  /** 视频标题（其他文件可选） */
  title: string | null
  /** 视频介绍（其他文件可选） */
  description: string | null
  uploadedBy: string
  uploadedAt: string
  /** 是否已加入知识库（仅文档型 pdf/docx/pptx 用） */
  ingested: boolean
}

/** 列出当前目录的响应 */
interface CourseFileListResult {
  list: CourseFile[]
  /** 从根到当前目录的祖先链（面包屑） */
  path: FileBreadcrumb[]
}
