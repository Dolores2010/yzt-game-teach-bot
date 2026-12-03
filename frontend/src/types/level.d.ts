/** 关卡状态 */
type LevelStatus = 'locked' | 'active' | 'completed'

/** 关卡类型 */
type LevelType = 'basic' | 'challenge'

/** 题目类型 */
type QuestionType = 'choice' | 'true-false' | 'code'

/** 难度等级 */
type Difficulty = 'easy' | 'medium' | 'hard'

/** 选择题选项 */
interface ChoiceOption {
  label: string
  value: string
}

/** 代码题评分要点（由课程组长在关卡配置中填写） */
interface RubricItem {
  /** 要点名，如"正确实现插入逻辑" */
  name: string
  /** 该要点的满分 */
  maxScore: number
}

/** 题目 */
interface Question {
  type: QuestionType
  title: string
  /** 选择/判断题的服务端评分答案 */
  correctAnswer?: string
  /** 选择题选项（仅 choice 类型） */
  options?: ChoiceOption[]
  /** 代码题模板（仅 code 类型） */
  codeTemplate?: string
  /** 代码题评分要点（仅 code 类型）。不填则由批阅智能体从课程资料检索兜底 */
  rubric?: RubricItem[]
  /** 隐藏题所属的隐藏位置标识（仅 challenge 类型）；同一 key 即「一位置多题」 */
  sectionKey?: string
}

/** 关卡所属小节摘要（后端 /api/levels 随关卡返回） */
interface LevelSectionRef {
  id: string
  title: string
  /** 该小节对应的隐藏位置标识 */
  challengeKey: string
}

/** 基础关卡（一关一题） */
interface Level {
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
  /** 题目分值，根据难度决定：easy=10, medium=20, hard=30 */
  score: number
  hints: string[]
  question: Question
  /** 所属小节；未配置小节时为 null */
  section?: LevelSectionRef | null
}

/** 小节及其隐藏位置解锁状态（/api/levels/sections） */
interface Section {
  id: string
  termId?: string
  title: string
  sortOrder: number
  /** 本节包含的基础关卡 id，有序 */
  levelIds: string[]
  /** 隐藏位置标识；为空表示本节无隐藏位置 */
  challengeKey: string
  enabled: boolean
  /** 节内普通题是否已全部完成 */
  completed: boolean
  status: string
  /** 隐藏位置是否已解锁 */
  unlocked: boolean
  /** 已解锁但位置内还有题没做完 → 需要提示学生 */
  newUnlocked: boolean
}

/** 关卡进度 */
interface LevelProgress {
  levelId: string
  status: LevelStatus
  score: number
  maxScore: number
  completedAt?: string
  attempts: number
}

/** 提交关卡答案 */
interface LevelSubmitPayload {
  levelId: string
  type: QuestionType
  /** 选择题/判断题答案 */
  answer?: string
  /** 代码题答案 */
  code?: string
}

/** 提交结果 */
interface LevelSubmitResult {
  score: number
  maxScore: number
  correct: boolean
  feedback: string
  /** 本次提交新解锁的成就徽章（后端自动判定） */
  unlockedBadges?: { id: string; name: string }[]
}

/** 隐藏挑战 */
interface Challenge {
  id: string
  title: string
  label: string
  category: string
  difficulty: 'medium' | 'hard' | 'extreme'
  order: number
  status: LevelStatus
  score: number
  hints: string[]
  question: Question
  unlocked: boolean
  /** 所属隐藏位置的标识 */
  sectionKey?: string
  /** 所属小节标题 */
  sectionTitle?: string
  /** 同一隐藏位置下的题目总数 */
  positionTotal?: number
  /** 同一隐藏位置下已完成的题数 */
  positionCompletedCount?: number
  /** 整个隐藏位置是否已全部完成 */
  positionCompleted?: boolean
}

/** 课堂小助手问答记录 */
interface QuestionRecord {
  id: string
  question: string
  answer: string
  status: string
  createdAt: string
  levelId?: string
  forwarded?: boolean
}

/** 课堂小助手提问请求 */
interface AskPayload {
  question: string
  levelId?: string
}

/** 课堂小助手提问结果 */
interface AskResult {
  id: string
  question: string
  answer: string
  status: string
  forwarded: boolean
}
