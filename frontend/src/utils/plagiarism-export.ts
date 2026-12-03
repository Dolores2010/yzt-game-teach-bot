import * as XLSX from 'xlsx'

/** 风险等级中文标签 */
const RISK_LABEL: Record<string, string> = {
  high: '高风险',
  medium: '中风险',
  low: '低风险',
}

/** 审核状态中文标签 */
const STATUS_LABEL: Record<string, string> = {
  pending: '待处理',
  confirmed: '已确认抄袭',
  dismissed: '已驳回',
}

/** 导出查重结果表格为 Excel 文件（复用 SheetJS） */
export function exportRecordsExcel(records: PlagiarismRecord[], taskName: string): void {
  const headers = [
    '学生A',
    '学生B',
    '风险等级',
    '综合相似度',
    '代码相似度',
    '报告相似度',
    '状态',
    '检测时间',
  ]
  const rows = records.map((r) => [
    r.student_a_name,
    r.student_b_name,
    RISK_LABEL[r.risk_level] ?? r.risk_level,
    `${(r.combined_similarity * 100).toFixed(1)}%`,
    `${(r.code_similarity * 100).toFixed(1)}%`,
    `${(r.report_similarity * 100).toFixed(1)}%`,
    STATUS_LABEL[r.status] ?? r.status,
    r.created_at,
  ])
  const ws = XLSX.utils.aoa_to_sheet([headers, ...rows])
  ws['!cols'] = headers.map((_, i) => ({ wch: i < 2 ? 14 : i >= 6 ? 20 : 12 }))
  const wb = XLSX.utils.book_new()
  XLSX.utils.book_append_sheet(wb, ws, '查重结果')
  const safe = (taskName || '查重结果').replace(/[\\/:*?"<>|]/g, '_')
  XLSX.writeFile(wb, `${safe}_查重结果.xlsx`)
}
