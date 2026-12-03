/** 班级进度概览 */
interface ClassProgress {
  classId: string
  className: string
  totalStudents: number
  completedStudents: number
  averageProgress: number
  averageScore: number
}

/** 风险学生 */
interface StudentRisk {
  studentId: string
  realName: string
  riskLevel: 'high' | 'medium' | 'low'
  reason: string
  lastSubmitAt?: string
  currentLevel: number
}

/** 提交率统计 */
interface SubmitStat {
  assignmentId: string
  assignmentTitle: string
  totalStudents: number
  submittedCount: number
  submitRate: number
  deadline: string
}

/** 学情总览 */
interface DashboardOverview {
  classProgress: ClassProgress[]
  riskStudents: StudentRisk[]
  submitStats: SubmitStat[]
}
