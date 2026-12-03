/**
 * 巡检列表页的纯函数逻辑。
 *
 * 抽出来的原因有两个：① 轮询该不该开、什么时候关，判错了就是空转或漏刷新，
 * 值得单独测；② 状态/触发方式/规划来源的文案散在模板三元表达式里，
 * 改一处容易漏一处。
 */

/** 运行状态 → 标签文案与配色 */
export const PATROL_STATUS_META: Record<
  PatrolRunStatus,
  { label: string; type: 'primary' | 'success' | 'danger' }
> = {
  running: { label: '执行中', type: 'primary' },
  completed: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
}

/** 触发方式文案：定时运行才是「自主」，手动点出来的不能混为一谈 */
export function patrolTriggerLabel(trigger: PatrolTrigger): string {
  return trigger === 'scheduled' ? '定时自主' : '手动'
}

/** 规划来源文案：规则兜底必须自报家门，不能让人以为是大模型规划的 */
export function patrolPlannerText(planner: PatrolPlanner | null | undefined): string {
  if (planner === 'llm') return '大模型'
  if (planner === 'rule') return '规则兜底'
  return '—'
}

/**
 * 是否仍在运行 —— 决定要不要开轮询。
 *
 * 三个来源任一为真即算运行中：后端状态、运行列表里的 running 记录、
 * 以及刚刚手动触发（后端还没把 running 记录写回来，靠本地标记先撑住）。
 * 少判一条就会出现「点了立即巡检但页面不刷新」。
 */
export function patrolIsRunning(
  justStarted: boolean,
  status: PatrolStatus | null,
  runs: PatrolRun[],
): boolean {
  return justStarted || !!status?.running || runs.some((run) => run.status === 'running')
}
