/** 学生账号状态 */
type StudentStatus = 'active' | 'inactive'

/** 学生风险等级（学情概览，与学情看板对齐） */
type StudentRiskLevel = 'high' | 'medium' | 'low'

/** 学生（任课老师管理对象，含学情概览） */
interface Student {
  id: string
  userId: string
  /** 学号，即登录用户名 */
  username: string
  realName: string
  classId: string
  className: string
  status: StudentStatus
  createdAt: string
  /** 当前闯关进度（0~1） */
  currentProgress: number
  /** 最近一次提交时间 */
  lastSubmitAt?: string
  /** 风险等级 */
  riskLevel: StudentRiskLevel
}

/** 学生 Excel 导入单行原始数据 */
interface StudentImportRow {
  /** 学号 */
  studentNo: string
  realName: string
  /** 班级（留空时仅在任课教师恰有一个班级时自动匹配） */
  className?: string
  /** 初始密码（留空默认 123456） */
  password?: string
}

/** 学生导入预览项（含校验结果） */
interface StudentImportPreview {
  row: StudentImportRow
  valid: boolean
  error?: string
}

/** 批量创建学生参数 */
interface StudentBatchPayload {
  students: Array<{
    /** 学号，即登录用户名 */
    username: string
    realName: string
    className: string
    password: string
  }>
}
