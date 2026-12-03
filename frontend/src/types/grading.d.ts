/** 代码题批阅状态 */
type GradingStatus = 'pending' | 'graded'

/** 批阅智能体的决策：自动定分 / 流转教师 / 智能体不可用 */
type AiGradingAction = 'auto_graded' | 'needs_review' | 'failed'

/** 当前分数的责任人 */
type GradedBy = 'ai' | 'teacher'

/** 智能体逐项评分结果 */
interface AiCriterionScore {
  name: string
  maxScore: number
  score: number
  /** 证据位置，如"第 12-18 行" */
  evidence: string
  /** 扣分原因 */
  reason: string
}

/** 决策轨迹中的一步：调了什么工具、观察到什么 */
interface AiTraceStep {
  step: number
  /** 工具名，如 fetch_rubric / static_check / llm_judge / decide */
  tool: string
  /** 人类可读的观察结论 */
  observation: string
  elapsedMs: number
  detail?: unknown
}

/** 最终决策节点 */
interface AiTraceDecision {
  action: AiGradingAction
  confidence: number | null
  /** 自动定分的置信度阈值 */
  threshold?: number
  /** 命中的安全闸红旗；非空即表示确定性规则否决了模型 */
  redFlags?: string[]
  reason: string
}

/** 完整决策轨迹 */
interface AiGradingTrace {
  model?: string
  durationMs?: number
  /** 逐项评分；批阅失败时不存在 */
  criteria?: AiCriterionScore[]
  /** 模型自述的存疑之处 */
  concerns?: string[]
  steps: AiTraceStep[]
  decision: AiTraceDecision
}

/** 代码题提交（教师批阅对象） */
interface CodeSubmission {
  id: string
  studentId: string
  studentName: string
  levelId: string
  levelLabel: string
  levelCategory: string
  questionTitle: string
  maxScore: number
  status: GradingStatus
  score?: number
  comment?: string
  submittedAt: string
  code: string
  /** 以下 ai* 字段为空表示该提交未经智能体批阅 */
  aiScore?: number | null
  aiConfidence?: number | null
  aiAction?: AiGradingAction | null
  aiComment?: string | null
  aiTrace?: AiGradingTrace | null
  aiGradedAt?: string | null
  gradedBy?: GradedBy | null
}

/** 批阅评分参数 */
interface GradePayload {
  score: number
  comment: string
}
