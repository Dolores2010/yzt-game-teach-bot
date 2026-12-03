/** 批阅智能体面板的展示常量 */
import type { DecisionMeta, ToolLabelMap } from './types'

/** 决策 → 标签文案与配色 */
export const DECISION_META: Record<AiGradingAction, DecisionMeta> = {
  auto_graded: {
    label: '自动定分',
    type: 'success',
    hint: '证据充分且自评置信度达标，智能体已直接定分',
  },
  needs_review: {
    label: '流转教师',
    type: 'warning',
    hint: '智能体判断自己把握不足或命中安全闸，主动交由教师裁定',
  },
  failed: {
    label: '批阅未完成',
    type: 'info',
    hint: '智能体未能完成批阅，本次提交保持待人工批阅',
  },
}

/** 工具名 → 教师可读的中文名 */
export const TOOL_LABELS: ToolLabelMap = {
  fetch_rubric: '读取评分要点',
  retrieve_rubric: '检索课程资料',
  static_check: '静态检查',
  template_diff: '比对代码模板',
  peer_similarity: '同题雷同比对',
  llm_judge: '逐项评判',
  decide: '决策',
}
