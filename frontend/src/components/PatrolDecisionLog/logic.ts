/**
 * 巡检决策日志的纯函数逻辑。
 *
 * 从组件里抽出来的原因：这些判定（哪个阶段用什么标签、哪些明细必须展示、
 * 动作状态怎么翻译）是产品的**硬规则**——被拒绝与被冷却跳过的动作必须看得见，
 * 不能因为界面改版就悄悄消失。抽成不依赖 Vue 的纯函数后可以用 `node --test`
 * 直接验证，无需引入 jsdom / 测试框架。
 */

/** 时间线节点颜色 */
export type PatrolTagType = 'primary' | 'success' | 'warning' | 'danger' | 'info'

/** trace 里的工具/动作 → 展示名与配色 */
const TOOL_META: Record<string, { label: string; type: PatrolTagType }> = {
  scan: { label: '扫描学情', type: 'info' },
  detect: { label: '异常检测', type: 'primary' },
  plan: { label: '规划动作', type: 'primary' },
  guard: { label: '安全闸 / 记忆', type: 'warning' },
  alert_teacher: { label: '教师预警', type: 'success' },
  ingest_knowledge: { label: '知识入库', type: 'success' },
  push_material: { label: '资料推送', type: 'success' },
  observe: { label: '仅观察', type: 'info' },
  error: { label: '执行异常', type: 'danger' },
}

/** 工具标识 → 中文展示名；未知标识原样返回，避免把新工具显示成空白 */
export function toolLabel(tool: string): string {
  return TOOL_META[tool]?.label ?? tool
}

/** 动作执行状态（模板里避免直接比较 unknown） */
export function actionStatus(step: PatrolTraceStep): string | null {
  const status = step.detail?.status
  return typeof status === 'string' ? status : null
}

/** 时间线节点类型：失败压过一切，冷却/无对象跳过用 warning 标出来 */
export function itemType(step: PatrolTraceStep): PatrolTagType {
  const status = actionStatus(step)
  if (status === 'failed') return 'danger'
  if (status === 'skipped') return 'warning'
  return TOOL_META[step.tool]?.type ?? 'info'
}

/** 动作状态标签文案；非动作步骤（扫描/检测/规划）不显示标签 */
export function statusLabel(step: PatrolTraceStep): string | null {
  const status = actionStatus(step)
  if (status === 'executed') return '已执行'
  if (status === 'skipped') return '已跳过'
  if (status === 'failed') return '失败'
  return null
}

/** 动作状态标签配色 */
export function statusTagType(step: PatrolTraceStep): 'success' | 'warning' | 'danger' {
  const status = actionStatus(step)
  if (status === 'skipped') return 'warning'
  if (status === 'failed') return 'danger'
  return 'success'
}

/** 一次运行的总耗时（毫秒） */
export function totalElapsedMs(steps: PatrolTraceStep[]): number {
  return steps.reduce((sum, step) => sum + (step.elapsedMs || 0), 0)
}

/**
 * 把结构化明细翻译成人能读的几行，避免直接糊一段 JSON 给评委看。
 *
 * 规划项、被拒绝项、冷却跳过项、工具执行结果四类都要列出——
 * 「它拒绝了什么、为什么拒绝」与「它执行了什么」同等重要。
 */
export function detailLines(step: PatrolTraceStep): string[] {
  const detail = step.detail ?? {}
  const lines: string[] = []

  const actions = detail.actions
  if (Array.isArray(actions)) {
    for (const raw of actions) {
      const item = raw as { findingId?: string; action?: string; rationale?: string }
      lines.push(
        `规划：${item.findingId ?? '?'} · ${toolLabel(item.action ?? '')} —— ${item.rationale ?? ''}`,
      )
    }
  }

  const rejected = detail.rejected
  if (Array.isArray(rejected)) {
    for (const raw of rejected) {
      const item = raw as { item?: { findingId?: string; action?: string }; reason?: string }
      lines.push(
        `拒绝：${item.item?.findingId ?? '?'} · ${item.item?.action ?? '?'} —— ${item.reason ?? ''}`,
      )
    }
  }

  const cooldown = detail.cooldown
  if (Array.isArray(cooldown)) {
    for (const raw of cooldown) {
      const item = raw as { findingId?: string; action?: string; reason?: string }
      lines.push(
        `冷却跳过：${item.findingId ?? '?'} · ${toolLabel(item.action ?? '')} —— ${item.reason ?? ''}`,
      )
    }
  }

  const result = detail.result
  if (result && typeof result === 'object') {
    const outcome = result as Record<string, unknown>
    if (typeof outcome.sent === 'number') lines.push(`通知发送：${outcome.sent} 条`)
    if (typeof outcome.deduped === 'number' && outcome.deduped > 0) {
      lines.push(`冷却期内已提醒过：${outcome.deduped} 条`)
    }
    if (typeof outcome.chunks === 'number') lines.push(`知识切片：${outcome.chunks} 个`)
    if (typeof outcome.doc === 'string') lines.push(`知识条目：${outcome.doc}`)
    if (typeof outcome.error === 'string') lines.push(`错误：${outcome.error}`)
    const sources = outcome.sources
    if (Array.isArray(sources)) {
      lines.push(
        `推送资料：${sources
          .map((source) => (source as { doc?: string }).doc ?? '未命名资料')
          .join('、')}`,
      )
    }
  }

  return lines
}

/** 该步是否有可展开的明细 */
export function hasDetail(step: PatrolTraceStep): boolean {
  return detailLines(step).length > 0
}
