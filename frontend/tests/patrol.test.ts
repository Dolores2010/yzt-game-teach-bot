/**
 * 巡检页纯逻辑单元测试。
 *
 * 跑法：cd frontend && npm run test:unit
 * 用 Node 内置 test runner + 类型擦除直接跑 TypeScript，**不引入 vitest / jsdom**：
 * 被测对象是从组件里抽出来的纯函数，没有 DOM 参与，多一个测试框架只是多一层依赖。
 *
 * 覆盖三条在产品上不能说错的事：
 * ① 什么情况下算「还在运行」（判错就空转或漏刷新）；
 * ② 被拒绝 / 被冷却跳过的动作必须出现在决策日志里（答辩时最能说明「它在想什么」）；
 * ③ 状态标签不能把跳过说成失败、也不能把规则兜底说成大模型。
 */
import assert from 'node:assert/strict'
import { test } from 'node:test'

import {
  detailLines,
  itemType,
  statusLabel,
  statusTagType,
  toolLabel,
} from '../src/components/PatrolDecisionLog/logic.ts'
import {
  PATROL_STATUS_META,
  patrolIsRunning,
  patrolPlannerText,
  patrolTriggerLabel,
} from '../src/views/teacher/patrol/logic.ts'

function statusOf(running: boolean): PatrolStatus {
  return { running } as unknown as PatrolStatus
}

function runOf(status: PatrolRunStatus): PatrolRun {
  return { id: `ptr_${status}`, status } as unknown as PatrolRun
}

function stepOf(tool: string, detail?: Record<string, unknown>): PatrolTraceStep {
  return { step: 1, tool, observation: '观察结论', elapsedMs: 5, detail }
}

test('轮询判据：三种「运行中」来源任一为真就该继续轮询', () => {
  // 后端状态说在跑
  assert.equal(patrolIsRunning(false, statusOf(true), []), true)
  // 后端状态还没刷新，但运行列表里已有 running 记录
  assert.equal(patrolIsRunning(false, statusOf(false), [runOf('running')]), true)
  // 刚点「立即巡检」，后端尚未写回 running 记录，靠本地标记撑住
  assert.equal(patrolIsRunning(true, null, []), true)
  // 全部结束 → 必须停掉轮询，不能空转
  assert.equal(patrolIsRunning(false, statusOf(false), [runOf('completed')]), false)
  assert.equal(patrolIsRunning(false, statusOf(false), []), false)
})

test('决策日志：被拒绝与被冷却跳过的动作必须出现在明细里', () => {
  const lines = detailLines(
    stepOf('plan', {
      actions: [{ findingId: 'f1', action: 'alert_teacher', rationale: '危险异常需预警' }],
      rejected: [{ item: { findingId: 'f2', action: 'push_material' }, reason: '未知异常引用' }],
      cooldown: [{ findingId: 'f3', action: 'alert_teacher', reason: '72 小时内已预警过' }],
    }),
  )

  assert.ok(
    lines.some((line) => line.startsWith('规划：f1') && line.includes('教师预警')),
    '规划项应翻译成中文动作名',
  )
  assert.ok(
    lines.some((line) => line.startsWith('拒绝：f2') && line.includes('未知异常引用')),
    '被拒绝的动作不能隐藏，必须连同拒绝理由一起展示',
  )
  assert.ok(
    lines.some((line) => line.startsWith('冷却跳过：f3') && line.includes('72 小时')),
    '冷却跳过同样要展示，否则看不出「它记得」',
  )

  // 工具执行结果也要落成可读文字，而不是糊一段 JSON
  const resultLines = detailLines(stepOf('alert_teacher', { result: { sent: 2, deduped: 1 } }))
  assert.deepEqual(resultLines, ['通知发送：2 条', '冷却期内已提醒过：1 条'])

  // 未知工具名不吞掉，原样露出，便于发现新工具漏配文案
  assert.equal(toolLabel('brand_new_tool'), 'brand_new_tool')
})

test('状态标签：跳过 ≠ 失败，规则兜底 ≠ 大模型', () => {
  assert.equal(statusLabel(stepOf('alert_teacher', { status: 'skipped' })), '已跳过')
  assert.equal(statusTagType(stepOf('alert_teacher', { status: 'skipped' })), 'warning')
  assert.equal(itemType(stepOf('alert_teacher', { status: 'skipped' })), 'warning')

  assert.equal(statusLabel(stepOf('alert_teacher', { status: 'failed' })), '失败')
  assert.equal(itemType(stepOf('alert_teacher', { status: 'failed' })), 'danger')

  assert.equal(statusLabel(stepOf('alert_teacher', { status: 'executed' })), '已执行')
  assert.equal(itemType(stepOf('alert_teacher', { status: 'executed' })), 'success')

  // 扫描 / 检测 / 规划不是动作，不该出现动作标签
  assert.equal(statusLabel(stepOf('scan')), null)
  assert.equal(itemType(stepOf('scan')), 'info')

  assert.equal(patrolPlannerText('llm'), '大模型')
  assert.equal(patrolPlannerText('rule'), '规则兜底')
  assert.equal(patrolPlannerText(null), '—')
  assert.equal(patrolTriggerLabel('scheduled'), '定时自主')
  assert.equal(patrolTriggerLabel('manual'), '手动')
  assert.equal(PATROL_STATUS_META.failed.label, '失败')
})
