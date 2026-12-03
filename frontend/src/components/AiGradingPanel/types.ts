/** 批阅智能体面板的展示模型 */

/** 决策标签的视觉映射 */
export interface DecisionMeta {
  /** 标签文案 */
  label: string
  /** Element Plus 标签类型 */
  type: 'success' | 'warning' | 'info'
  /** 面板顶部的一句话说明 */
  hint: string
}

/** 轨迹步骤的工具名 → 中文名映射表类型 */
export type ToolLabelMap = Record<string, string>

/** 面板对外事件：一键采纳 AI 的分数与评语 */
export interface AdoptPayload {
  score: number
  comment: string
}
