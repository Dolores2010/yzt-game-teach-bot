/** 巡检触发方式：定时自主触发 / 教师手动触发 */
type PatrolTrigger = 'scheduled' | 'manual'

/** 巡检运行状态 */
type PatrolRunStatus = 'running' | 'completed' | 'failed'

/** 规划来源：大模型 / 确定性规则 / 未规划（无异常） */
type PatrolPlanner = 'llm' | 'rule' | 'none'

/** 异常严重度 */
type PatrolSeverity = 'danger' | 'warning'

/** 五类学情异常 */
type PatrolFindingKind =
  | 'submit_rate_drop'
  | 'low_submit_rate'
  | 'attempt_spike'
  | 'low_score_rate'
  | 'risk_students'

/** 动作目录 */
type PatrolActionType = 'alert_teacher' | 'ingest_knowledge' | 'push_material' | 'observe'

/** 动作状态：执行 / 冷却跳过 / 执行但无对象跳过 / 失败 */
type PatrolActionStatus = 'executed' | 'skipped' | 'rejected' | 'failed'

/** 站内通知类别：教师预警 / 学生资料推送 */
type PatrolNoticeCategory = 'alert' | 'material'

/** 决策轨迹中的一步（扫描 / 检测 / 规划 / 安全闸 / 工具执行） */
interface PatrolTraceStep {
  step: number
  /** scan / detect / plan / guard / alert_teacher / ingest_knowledge / ... */
  tool: string
  /** 人类可读的观察结论 */
  observation: string
  /** 结构化明细（被拒绝的动作、冷却原因、执行结果等） */
  detail?: Record<string, unknown>
  elapsedMs: number
}

/** 巡检运行 */
interface PatrolRun {
  id: string
  termId: string
  trigger: PatrolTrigger
  /** 扫描范围；null 表示全学期 */
  scopeClassIds: string[] | null
  triggeredBy: string | null
  /** 定时运行占位（本地日期 YYYY-MM-DD），手动运行为 null */
  slot: string | null
  status: PatrolRunStatus
  planner: PatrolPlanner
  summary: string
  stats: Record<string, number | string | null>
  error: string | null
  startedAt: string
  finishedAt: string | null
  createdAt: string
  /** 仅详情接口返回 */
  trace?: PatrolTraceStep[]
  /** 跨班运行的轨迹对教师脱敏 */
  traceRedacted?: boolean
  findings?: PatrolFinding[]
  actions?: PatrolAction[]
  noticeCount?: number
}

/** 一处学情异常 */
interface PatrolFinding {
  id: string
  runId: string
  termId: string
  classId: string | null
  className: string
  levelId: string | null
  levelTitle: string
  kind: PatrolFindingKind
  severity: PatrolSeverity
  title: string
  detail: string
  /** 聚合指标；预览接口已剥离 studentIds 等隐私字段 */
  metrics: Record<string, unknown>
  fingerprint: string
  createdAt: string
}

/** 一项动作及其执行结果 */
interface PatrolAction {
  id: string
  runId: string
  findingId: string
  termId: string
  actionType: PatrolActionType
  status: PatrolActionStatus
  rationale: string
  params: Record<string, unknown>
  result: Record<string, unknown>
  fingerprint: string
  createdAt: string
  executedAt: string | null
}

/** 站内通知 */
interface PatrolNotice {
  id: string
  runId: string
  termId: string
  recipientRole: 'teacher' | 'student'
  category: PatrolNoticeCategory
  title: string
  content: string
  payload: Record<string, unknown>
  read: boolean
  readAt: string | null
  createdAt: string
}

/** 巡检状态条数据 */
interface PatrolStatus {
  enabled: boolean
  llmEnabled: boolean
  dailyHour: number
  lookbackDays: number
  /** 当前学期是否可写；归档学期只能预览 */
  writable: boolean
  running: boolean
  lastRun: PatrolRun | null
  nextDueAt: string
}

/** 仅预览异常的返回 */
interface PatrolPreview {
  findings: PatrolFinding[]
  stats: {
    classes: number
    students: number
    levels: number
    attempts: number
    source: 'attempts' | 'legacy'
  }
  checkedAt: string
  notice?: string
}

/** 手动触发返回 */
interface PatrolRunAccepted {
  runId: string
  status: PatrolRunStatus
}
