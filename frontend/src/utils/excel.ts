import * as XLSX from 'xlsx'

/** Excel 表头映射（中文表头 → 字段 key） */
const HEADER_MAP: Record<string, keyof LevelImportRow> = {
  关卡名称: 'title',
  知识点: 'category',
  题型: 'type',
  难度: 'difficulty',
  题干: 'questionTitle',
  选项A: 'optionA',
  选项B: 'optionB',
  选项C: 'optionC',
  选项D: 'optionD',
  正确答案: 'answer',
  代码模板: 'codeTemplate',
  提示: 'hints',
  是否为隐藏关卡: 'hidden',
  所属小节: 'sectionTitle',
}

/** 难度→分值 */
export function scoreOf(difficulty: string): number {
  if (difficulty === 'easy') return 10
  if (difficulty === 'medium') return 20
  if (difficulty === 'hard') return 30
  return 10
}

/** 解析 Excel 文件为导入预览项列表 */
export async function parseLevelExcel(file: File): Promise<LevelImportPreview[]> {
  const buf = await file.arrayBuffer()
  const wb = XLSX.read(buf, { type: 'array' })
  const ws = wb.Sheets[wb.SheetNames[0]]
  const json = XLSX.utils.sheet_to_json<Record<string, unknown>>(ws, { defval: '' })

  return json.map((raw, idx) => {
    const row: LevelImportRow = {
      title: '',
      category: '',
      type: '',
      difficulty: '',
      questionTitle: '',
    }
    // 按中文表头映射
    for (const [cnKey, field] of Object.entries(HEADER_MAP)) {
      const val = raw[cnKey]
      if (val !== undefined && val !== null) {
        row[field] = String(val).trim()
      }
    }
    return validateRow(row, idx)
  })
}

/** 校验单行并构造 LevelConfig */
function validateRow(row: LevelImportRow, idx: number): LevelImportPreview {
  const errors: string[] = []

  if (!row.title) errors.push('缺少关卡名称')
  if (!row.category) errors.push('缺少知识点')
  if (!row.type) errors.push('缺少题型')
  if (!row.difficulty) errors.push('缺少难度')
  if (!row.questionTitle) errors.push('缺少题干')

  const validTypes = ['choice', 'true-false', 'code']
  if (row.type && !validTypes.includes(row.type)) {
    errors.push(`题型应为 ${validTypes.join('/')}，实际为「${row.type}」`)
  }

  const validDifficulties = ['easy', 'medium', 'hard']
  if (row.difficulty && !validDifficulties.includes(row.difficulty)) {
    errors.push(`难度应为 ${validDifficulties.join('/')}，实际为「${row.difficulty}」`)
  }

  // 选择题校验
  if (row.type === 'choice') {
    if (!row.optionA || !row.optionB || !row.optionC || !row.optionD) {
      errors.push('选择题需要 4 个选项 A/B/C/D')
    }
    if (!row.answer || !['A', 'B', 'C', 'D'].includes(row.answer.toUpperCase())) {
      errors.push('选择题正确答案应为 A/B/C/D')
    }
  }

  // 判断题校验
  if (row.type === 'true-false') {
    const ans = row.answer ?? ''
    if (
      !['正确', '错误', 'true', 'false'].includes(ans.toLowerCase()) &&
      !['正确', '错误'].includes(ans)
    ) {
      errors.push('判断题正确答案应为「正确」或「错误」')
    }
  }

  // 「是否为隐藏关卡」：空 / 否 → 普通题；是 / true / 1 / 隐藏 → 隐藏题
  const hiddenRaw = (row.hidden ?? '').trim()
  const hiddenValues = ['是', 'true', '1', '隐藏', '隐藏关卡', 'y', 'yes']
  const isHidden = hiddenValues.includes(hiddenRaw.toLowerCase())
  if (
    hiddenRaw &&
    !isHidden &&
    !['否', 'false', '0', 'n', 'no'].includes(hiddenRaw.toLowerCase())
  ) {
    errors.push(`「是否为隐藏关卡」应填「是」或「否」，实际为「${hiddenRaw}」`)
  }
  // 隐藏题必须指明所属小节，否则无法确定它在哪一节完成后解锁
  if (isHidden && !row.sectionTitle) {
    errors.push('隐藏关卡必须填写「所属小节」')
  }

  if (errors.length > 0) {
    return { row, valid: false, error: `第 ${idx + 2} 行：${errors.join('；')}` }
  }

  // 构造 LevelConfig
  const hints = (row.hints ?? '')
    .split(/[；;]/)
    .map((h) => h.trim())
    .filter(Boolean)
  let question: Question

  if (row.type === 'choice') {
    question = {
      type: 'choice',
      title: row.questionTitle,
      correctAnswer: row.answer!.toUpperCase(),
      options: [
        { label: row.optionA!, value: 'A' },
        { label: row.optionB!, value: 'B' },
        { label: row.optionC!, value: 'C' },
        { label: row.optionD!, value: 'D' },
      ],
    }
  } else if (row.type === 'true-false') {
    const normalizedAnswer = ['正确', 'true'].includes(row.answer!.toLowerCase()) ? 'true' : 'false'
    question = {
      type: 'true-false',
      title: row.questionTitle,
      correctAnswer: normalizedAnswer,
    }
  } else {
    question = { type: 'code', title: row.questionTitle, codeTemplate: row.codeTemplate ?? '' }
  }

  // 隐藏题：在 question 上带 sectionKey，后端据此绑定到小节的隐藏位置
  const sectionTitle = (row.sectionTitle ?? '').trim()
  if (isHidden) {
    question = { ...question, sectionKey: sectionTitle }
  }

  const config: LevelConfig = {
    id: `lc-import-${idx}`,
    title: row.title,
    label: isHidden ? `隐藏题${idx + 1}` : `${row.category}导入题${idx + 1}`,
    category: isHidden ? `隐藏·${sectionTitle}` : row.category,
    type: isHidden ? 'challenge' : 'basic',
    order: 0, // 导入后端会分配
    status: 'locked',
    difficulty: row.difficulty as Difficulty,
    score: scoreOf(row.difficulty),
    hints,
    question,
    enabled: true,
    sectionTitle: sectionTitle || undefined,
  }

  return { row, valid: true, config }
}

/** 下载 Excel 模板 */
export function downloadLevelTemplate(): void {
  const headers = [
    '关卡名称',
    '知识点',
    '题型',
    '难度',
    '题干',
    '选项A',
    '选项B',
    '选项C',
    '选项D',
    '正确答案',
    '代码模板',
    '提示',
    '是否为隐藏关卡',
    '所属小节',
  ]
  const aoa = [headers]
  // 附一行示例，说明「所属小节」在隐藏题上的用法
  aoa.push([
    '示例：智能体的自主性',
    '智能体基础',
    'choice',
    'medium',
    '下列哪一项最能体现智能体的自主性？',
    '必须由人工逐步写好指令',
    '能根据环境反馈自行决定下一步',
    '运行速度更快',
    '只能离线运行',
    'B',
    '',
    '先想自主决策的含义',
    '是',
    '第一小节 · 智能体基础',
  ])
  const ws = XLSX.utils.aoa_to_sheet(aoa)
  // 列宽
  ws['!cols'] = headers.map(() => ({ wch: 18 }))
  const wb = XLSX.utils.book_new()
  XLSX.utils.book_append_sheet(wb, ws, '关卡导入')
  XLSX.writeFile(wb, '关卡导入模板.xlsx')
}

// ── 学生批量导入 ──

/** 学生 Excel 表头映射（中文表头 → 字段 key） */
const STUDENT_HEADER_MAP: Record<string, keyof StudentImportRow> = {
  学号: 'studentNo',
  姓名: 'realName',
  班级: 'className',
  密码: 'password',
}

/** 解析学生 Excel 文件为导入预览项列表 */
export async function parseStudentExcel(file: File): Promise<StudentImportPreview[]> {
  const buf = await file.arrayBuffer()
  const wb = XLSX.read(buf, { type: 'array' })
  const ws = wb.Sheets[wb.SheetNames[0]]
  const json = XLSX.utils.sheet_to_json<Record<string, unknown>>(ws, { defval: '' })

  // 文件内学号去重
  const seen = new Set<string>()
  return json.map((raw, idx) => {
    const row: StudentImportRow = { studentNo: '', realName: '' }
    for (const [cnKey, field] of Object.entries(STUDENT_HEADER_MAP)) {
      const val = raw[cnKey]
      if (val !== undefined && val !== null) {
        row[field] = String(val).trim()
      }
    }
    return validateStudentRow(row, idx, seen)
  })
}

/** 校验单行学生数据 */
function validateStudentRow(
  row: StudentImportRow,
  idx: number,
  seen: Set<string>,
): StudentImportPreview {
  const errors: string[] = []

  if (!row.studentNo) errors.push('缺少学号')
  if (!row.realName) errors.push('缺少姓名')

  // 文件内学号重复
  if (row.studentNo && seen.has(row.studentNo)) {
    errors.push(`学号「${row.studentNo}」在文件内重复`)
  }
  if (row.studentNo) seen.add(row.studentNo)

  if (errors.length > 0) {
    return { row, valid: false, error: `第 ${idx + 2} 行：${errors.join('；')}` }
  }
  return { row, valid: true }
}

/** 下载学生导入 Excel 模板 */
export function downloadStudentTemplate(): void {
  const headers = ['学号', '姓名', '班级', '密码']
  const aoa = [headers]
  const ws = XLSX.utils.aoa_to_sheet(aoa)
  ws['!cols'] = headers.map(() => ({ wch: 16 }))
  const wb = XLSX.utils.book_new()
  XLSX.utils.book_append_sheet(wb, ws, '学生导入')
  XLSX.writeFile(wb, '学生导入模板.xlsx')
}
