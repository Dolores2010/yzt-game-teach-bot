<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { TableInstance } from 'element-plus'
import {
  Upload,
  FolderOpened,
  Document,
  Refresh,
  Setting,
  VideoPlay,
  Plus,
  Clock,
  Warning,
  Delete,
  Download,
} from '@element-plus/icons-vue'
import {
  getFolders,
  createFolder,
  updateFolder,
  deleteFolder,
  getFilesByFolder,
  uploadAssignmentFile,
  deleteAssignmentFile,
  getPlagiarismTasks,
  createPlagiarismTask,
  createPlagiarismTaskFromFiles,
  deletePlagiarismTask,
  getPlagiarismRecords,
  updatePlagiarismStatus,
  flagPlagiarismRecord,
  getPlagiarismConfig,
  updatePlagiarismConfig,
  getPlagiarismTemplates,
  uploadPlagiarismTemplate,
} from '@/api/modules/plagiarism'
import { formatDate, formatFileSize } from '@/utils/format'
import { exportRecordsExcel } from '@/utils/plagiarism-export'
import { getTermId } from '@/utils/storage'
import { useLoading } from '@/composables/useLoading'

const { loading, withLoading } = useLoading()

const activeTab = ref<'files' | 'tasks' | 'results'>('files')
const folders = ref<AssignmentFolder[]>([])
const files = ref<AssignmentFile[]>([])
const tasks = ref<PlagiarismTask[]>([])
const records = ref<PlagiarismRecord[]>([])
const selectedResultTaskId = ref<string>('')
const searchKeyword = ref('')
const config = ref<PlagiarismConfig>({ threshold: 0.7, code_weight: 0.4, report_weight: 0.6 })

const showConfigDialog = ref(false)
const configForm = ref({ threshold: 70, code_weight: 40, report_weight: 60 })

const showNewFolderDialog = ref(false)
const newFolderName = ref('')
const currentParentFolder = ref<AssignmentFolder | null>(null)

const showRenameDialog = ref(false)
const renameFolderName = ref('')
const renameFolder = ref<AssignmentFolder | null>(null)

const selectedFolder = ref<AssignmentFolder | null>(null)
const currentPath = ref<string[]>([])

const uploadInputRef = ref<HTMLInputElement | null>(null)
const checkInputRef = ref<HTMLInputElement | null>(null)

// ---------- 新建查重任务对话框 ----------
const showCreateTaskDialog = ref(false)
const createTaskForm = reactive({
  name: '',
  mode: 'files' as 'files' | 'folder',
  folderId: '',
})
const createTaskWeights = reactive({ threshold: 70, code_weight: 40, report_weight: 60 })
const dialogFolderFilter = ref<string>('')
const dialogFiles = ref<AssignmentFile[]>([])
const selectedFileIds = ref<string[]>([])
const dialogFolderFileCount = ref(0)
const submittingTask = ref(false)
const dialogTableRef = ref()

// 报告模板（去除模板公共文字）
const templates = ref<PlagiarismTemplate[]>([])
const selectedTemplateId = ref<string>('')
const templateInputRef = ref<HTMLInputElement | null>(null)

// 查重结果视图：表格 / 关系图
const resultView = ref<'table' | 'graph'>('table')
const graphRef = ref<{ exportPng: (name: string) => void; highlight: (id: string) => void } | null>(
  null,
)
const selectedGraphStudent = ref<{ id: string; name: string } | null>(null)

/** 选中学生的相似同伴清单（按综合相似度降序） */
const selectedStudentPeers = computed(() => {
  const sel = selectedGraphStudent.value
  if (!sel) return []
  const peers = records.value
    .filter((r) => r.student_a_id === sel.id || r.student_b_id === sel.id)
    .map((r) => {
      const isA = r.student_a_id === sel.id
      return {
        id: isA ? r.student_b_id : r.student_a_id,
        name: isA ? r.student_b_name : r.student_a_name,
        combined_similarity: r.combined_similarity,
        code_similarity: r.code_similarity,
        report_similarity: r.report_similarity,
        risk_level: r.risk_level,
      }
    })
  return peers.sort((a, b) => b.combined_similarity - a.combined_similarity)
})

/** 文件夹路径分隔符；下拉可容纳的最大字符数，超出则截断头部保留尾部 */
const FOLDER_PATH_SEPARATOR = ' / '
const FOLDER_PATH_MAX_LEN = 38

/**
 * 路径过长时优先保留尾部——末级文件夹最能标识目标，头部以 … 代替。
 * 尽量按层级整段裁剪；末级名称本身就超长时，退化为按字符保尾。
 */
function ellipsisPathHead(path: string, max = FOLDER_PATH_MAX_LEN): string {
  if (path.length <= max) return path

  const segments = path.split(FOLDER_PATH_SEPARATOR)
  const kept: string[] = [segments[segments.length - 1]]
  for (let i = segments.length - 2; i >= 0; i--) {
    const candidate = [segments[i], ...kept].join(FOLDER_PATH_SEPARATOR)
    if (`…${FOLDER_PATH_SEPARATOR}${candidate}`.length > max) break
    kept.unshift(segments[i])
  }

  const tail = kept.join(FOLDER_PATH_SEPARATOR)
  if (tail.length >= max) return `…${tail.slice(tail.length - max + 1)}`
  return `…${FOLDER_PATH_SEPARATOR}${tail}`
}

/** 扁平化文件夹树为下拉选项：label 为完整路径（过长保尾），fullPath 供悬停查看 */
const folderOptions = computed(() => {
  const options: { value: string; label: string; fullPath: string }[] = []
  const walk = (list: AssignmentFolder[], prefix: string) => {
    list.forEach((f) => {
      const fullPath = prefix ? `${prefix}${FOLDER_PATH_SEPARATOR}${f.folder_name}` : f.folder_name
      options.push({ value: f.folder_id, label: ellipsisPathHead(fullPath), fullPath })
      if (f.children?.length) walk(f.children, fullPath)
    })
  }
  walk(folders.value, '')
  return options
})

const statusMap: Record<
  string,
  { label: string; type: 'success' | 'warning' | 'danger' | 'info' }
> = {
  pending: { label: '待处理', type: 'warning' },
  processed: { label: '已处理', type: 'success' },
  failed: { label: '失败', type: 'danger' },
  processing: { label: '处理中', type: 'info' },
  completed: { label: '已完成', type: 'success' },
}

const riskMap: Record<string, { label: string; type: 'danger' | 'warning' | 'success' }> = {
  high: { label: '高风险', type: 'danger' },
  medium: { label: '中风险', type: 'warning' },
  low: { label: '低风险', type: 'success' },
}

const filteredFiles = computed(() => {
  if (!searchKeyword.value) return files.value
  return files.value.filter(
    (f) =>
      f.file_name.toLowerCase().includes(searchKeyword.value.toLowerCase()) ||
      f.assignment_name.toLowerCase().includes(searchKeyword.value.toLowerCase()),
  )
})

const pendingRecords = computed(() => records.value.filter((r) => r.status === 'pending'))
const confirmedRecords = computed(() => records.value.filter((r) => r.status === 'confirmed'))
const dismissedRecords = computed(() => records.value.filter((r) => r.status === 'dismissed'))

/** 当前查重结果所属的任务（用于展示任务概要 / 失败原因） */
const selectedResultTask = computed(
  () => tasks.value.find((t) => t.task_id === selectedResultTaskId.value) || null,
)

async function fetchFolders() {
  try {
    const { data } = await getFolders({ assignment_id: 'default' })
    folders.value = buildFolderTree(data.data || [])
  } catch {
    // 不静默吞掉：目录树被清空后，「后端不可用」与「本学期确实没有文件夹」
    // 在界面上完全一样，作业「看不见」时无从判断是哪一种。
    folders.value = []
    ElMessage.error('加载文件夹失败，请确认后端服务与当前学期是否正常')
  }
}

function buildFolderTree(folderList: AssignmentFolder[]): AssignmentFolder[] {
  const map = new Map<string, AssignmentFolder>()
  const rootFolders: AssignmentFolder[] = []

  folderList.forEach((folder) => {
    map.set(folder.folder_id, { ...folder, children: [] })
  })

  folderList.forEach((folder) => {
    const current = map.get(folder.folder_id)!
    if (folder.parent_id && map.has(folder.parent_id)) {
      map.get(folder.parent_id)!.children!.push(current)
    } else {
      rootFolders.push(current)
    }
  })

  return rootFolders
}

async function fetchFiles(folderId?: string) {
  await withLoading(async () => {
    try {
      const { data } = await getFilesByFolder(folderId)
      files.value = data.data.items
    } catch {
      ElMessage.error('加载文件列表失败')
    }
  })
}

async function fetchTasks() {
  await withLoading(async () => {
    try {
      const { data } = await getPlagiarismTasks()
      tasks.value = data.data.items
      // 保持「查重结果」选中的任务有效：默认选最新任务；被删除则回退
      const exists = tasks.value.some((t) => t.task_id === selectedResultTaskId.value)
      if (!selectedResultTaskId.value || !exists) {
        selectedResultTaskId.value = tasks.value[0]?.task_id ?? ''
      }
      if (selectedResultTaskId.value) {
        await fetchRecordsForTask(selectedResultTaskId.value)
      } else {
        records.value = []
      }
    } catch {
      ElMessage.error('加载任务列表失败')
    }
  })
  syncTaskPolling()
}

/** 任务轮询间隔（毫秒） */
const TASK_POLL_INTERVAL = 5000
let taskPollTimer: ReturnType<typeof setInterval> | null = null

/**
 * 轮询刷新查重任务状态。
 *
 * 查重跑在后端进程内的后台线程里，跑完不会通知前端；没有轮询时任务即使已经
 * 结束，界面也会一直停在「处理中」，表现为「查重任务一直没有结束」。
 * 仅在存在 processing 任务时开表，全部收敛即停，避免空转请求。
 */
function syncTaskPolling() {
  const running = tasks.value.some((t) => t.status === 'processing')
  if (running && !taskPollTimer) {
    taskPollTimer = setInterval(pollTasksOnce, TASK_POLL_INTERVAL)
  } else if (!running && taskPollTimer) {
    stopTaskPolling()
  }
}

function stopTaskPolling() {
  if (taskPollTimer) {
    clearInterval(taskPollTimer)
    taskPollTimer = null
  }
}

/** 轮询单次：静默拉取（不占用全局 loading 遮罩），任务收敛时提示并刷新结果 */
async function pollTasksOnce() {
  const runningIds = tasks.value.filter((t) => t.status === 'processing').map((t) => t.task_id)
  try {
    const { data } = await getPlagiarismTasks()
    tasks.value = data.data.items
  } catch {
    // 轮询失败不打扰用户：下一轮会再试，手动刷新仍会给出明确报错
    return
  }
  const settled = tasks.value.filter(
    (t) => runningIds.includes(t.task_id) && t.status !== 'processing',
  )
  for (const task of settled) {
    const label = task.assignment_name || task.task_id
    if (task.status === 'failed') {
      ElMessage.error(`查重任务「${label}」失败：${task.error_msg || '未知原因'}`)
    } else {
      ElMessage.success(`查重任务「${label}」已完成`)
    }
  }
  if (settled.some((t) => t.task_id === selectedResultTaskId.value)) {
    await fetchRecordsForTask(selectedResultTaskId.value)
  }
  syncTaskPolling()
}

/** 按任务加载查重记录（查重结果与任务一一对应） */
async function fetchRecordsForTask(taskId: string) {
  try {
    const { data } = await getPlagiarismRecords({ task_id: taskId })
    records.value = data.data.items
  } catch {
    ElMessage.error('加载查重记录失败')
    records.value = []
  }
}

/** 从任务列表跳转到该任务的查重结果 */
async function viewTaskResults(task: PlagiarismTask) {
  selectedResultTaskId.value = task.task_id
  activeTab.value = 'results'
  await fetchRecordsForTask(task.task_id)
}

/** 切换查重结果所属任务 */
async function onResultTaskChange(taskId: string) {
  selectedGraphStudent.value = null
  if (taskId) {
    await fetchRecordsForTask(taskId)
  } else {
    records.value = []
  }
}

/** 关系图节点点击：在侧栏显示该学生的相似清单并高亮其链路 */
function onGraphSelectStudent(payload: { id: string; name: string }) {
  selectedGraphStudent.value = payload
  graphRef.value?.highlight(payload.id)
}

/** 导出查重结果：表格视图导出 Excel，关系图视图导出 PNG */
function handleExport() {
  if (!records.value.length) return
  const taskName =
    selectedResultTask.value?.assignment_name || selectedResultTaskId.value || '查重结果'
  if (resultView.value === 'graph') {
    graphRef.value?.exportPng(`${taskName.replace(/[\\/:*?"<>|]/g, '_')}_关系图.png`)
  } else {
    exportRecordsExcel(records.value, taskName)
  }
}

/** 查看任务失败原因 */
function showTaskError(task: PlagiarismTask) {
  ElMessageBox.alert(task.error_msg || '未知原因', '任务失败原因', {
    type: 'error',
    confirmButtonText: '知道了',
  })
}

/** 删除查重任务（连同其结果） */
async function handleDeleteTask(task: PlagiarismTask) {
  if (task.status === 'processing') {
    ElMessage.warning('任务正在处理中，无法删除')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确定删除查重任务「${task.assignment_name || task.task_id}」及其全部结果吗？`,
      '删除确认',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deletePlagiarismTask(task.task_id)
    ElMessage.success('删除成功')
    if (selectedResultTaskId.value === task.task_id) {
      selectedResultTaskId.value = ''
    }
    fetchTasks()
  } catch {
    ElMessage.error('删除失败')
  }
}

async function fetchConfig() {
  try {
    const { data } = await getPlagiarismConfig()
    config.value = data.data || { threshold: 0.7, code_weight: 0.4, report_weight: 0.6 }
    configForm.value = {
      threshold: config.value.threshold * 100,
      code_weight: config.value.code_weight * 100,
      report_weight: config.value.report_weight * 100,
    }
  } catch {
    config.value = { threshold: 0.7, code_weight: 0.4, report_weight: 0.6 }
  }
}

/**
 * 上次浏览目录的记忆键（按学期隔离）。
 *
 * 不记忆的话，刷新后一律落到根目录，而根目录只列 ``folder_id IS NULL`` 的文件——
 * 上传进子文件夹的作业看起来就是「刷新后不见了」，尽管数据库里都在。
 */
const FOLDER_MEMO_PREFIX = 'yzt_plagiarism_folder'

function folderMemoKey(): string {
  return `${FOLDER_MEMO_PREFIX}:${getTermId() || ''}`
}

function selectFolder(folder: AssignmentFolder | null) {
  selectedFolder.value = folder
  if (folder) {
    currentPath.value = getFolderPath(folder)
  } else {
    currentPath.value = ['根目录']
  }
  try {
    if (folder) {
      sessionStorage.setItem(folderMemoKey(), folder.folder_id)
    } else {
      sessionStorage.removeItem(folderMemoKey())
    }
  } catch {
    // 隐私模式下 sessionStorage 不可用，记不住目录不影响功能
  }
  fetchFiles(folder?.folder_id)
}

/** 挂载时恢复上次浏览的目录：须等文件夹树到位才能按 id 还原 */
async function restoreLastFolder() {
  await fetchFolders()
  let memo: string | null = null
  try {
    memo = sessionStorage.getItem(folderMemoKey())
  } catch {
    // 隐私模式下 sessionStorage 不可用，退回根目录
  }
  selectFolder((memo && findFolderById(folders.value, memo)) || null)
}

function getFolderPath(folder: AssignmentFolder): string[] {
  const path: string[] = [folder.folder_name]
  let parentId = folder.parent_id
  while (parentId) {
    const parent = findFolderById(folders.value, parentId)
    if (parent) {
      path.unshift(parent.folder_name)
      parentId = parent.parent_id
    } else {
      break
    }
  }
  path.unshift('根目录')
  return path
}

function findFolderById(
  folders: AssignmentFolder[],
  folderId: string,
): AssignmentFolder | undefined {
  for (const folder of folders) {
    if (folder.folder_id === folderId) return folder
    if (folder.children) {
      const found = findFolderById(folder.children, folderId)
      if (found) return found
    }
  }
  return undefined
}

function openNewFolderDialog(parentFolder: AssignmentFolder | null) {
  currentParentFolder.value = parentFolder
  newFolderName.value = ''
  showNewFolderDialog.value = true
}

async function handleCreateFolder() {
  if (!newFolderName.value.trim()) {
    ElMessage.warning('请输入文件夹名称')
    return
  }
  try {
    await createFolder({
      folder_name: newFolderName.value.trim(),
      parent_id: currentParentFolder.value?.folder_id,
      assignment_id: 'default',
    })
    ElMessage.success('文件夹创建成功')
    showNewFolderDialog.value = false
    fetchFolders()
  } catch {
    ElMessage.error('创建失败')
  }
}

function openRenameDialog(folder: AssignmentFolder) {
  renameFolder.value = folder
  renameFolderName.value = folder.folder_name
  showRenameDialog.value = true
}

async function handleRenameFolder() {
  if (!renameFolderName.value.trim() || !renameFolder.value) {
    ElMessage.warning('请输入文件夹名称')
    return
  }
  try {
    await updateFolder(renameFolder.value.folder_id, { folder_name: renameFolderName.value.trim() })
    ElMessage.success('文件夹重命名成功')
    showRenameDialog.value = false
    fetchFolders()
  } catch {
    ElMessage.error('重命名失败')
  }
}

async function handleDeleteFolder(folder: AssignmentFolder) {
  try {
    await ElMessageBox.confirm(
      `确定要删除文件夹 "${folder.folder_name}" 及其所有内容吗？`,
      '提示',
      {
        type: 'warning',
      },
    )
    await deleteFolder(folder.folder_id)
    ElMessage.success('文件夹删除成功')
    if (selectedFolder.value?.folder_id === folder.folder_id) {
      selectFolder(null)
    }
    fetchFolders()
  } catch {
    // 用户取消删除
  }
}

async function handleFileUpload(event: Event) {
  const target = event.target as HTMLInputElement
  const files = Array.from(target.files || [])
  if (!files.length) return

  await withLoading(async () => {
    let successCount = 0
    let failCount = 0
    for (const file of files) {
      try {
        const formData = new FormData()
        formData.append('file', file)
        formData.append('assignment_name', file.name.replace('.zip', ''))
        if (selectedFolder.value) {
          formData.append('folder_id', selectedFolder.value.folder_id)
        }
        await uploadAssignmentFile(formData)
        successCount++
      } catch {
        failCount++
      }
    }
    if (successCount > 0) {
      ElMessage.success(
        `成功上传 ${successCount} 个文件${failCount > 0 ? `，失败 ${failCount} 个` : ''}`,
      )
      fetchFiles(selectedFolder.value?.folder_id)
    } else {
      ElMessage.error('所有文件上传失败')
    }
  })
  target.value = ''
}

async function handleDeleteFile(file: AssignmentFile) {
  try {
    await ElMessageBox.confirm(`确定要删除文件 "${file.file_name}" 吗？`, '提示', {
      type: 'warning',
    })
    await deleteAssignmentFile(file.file_id)
    ElMessage.success('文件删除成功')
    fetchFiles(selectedFolder.value?.folder_id)
  } catch {
    // 用户取消删除
  }
}

/** 从文件卡片点击「查重」：打开新建任务对话框并预选该文件 */
function handleCreateTask(file: AssignmentFile) {
  openCreateTaskDialog(file)
}

/** 打开新建查重任务对话框（可选预选一个文件） */
async function openCreateTaskDialog(preselect?: AssignmentFile) {
  createTaskForm.name = ''
  createTaskForm.mode = 'files'
  createTaskForm.folderId = ''
  createTaskWeights.threshold = Math.round(config.value.threshold * 100)
  createTaskWeights.code_weight = Math.round(config.value.code_weight * 100)
  createTaskWeights.report_weight = Math.round(config.value.report_weight * 100)
  selectedFileIds.value = []
  dialogFolderFileCount.value = 0
  selectedTemplateId.value = ''
  dialogFolderFilter.value = preselect?.folder_id ?? selectedFolder.value?.folder_id ?? ''
  showCreateTaskDialog.value = true
  await loadDialogFiles(dialogFolderFilter.value)
  if (preselect) {
    await nextTick()
    const row = dialogFiles.value.find((f) => f.file_id === preselect.file_id)
    if (row) dialogTableRef.value?.toggleRowSelection(row, true)
  }
}

/** 加载对话框「按文件」模式下的文件列表 */
async function loadDialogFiles(folderId: string) {
  try {
    const { data } = await getFilesByFolder(folderId || undefined)
    dialogFiles.value = data.data.items
  } catch {
    dialogFiles.value = []
  }
}

/** 「按文件」模式切换文件夹过滤 */
async function handleDialogFolderFilterChange(folderId: string) {
  selectedFileIds.value = []
  dialogTableRef.value?.clearSelection()
  await loadDialogFiles(folderId)
}

/** 「按文件夹」模式选中文件夹后统计文件数（含子文件夹，与后端整体查重口径一致） */
async function handleDialogFolderChange(folderId: string) {
  if (!folderId) {
    dialogFolderFileCount.value = 0
    return
  }
  try {
    const { data } = await getFilesByFolder(folderId, true)
    dialogFolderFileCount.value = data.data.items.length
  } catch {
    dialogFolderFileCount.value = 0
  }
}

/** el-table 勾选变化 */
function handleTaskFileSelectionChange(rows: AssignmentFile[]) {
  selectedFileIds.value = rows.map((r) => r.file_id)
}

/** 提交新建查重任务 */
async function submitCreateTask() {
  const payload: {
    file_ids?: string[]
    folder_id?: string
    assignment_name?: string
    threshold?: number
    code_weight?: number
    report_weight?: number
    template_id?: string
  } = {
    assignment_name: createTaskForm.name.trim() || '多文件查重',
    threshold: createTaskWeights.threshold / 100,
    code_weight: createTaskWeights.code_weight / 100,
    report_weight: createTaskWeights.report_weight / 100,
  }
  if (selectedTemplateId.value) payload.template_id = selectedTemplateId.value

  if (createTaskForm.mode === 'folder') {
    if (!createTaskForm.folderId) {
      ElMessage.warning('请选择一个文件夹')
      return
    }
    if (dialogFolderFileCount.value < 2) {
      ElMessage.warning('该文件夹内有效作业不足 2 份')
      return
    }
    payload.folder_id = createTaskForm.folderId
  } else {
    if (selectedFileIds.value.length < 2) {
      ElMessage.warning('请至少选择 2 份作业')
      return
    }
    payload.file_ids = selectedFileIds.value
  }

  submittingTask.value = true
  try {
    await createPlagiarismTaskFromFiles(payload)
    ElMessage.success('查重任务创建成功，正在处理中')
    showCreateTaskDialog.value = false
    activeTab.value = 'tasks'
    fetchTasks()
  } catch {
    ElMessage.error('创建查重任务失败')
  } finally {
    submittingTask.value = false
  }
}

/** 加载报告模板列表 */
async function fetchTemplates() {
  try {
    const { data } = await getPlagiarismTemplates()
    templates.value = data.data.items
  } catch {
    templates.value = []
  }
}

function triggerTemplateUpload() {
  templateInputRef.value?.click()
}

/** 上传报告模板 */
async function handleTemplateUpload(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  if (!file) return
  try {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('template_name', file.name.replace(/\.(docx?|DOCX?)$/, ''))
    const { data } = await uploadPlagiarismTemplate(formData)
    ElMessage.success('模板上传成功')
    await fetchTemplates()
    selectedTemplateId.value = data.data.template_id
  } catch {
    ElMessage.error('模板上传失败')
  }
  target.value = ''
}

async function handleUploadAndCheck(event: Event) {
  const target = event.target as HTMLInputElement
  const files = Array.from(target.files || [])
  if (!files.length) return

  await withLoading(async () => {
    let successCount = 0
    let failCount = 0
    for (const file of files) {
      try {
        const formData = new FormData()
        formData.append('file', file)
        formData.append(
          'assignment_id',
          'upload_' + Date.now() + '_' + Math.random().toString(36).substr(2, 8),
        )
        formData.append('assignment_name', file.name.replace('.zip', ''))
        if (selectedFolder.value) {
          formData.append('folder_id', selectedFolder.value.folder_id)
        }
        formData.append('threshold', String(config.value.threshold))
        formData.append('code_weight', String(config.value.code_weight))
        formData.append('report_weight', String(config.value.report_weight))
        await createPlagiarismTask(formData)
        successCount++
      } catch {
        failCount++
      }
    }
    if (successCount > 0) {
      ElMessage.success(
        `成功上传并创建 ${successCount} 个查重任务${failCount > 0 ? `，失败 ${failCount} 个` : ''}`,
      )
      fetchFiles(selectedFolder.value?.folder_id)
      fetchTasks()
    } else {
      ElMessage.error('所有文件上传失败')
    }
  })
  target.value = ''
}

async function handleReview(record: PlagiarismRecord, status: PlagiarismStatus) {
  try {
    await updatePlagiarismStatus(String(record.id), status)
    ElMessage.success(status === 'confirmed' ? '已确认抄袭' : '已驳回')
    if (selectedResultTaskId.value) fetchRecordsForTask(selectedResultTaskId.value)
  } catch {
    ElMessage.error('操作失败')
  }
}

// ── 批量审核 ──
const reviewTableRef = ref<TableInstance>()
const selectedRecords = ref<PlagiarismRecord[]>([])

function handleRecordSelection(rows: PlagiarismRecord[]) {
  selectedRecords.value = rows
}

function clearRecordSelection() {
  selectedRecords.value = []
  reviewTableRef.value?.clearSelection()
}

/** 批量确认 / 驳回：只处理待处理记录，单条失败不影响其余条目 */
async function handleBatchReview(status: PlagiarismStatus) {
  const action = status === 'confirmed' ? '确认抄袭' : '驳回'
  const rows = selectedRecords.value.filter((r) => r.status === 'pending')
  if (rows.length === 0) {
    ElMessage.info('所选记录中没有待处理项')
    return
  }
  try {
    await ElMessageBox.confirm(`确定将 ${rows.length} 条待处理记录${action}吗？`, `批量${action}`, {
      type: 'warning',
    })
  } catch {
    return
  }
  const results = await Promise.allSettled(
    rows.map((r) => updatePlagiarismStatus(String(r.id), status)),
  )
  const ok = results.filter((r) => r.status === 'fulfilled').length
  const failed = results.length - ok
  if (failed > 0) {
    ElMessage.warning(`已${action} ${ok} 条，${failed} 条失败`)
  } else {
    ElMessage.success(`已${action} ${ok} 条记录`)
  }
  clearRecordSelection()
  if (selectedResultTaskId.value) fetchRecordsForTask(selectedResultTaskId.value)
}

async function handleFlag(record: PlagiarismRecord) {
  try {
    await flagPlagiarismRecord(String(record.id), record.flagged ? 0 : 1)
    ElMessage.success(record.flagged ? '已取消标记' : '已标记')
    if (selectedResultTaskId.value) fetchRecordsForTask(selectedResultTaskId.value)
  } catch {
    ElMessage.error('操作失败')
  }
}

async function handleSaveConfig() {
  try {
    await updatePlagiarismConfig('threshold', configForm.value.threshold / 100)
    await updatePlagiarismConfig('code_weight', configForm.value.code_weight / 100)
    await updatePlagiarismConfig('report_weight', configForm.value.report_weight / 100)
    ElMessage.success('配置保存成功')
    showConfigDialog.value = false
    fetchConfig()
  } catch {
    ElMessage.error('保存失败')
  }
}

function triggerUpload() {
  uploadInputRef.value?.click()
}

function triggerCheck() {
  checkInputRef.value?.click()
}

onMounted(() => {
  restoreLastFolder()
  fetchTasks()
  fetchConfig()
  fetchTemplates()
})

onUnmounted(() => {
  stopTaskPolling()
})
</script>

<template>
  <div v-loading="loading" class="teacher-plagiarism">
    <div class="teacher-plagiarism__header">
      <div class="teacher-plagiarism__header-left">
        <h2 class="teacher-plagiarism__title">作业查重</h2>
        <p class="teacher-plagiarism__desc">管理学生作业文件，进行相似度检测</p>
      </div>
      <div class="teacher-plagiarism__header-right">
        <button class="teacher-plagiarism__upload-btn" @click="triggerUpload">
          <Upload class="teacher-plagiarism__upload-icon" />
          <span>上传文件</span>
        </button>
        <input
          ref="uploadInputRef"
          type="file"
          accept=".zip"
          multiple
          class="teacher-plagiarism__upload-input"
          @change="handleFileUpload"
        />
        <button class="teacher-plagiarism__check-btn" @click="triggerCheck">
          <VideoPlay class="teacher-plagiarism__check-icon" />
          <span>上传并查重</span>
        </button>
        <input
          ref="checkInputRef"
          type="file"
          accept=".zip"
          multiple
          class="teacher-plagiarism__upload-input"
          @change="handleUploadAndCheck"
        />
        <button class="teacher-plagiarism__config-btn" @click="showConfigDialog = true">
          <Setting class="teacher-plagiarism__config-icon" />
        </button>
      </div>
    </div>

    <el-tabs v-model="activeTab" class="teacher-plagiarism__tabs">
      <el-tab-pane label="文件管理" name="files">
        <template #label>
          <FolderOpened />
          <span>文件管理</span>
        </template>
        <div class="teacher-plagiarism__file-manager">
          <div class="teacher-plagiarism__sidebar">
            <div class="teacher-plagiarism__sidebar-header">
              <span class="teacher-plagiarism__sidebar-title">文件夹</span>
              <button class="teacher-plagiarism__sidebar-add" @click="openNewFolderDialog(null)">
                <Plus />
              </button>
            </div>
            <div class="teacher-plagiarism__folder-tree">
              <div
                class="teacher-plagiarism__tree-item"
                :class="{ 'is-active': !selectedFolder }"
                @click="selectFolder(null)"
              >
                <FolderOpened />
                <span>根目录</span>
              </div>
              <template v-for="folder in folders" :key="folder.folder_id">
                <FolderTreeNode
                  :folder="folder"
                  :depth="1"
                  :selected-folder="selectedFolder"
                  @select="selectFolder"
                  @rename="openRenameDialog"
                  @delete="handleDeleteFolder"
                  @create="openNewFolderDialog"
                />
              </template>
            </div>
          </div>
          <div class="teacher-plagiarism__content">
            <div class="teacher-plagiarism__breadcrumbs">
              <el-breadcrumb separator="/">
                <el-breadcrumb-item v-for="(path, index) in currentPath" :key="index">
                  {{ path }}
                </el-breadcrumb-item>
              </el-breadcrumb>
            </div>
            <div class="teacher-plagiarism__search">
              <el-input
                v-model="searchKeyword"
                placeholder="搜索文件名或作业名"
                prefix-icon="Search"
                clearable
              />
              <button
                class="teacher-plagiarism__refresh-btn"
                @click="fetchFiles(selectedFolder?.folder_id)"
              >
                <Refresh class="teacher-plagiarism__refresh-icon" />
              </button>
            </div>
            <div v-if="filteredFiles.length" class="teacher-plagiarism__file-panel">
              <div class="teacher-plagiarism__file-head">
                <span class="teacher-plagiarism__file-col-name">文件名</span>
                <span class="teacher-plagiarism__file-col-assign">所属作业</span>
                <span class="teacher-plagiarism__file-col-size">大小</span>
                <span class="teacher-plagiarism__file-col-time">上传时间</span>
                <span class="teacher-plagiarism__file-col-status">状态</span>
                <span class="teacher-plagiarism__file-col-ops">操作</span>
              </div>
              <div
                v-for="file in filteredFiles"
                :key="file.file_id"
                class="teacher-plagiarism__file-row"
              >
                <div class="teacher-plagiarism__file-col-name">
                  <Document class="teacher-plagiarism__file-icon" />
                  <span class="teacher-plagiarism__file-name" :title="file.file_name">
                    {{ file.file_name }}
                  </span>
                </div>
                <span
                  class="teacher-plagiarism__file-col-assign"
                  :title="file.assignment_name || ''"
                >
                  {{ file.assignment_name || '—' }}
                </span>
                <span class="teacher-plagiarism__file-col-size">
                  {{ formatFileSize(file.file_size) }}
                </span>
                <span class="teacher-plagiarism__file-col-time">
                  {{ formatDate(file.uploaded_at) }}
                </span>
                <span class="teacher-plagiarism__file-col-status">
                  <el-tag :type="statusMap[file.status]?.type ?? 'info'" size="small">
                    {{ statusMap[file.status]?.label ?? file.status }}
                  </el-tag>
                </span>
                <div class="teacher-plagiarism__file-col-ops">
                  <button
                    class="teacher-plagiarism__action-btn teacher-plagiarism__action-btn--primary"
                    @click="handleCreateTask(file)"
                  >
                    <VideoPlay />
                    <span>查重</span>
                  </button>
                  <button
                    class="teacher-plagiarism__action-btn teacher-plagiarism__action-btn--danger"
                    title="删除"
                    @click="handleDeleteFile(file)"
                  >
                    <Delete />
                  </button>
                </div>
              </div>
            </div>
            <div v-else class="teacher-plagiarism__empty-card" @click="triggerUpload">
              <Upload class="teacher-plagiarism__empty-icon" />
              <div class="teacher-plagiarism__empty-text">点击上传文件</div>
            </div>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="查重任务" name="tasks">
        <template #label>
          <Clock />
          <span>查重任务</span>
        </template>
        <div class="teacher-plagiarism__task-toolbar">
          <button class="teacher-plagiarism__new-task-btn" @click="openCreateTaskDialog()">
            <Plus class="teacher-plagiarism__new-task-icon" />
            <span>新建任务</span>
          </button>
          <button class="teacher-plagiarism__refresh-btn" @click="fetchTasks">
            <Refresh class="teacher-plagiarism__refresh-icon" />
          </button>
        </div>
        <el-table :data="tasks" stripe style="width: 100%">
          <el-table-column
            prop="assignment_name"
            label="任务名称"
            min-width="140"
            show-overflow-tooltip
          >
            <template #default="{ row }">
              {{ row.assignment_name || '—' }}
            </template>
          </el-table-column>
          <el-table-column prop="task_id" label="任务ID" min-width="160" show-overflow-tooltip />
          <el-table-column label="状态" min-width="100">
            <template #default="{ row }">
              <el-tooltip
                v-if="row.status === 'failed' && row.error_msg"
                :content="row.error_msg"
                placement="top"
              >
                <el-tag type="danger" size="small">失败</el-tag>
              </el-tooltip>
              <el-tag v-else :type="statusMap[row.status]?.type ?? 'info'" size="small">
                {{ statusMap[row.status]?.label ?? row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="total_pairs" label="检测对" min-width="80" />
          <el-table-column prop="high_risk_count" label="高风险" min-width="80">
            <template #default="{ row }">
              <span class="teacher-plagiarism__risk-high">{{ row.high_risk_count }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="medium_risk_count" label="中风险" min-width="80">
            <template #default="{ row }">
              <span class="teacher-plagiarism__risk-medium">{{ row.medium_risk_count }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="low_risk_count" label="低风险" min-width="80" />
          <el-table-column prop="created_at" label="创建时间" min-width="160" />
          <el-table-column prop="completed_at" label="完成时间" min-width="160" />
          <el-table-column label="操作" min-width="180" fixed="right">
            <template #default="{ row }">
              <el-button
                v-if="row.status === 'completed'"
                size="small"
                type="primary"
                link
                @click="viewTaskResults(row as PlagiarismTask)"
              >
                查看结果
              </el-button>
              <el-button
                v-if="row.status === 'failed'"
                size="small"
                type="warning"
                link
                @click="showTaskError(row as PlagiarismTask)"
              >
                失败原因
              </el-button>
              <el-button
                size="small"
                type="danger"
                link
                :disabled="row.status === 'processing'"
                @click="handleDeleteTask(row as PlagiarismTask)"
              >
                删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="查重结果" name="results">
        <template #label>
          <Warning />
          <span>查重结果</span>
        </template>
        <div class="teacher-plagiarism__result-header">
          <span class="teacher-plagiarism__result-label">查重任务：</span>
          <el-select
            v-model="selectedResultTaskId"
            placeholder="请选择查重任务"
            style="width: 340px"
            @change="onResultTaskChange"
          >
            <el-option
              v-for="t in tasks"
              :key="t.task_id"
              :label="`${t.assignment_name || t.task_id}（${statusMap[t.status]?.label ?? t.status}）`"
              :value="t.task_id"
            />
          </el-select>
          <button
            class="teacher-plagiarism__refresh-btn"
            @click="selectedResultTaskId && fetchRecordsForTask(selectedResultTaskId)"
          >
            <Refresh class="teacher-plagiarism__refresh-icon" />
          </button>
          <el-radio-group v-model="resultView" class="teacher-plagiarism__result-view">
            <el-radio-button value="table">表格</el-radio-button>
            <el-radio-button value="graph">关系图</el-radio-button>
          </el-radio-group>
          <el-button :icon="Download" :disabled="!records.length" @click="handleExport">
            导出{{ resultView === 'graph' ? 'PNG' : 'Excel' }}
          </el-button>
        </div>

        <el-empty v-if="!selectedResultTaskId" description="请先创建或选择一个查重任务" />
        <template v-else>
          <el-alert
            v-if="selectedResultTask?.status === 'failed'"
            type="error"
            :closable="false"
            show-icon
            title="该查重任务执行失败"
            :description="selectedResultTask?.error_msg || '未知原因'"
            class="teacher-plagiarism__result-alert"
          />
          <el-alert
            v-else-if="selectedResultTask?.status === 'processing'"
            type="info"
            :closable="false"
            show-icon
            title="该查重任务正在处理中，请稍后刷新查看结果"
            class="teacher-plagiarism__result-alert"
          />

          <template v-if="selectedResultTask?.status !== 'failed'">
            <div class="teacher-plagiarism__result-stats">
              <div class="teacher-plagiarism__stat-item">
                <span class="teacher-plagiarism__stat-value">{{ pendingRecords.length }}</span>
                <span class="teacher-plagiarism__stat-label">待处理</span>
              </div>
              <div class="teacher-plagiarism__stat-item teacher-plagiarism__stat-item--danger">
                <span class="teacher-plagiarism__stat-value">{{ confirmedRecords.length }}</span>
                <span class="teacher-plagiarism__stat-label">已确认</span>
              </div>
              <div class="teacher-plagiarism__stat-item teacher-plagiarism__stat-item--info">
                <span class="teacher-plagiarism__stat-value">{{ dismissedRecords.length }}</span>
                <span class="teacher-plagiarism__stat-label">已驳回</span>
              </div>
            </div>
            <div
              v-if="resultView === 'table' && selectedRecords.length > 0"
              class="teacher-plagiarism__batch"
            >
              <span class="teacher-plagiarism__batch-text">
                已选 {{ selectedRecords.length }} 条记录
              </span>
              <el-button size="small" type="danger" plain @click="handleBatchReview('confirmed')">
                批量确认抄袭
              </el-button>
              <el-button size="small" type="info" plain @click="handleBatchReview('dismissed')">
                批量驳回
              </el-button>
              <el-button size="small" text @click="clearRecordSelection">取消选择</el-button>
            </div>
            <el-table
              v-if="resultView === 'table'"
              ref="reviewTableRef"
              :data="records"
              stripe
              style="width: 100%"
              @selection-change="handleRecordSelection"
            >
              <el-table-column type="selection" width="44" />
              <el-table-column prop="student_a_name" label="学生A" min-width="100" />
              <el-table-column prop="student_b_name" label="学生B" min-width="100" />
              <el-table-column label="风险等级" min-width="100">
                <template #default="{ row }">
                  <el-tag :type="riskMap[row.risk_level]?.type ?? 'info'" size="small">
                    {{ riskMap[row.risk_level]?.label ?? row.risk_level }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="综合相似度" min-width="120">
                <template #default="{ row }">
                  <span
                    class="teacher-plagiarism__similarity"
                    :class="
                      row.combined_similarity >= 0.8
                        ? 'is-danger'
                        : row.combined_similarity >= 0.6
                          ? 'is-warning'
                          : 'is-success'
                    "
                  >
                    {{ (row.combined_similarity * 100).toFixed(1) }}%
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="代码相似度" min-width="120">
                <template #default="{ row }">
                  {{ (row.code_similarity * 100).toFixed(1) }}%
                </template>
              </el-table-column>
              <el-table-column label="报告相似度" min-width="120">
                <template #default="{ row }">
                  {{ (row.report_similarity * 100).toFixed(1) }}%
                </template>
              </el-table-column>
              <el-table-column label="状态" min-width="100">
                <template #default="{ row }">
                  <el-tag :type="statusMap[row.status]?.type ?? 'info'" size="small">
                    {{ statusMap[row.status]?.label ?? row.status }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="created_at" label="检测时间" min-width="160" />
              <el-table-column label="操作" min-width="180" fixed="right">
                <template #default="{ row }">
                  <el-button
                    size="small"
                    :type="row.flagged ? 'warning' : 'default'"
                    @click="handleFlag(row as PlagiarismRecord)"
                  >
                    {{ row.flagged ? '取消标记' : '标记' }}
                  </el-button>
                  <el-button
                    v-if="row.status === 'pending'"
                    size="small"
                    type="danger"
                    @click="handleReview(row as PlagiarismRecord, 'confirmed')"
                  >
                    确认抄袭
                  </el-button>
                  <el-button
                    v-if="row.status === 'pending'"
                    size="small"
                    type="info"
                    @click="handleReview(row as PlagiarismRecord, 'dismissed')"
                  >
                    驳回
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
            <div v-else class="teacher-plagiarism__graph-wrap">
              <template v-if="records.length">
                <div class="teacher-plagiarism__graph-main">
                  <SimilarityGraph
                    ref="graphRef"
                    :records="records"
                    @select-student="onGraphSelectStudent"
                  />
                </div>
                <div class="teacher-plagiarism__graph-side">
                  <div class="teacher-plagiarism__graph-side-title">
                    {{
                      selectedGraphStudent
                        ? `与「${selectedGraphStudent.name}」相似的同学`
                        : '相似链路'
                    }}
                  </div>
                  <template v-if="selectedGraphStudent">
                    <div
                      v-for="peer in selectedStudentPeers"
                      :key="peer.id"
                      class="teacher-plagiarism__peer"
                    >
                      <div class="teacher-plagiarism__peer-head">
                        <span class="teacher-plagiarism__peer-name">{{ peer.name }}</span>
                        <el-tag :type="riskMap[peer.risk_level]?.type ?? 'info'" size="small">
                          {{ riskMap[peer.risk_level]?.label ?? peer.risk_level }}
                        </el-tag>
                      </div>
                      <div class="teacher-plagiarism__peer-meta">
                        综合 {{ (peer.combined_similarity * 100).toFixed(1) }}% · 代码
                        {{ (peer.code_similarity * 100).toFixed(1) }}% · 报告
                        {{ (peer.report_similarity * 100).toFixed(1) }}%
                      </div>
                    </div>
                    <el-empty
                      v-if="selectedStudentPeers.length === 0"
                      description="该同学暂无相似记录"
                      :image-size="60"
                    />
                  </template>
                  <div v-else class="teacher-plagiarism__graph-side-hint">
                    点击左侧任一节点，查看该同学的相似清单
                  </div>
                </div>
              </template>
              <el-empty v-else description="该任务暂无超过阈值的相似对，无法绘制关系图" />
            </div>
          </template>
        </template>
      </el-tab-pane>
    </el-tabs>

    <el-dialog title="新建文件夹" v-model="showNewFolderDialog" width="350px">
      <el-form label-width="80px">
        <el-form-item label="文件夹名称">
          <el-input v-model="newFolderName" placeholder="请输入文件夹名称" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showNewFolderDialog = false">取消</el-button>
        <el-button type="primary" @click="handleCreateFolder">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog title="重命名文件夹" v-model="showRenameDialog" width="350px">
      <el-form label-width="80px">
        <el-form-item label="文件夹名称">
          <el-input v-model="renameFolderName" placeholder="请输入文件夹名称" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showRenameDialog = false">取消</el-button>
        <el-button type="primary" @click="handleRenameFolder">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog title="查重配置" v-model="showConfigDialog" width="400px">
      <el-form label-width="100px">
        <el-form-item label="综合阈值">
          <el-input-number
            v-model="configForm.threshold"
            :min="0"
            :max="100"
            :step="1"
            :suffix="'%'"
          />
        </el-form-item>
        <el-form-item label="代码权重">
          <el-input-number
            v-model="configForm.code_weight"
            :min="0"
            :max="100"
            :step="5"
            :suffix="'%'"
          />
        </el-form-item>
        <el-form-item label="报告权重">
          <el-input-number
            v-model="configForm.report_weight"
            :min="0"
            :max="100"
            :step="5"
            :suffix="'%'"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showConfigDialog = false">取消</el-button>
        <el-button type="primary" @click="handleSaveConfig">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog title="新建查重任务" v-model="showCreateTaskDialog" width="640px">
      <el-form label-width="90px">
        <el-form-item label="任务名称">
          <el-input v-model="createTaskForm.name" placeholder="选填，默认为「多文件查重」" />
        </el-form-item>
        <el-form-item label="选择方式">
          <el-radio-group v-model="createTaskForm.mode">
            <el-radio-button value="files">按文件多选</el-radio-button>
            <el-radio-button value="folder">按文件夹整体</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <template v-if="createTaskForm.mode === 'folder'">
          <el-form-item label="选择文件夹">
            <el-select
              v-model="createTaskForm.folderId"
              placeholder="请选择要查重的文件夹"
              style="width: 100%"
              @change="handleDialogFolderChange"
            >
              <el-option
                v-for="opt in folderOptions"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              >
                <span :title="opt.fullPath">{{ opt.label }}</span>
              </el-option>
            </el-select>
          </el-form-item>
          <el-form-item label=" ">
            <span class="teacher-plagiarism__dialog-hint">
              该文件夹内共 {{ dialogFolderFileCount }} 份作业将参与彼此查重
            </span>
          </el-form-item>
        </template>

        <template v-else>
          <el-form-item label="文件夹范围">
            <el-select
              v-model="dialogFolderFilter"
              placeholder="根目录"
              style="width: 100%"
              @change="handleDialogFolderFilterChange"
            >
              <el-option label="根目录" value="" />
              <el-option
                v-for="opt in folderOptions"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              >
                <span :title="opt.fullPath">{{ opt.label }}</span>
              </el-option>
            </el-select>
          </el-form-item>
          <el-form-item label="选择作业">
            <div class="teacher-plagiarism__dialog-table">
              <el-table
                ref="dialogTableRef"
                :data="dialogFiles"
                height="240"
                row-key="file_id"
                @selection-change="handleTaskFileSelectionChange"
              >
                <el-table-column type="selection" width="46" reserve-selection />
                <el-table-column
                  prop="file_name"
                  label="文件名"
                  min-width="180"
                  show-overflow-tooltip
                />
                <el-table-column label="大小" width="100">
                  <template #default="{ row }">{{ formatFileSize(row.file_size) }}</template>
                </el-table-column>
              </el-table>
              <div class="teacher-plagiarism__dialog-hint">
                已选 {{ selectedFileIds.length }} 份（至少需 2 份）
              </div>
            </div>
          </el-form-item>
        </template>

        <el-form-item label="报告模板">
          <div class="teacher-plagiarism__template-row">
            <el-select
              v-model="selectedTemplateId"
              placeholder="不使用模板"
              clearable
              style="flex: 1"
            >
              <el-option
                v-for="t in templates"
                :key="t.template_id"
                :label="t.template_name"
                :value="t.template_id"
              />
            </el-select>
            <el-button @click="triggerTemplateUpload">上传模板</el-button>
            <input
              ref="templateInputRef"
              type="file"
              accept=".docx,.doc"
              class="teacher-plagiarism__upload-input"
              @change="handleTemplateUpload"
            />
          </div>
        </el-form-item>
        <el-form-item label=" ">
          <span class="teacher-plagiarism__dialog-hint">
            选择模板后，报告中与模板重合的文字将被剔除，避免相似度虚高
          </span>
        </el-form-item>

        <el-form-item label="综合阈值">
          <el-input-number v-model="createTaskWeights.threshold" :min="0" :max="100" :step="1" />
          <span class="teacher-plagiarism__dialog-unit">%</span>
        </el-form-item>
        <el-form-item label="代码权重">
          <el-input-number v-model="createTaskWeights.code_weight" :min="0" :max="100" :step="5" />
          <span class="teacher-plagiarism__dialog-unit">%</span>
        </el-form-item>
        <el-form-item label="报告权重">
          <el-input-number
            v-model="createTaskWeights.report_weight"
            :min="0"
            :max="100"
            :step="5"
          />
          <span class="teacher-plagiarism__dialog-unit">%</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreateTaskDialog = false">取消</el-button>
        <el-button type="primary" :loading="submittingTask" @click="submitCreateTask"
          >创建</el-button
        >
      </template>
    </el-dialog>
  </div>
</template>

<style lang="scss" scoped>
.teacher-plagiarism {
  padding: $spacing-md;
  height: calc(100vh - 120px);
  display: flex;
  flex-direction: column;

  &__header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: $spacing-md;
    flex-shrink: 0;
  }

  &__header-left {
    flex: 1;
  }

  &__header-right {
    display: flex;
    gap: $spacing-sm;
    align-items: center;
  }

  &__title {
    font-size: 22px;
    font-weight: 700;
    color: $color-text-primary;
    margin: 0 0 $spacing-xs;
  }

  &__desc {
    font-size: 13px;
    color: $color-text-secondary;
    margin: 0;
  }

  &__upload-btn,
  &__check-btn {
    display: inline-flex;
    align-items: center;
    gap: $spacing-xs;
    padding: $spacing-xs $spacing-md;
    border-radius: $radius-md;
    border: 1px dashed $color-border;
    background: $color-bg-card;
    color: $color-text-secondary;
    cursor: pointer;
    transition: all 0.3s;

    &:hover {
      border-color: $color-primary;
      color: $color-primary;
      background: rgba($color-primary, 0.06);
    }
  }

  &__check-btn {
    border-style: solid;
    background: $color-primary;
    color: white;

    &:hover {
      background: rgba($color-primary, 0.9);
      border-color: rgba($color-primary, 0.9);
    }
  }

  &__upload-icon,
  &__check-icon {
    width: 16px;
    height: 16px;
  }

  &__upload-input {
    display: none;
  }

  &__config-btn {
    padding: $spacing-xs $spacing-sm;
    border: none;
    background: transparent;
    color: $color-text-secondary;
    cursor: pointer;
    transition: color 0.3s;

    &:hover {
      color: $color-primary;
    }
  }

  &__config-icon {
    width: 20px;
    height: 20px;
  }

  &__tabs {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;

    // Element Plus 内部结构需撑满并允许内容区滚动
    :deep(.el-tabs__content) {
      flex: 1;
      min-height: 0;
      overflow: hidden;
    }

    :deep(.el-tab-pane) {
      height: 100%;
      overflow-y: auto;
    }
  }

  &__task-toolbar {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    margin-bottom: $spacing-md;
  }

  &__new-task-btn {
    display: inline-flex;
    align-items: center;
    gap: $spacing-xs;
    padding: $spacing-xs $spacing-md;
    border-radius: $radius-md;
    border: 1px solid $color-primary;
    background: $color-primary;
    color: #fff;
    cursor: pointer;
    transition: all 0.3s;

    &:hover {
      background: rgba($color-primary, 0.9);
    }
  }

  &__new-task-icon {
    width: 16px;
    height: 16px;
  }

  &__dialog-hint {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__dialog-unit {
    margin-left: $spacing-xs;
    color: $color-text-secondary;
  }

  &__dialog-table {
    width: 100%;
  }

  &__file-manager {
    display: flex;
    height: 100%;
    gap: $spacing-md;
  }

  &__sidebar {
    width: 260px;
    min-width: 260px;
    background: $color-bg-card;
    border-radius: $radius-lg;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  &__sidebar-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: $spacing-md;
    border-bottom: 1px solid $color-border;
  }

  &__sidebar-title {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__sidebar-add {
    padding: 4px 8px;
    border: none;
    background: rgba($color-primary, 0.06);
    color: $color-primary;
    border-radius: $radius-sm;
    cursor: pointer;
    transition: all 0.3s;

    &:hover {
      background: $color-primary;
      color: white;
    }

    svg {
      width: 14px;
      height: 14px;
    }
  }

  &__folder-tree {
    flex: 1;
    overflow-y: auto;
    padding: $spacing-sm;
  }

  &__tree-item {
    display: flex;
    align-items: center;
    gap: $spacing-xs;
    padding: $spacing-xs $spacing-sm;
    border-radius: $radius-sm;
    cursor: pointer;
    transition: all 0.3s;
    font-size: 13px;
    color: $color-text-primary;

    &:hover {
      background: rgba($color-primary, 0.06);
    }

    &.is-active {
      background: rgba($color-primary, 0.1);
      color: $color-primary;
      font-weight: 500;
    }

    svg {
      width: 16px;
      height: 16px;
      flex-shrink: 0;
    }
  }

  &__tree-actions {
    display: flex;
    gap: 4px;
    margin-left: auto;
    opacity: 0;
    transition: opacity 0.3s;

    .teacher-plagiarism__tree-item:hover & {
      opacity: 1;
    }

    button {
      padding: 2px 6px;
      border: none;
      background: transparent;
      color: $color-text-secondary;
      border-radius: $radius-xs;
      cursor: pointer;
      transition: all 0.3s;

      &:hover {
        background: rgba($color-primary, 0.1);
        color: $color-primary;
      }

      svg {
        width: 12px;
        height: 12px;
      }
    }
  }

  &__tree-children {
    margin-left: 16px;
  }

  &__content {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }

  &__breadcrumbs {
    margin-bottom: $spacing-sm;
  }

  &__search {
    display: flex;
    gap: $spacing-sm;
    margin-bottom: $spacing-md;
  }

  &__refresh-btn {
    padding: $spacing-xs $spacing-md;
    border: 1px solid $color-border;
    border-radius: $radius-md;
    background: $color-bg-card;
    color: $color-text-secondary;
    cursor: pointer;
    transition: all 0.3s;

    &:hover {
      border-color: $color-primary;
      color: $color-primary;
    }
  }

  &__refresh-icon {
    width: 16px;
    height: 16px;
  }

  // 文件区改为信息列表：文件名占满剩余宽度，其余字段定宽，避免长文件名被截断
  &__file-panel {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    border: 1px solid $color-border;
    border-radius: $radius-md;
    background: $color-bg-card;
  }

  &__file-head,
  &__file-row {
    display: flex;
    align-items: center;
    gap: $spacing-md;
    padding: 0 $spacing-md;
  }

  &__file-head {
    position: sticky;
    top: 0;
    z-index: 1;
    height: 40px;
    border-bottom: 1px solid $color-divider;
    background: $color-bg-page;
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__file-row {
    min-height: 48px;
    border-bottom: 1px solid $color-divider;
    font-size: 13px;
    color: $color-text-primary;
    transition: background-color 0.3s;

    &:last-child {
      border-bottom: none;
    }

    &:hover {
      background: rgba($color-primary, 0.04);
    }
  }

  &__file-col-name {
    display: flex;
    flex: 1;
    gap: $spacing-sm;
    align-items: center;
    min-width: 0;
  }

  &__file-col-assign {
    overflow: hidden;
    flex: 0 0 160px;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: $color-text-secondary;
  }

  &__file-col-size {
    flex: 0 0 80px;
    color: $color-text-secondary;
  }

  &__file-col-time {
    flex: 0 0 150px;
    color: $color-text-secondary;
  }

  &__file-col-status {
    flex: 0 0 80px;
  }

  &__file-col-ops {
    display: flex;
    flex: 0 0 130px;
    gap: $spacing-xs;
    justify-content: flex-end;
  }

  &__file-icon {
    flex-shrink: 0;
    width: 16px;
    height: 16px;
    color: $color-primary;
  }

  &__file-name {
    overflow: hidden;
    min-width: 0;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-weight: 500;
  }

  &__action-btn {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 4px 8px;
    border: none;
    border-radius: $radius-sm;
    font-size: 12px;
    cursor: pointer;
    transition: all 0.3s;

    svg {
      width: 14px;
      height: 14px;
    }

    &--primary {
      background: rgba($color-primary, 0.06);
      color: $color-primary;

      &:hover {
        background: $color-primary;
        color: white;
      }
    }

    &--danger {
      background: rgba($color-danger, 0.06);
      color: $color-danger;

      &:hover {
        background: $color-danger;
        color: white;
      }
    }
  }

  &__empty-card {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: $spacing-xl;
    border: 2px dashed $color-border;
    border-radius: $radius-lg;
    background: $color-bg-page;
    cursor: pointer;
    transition: all 0.3s;

    &:hover {
      border-color: $color-primary;
      background: rgba($color-primary, 0.06);
    }
  }

  &__empty-icon {
    width: 48px;
    height: 48px;
    color: $color-border;
    margin-bottom: $spacing-sm;

    .teacher-plagiarism__empty-card:hover & {
      color: $color-primary;
    }
  }

  &__empty-text {
    font-size: 13px;
    color: $color-text-secondary;

    .teacher-plagiarism__empty-card:hover & {
      color: $color-primary;
    }
  }

  &__result-header {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    margin-bottom: $spacing-md;
  }

  &__result-view {
    margin-left: auto;
  }

  &__template-row {
    display: flex;
    gap: $spacing-sm;
    width: 100%;
  }

  &__graph-wrap {
    width: 100%;
    display: flex;
    gap: $spacing-md;
  }

  &__graph-main {
    flex: 1;
    min-width: 0;
  }

  &__graph-side {
    width: 260px;
    min-width: 260px;
    max-height: 560px;
    overflow-y: auto;
    padding: $spacing-md;
    background: $color-bg-card;
    border: 1px solid $color-border;
    border-radius: $radius-md;
  }

  &__graph-side-title {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
    margin-bottom: $spacing-sm;
  }

  &__graph-side-hint {
    font-size: 13px;
    color: $color-text-secondary;
    padding: $spacing-md 0;
  }

  &__peer {
    padding: $spacing-sm;
    border-radius: $radius-sm;
    margin-bottom: $spacing-xs;
    background: $color-bg-page;
  }

  &__peer-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-xs;
    margin-bottom: 4px;
  }

  &__peer-name {
    font-size: 13px;
    font-weight: 500;
    color: $color-text-primary;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__peer-meta {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__result-label {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__result-alert {
    margin-bottom: $spacing-md;
  }

  &__result-stats {
    display: flex;
    gap: $spacing-lg;
    margin-bottom: $spacing-md;
  }

  &__batch {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    padding: $spacing-sm $spacing-md;
    margin-bottom: $spacing-md;
    background: rgba($color-primary, 0.06);
    border: 1px solid rgba($color-primary, 0.2);
    border-radius: $radius-sm;
  }

  &__batch-text {
    font-size: 13px;
    color: $color-text-primary;
  }

  &__stat-item {
    flex: 1;
    padding: $spacing-md;
    background: $color-bg-card;
    border-radius: $radius-lg;
    text-align: center;

    &--danger {
      background: rgba($color-danger, 0.06);
    }

    &--info {
      background: rgba($color-primary, 0.06);
    }
  }

  &__stat-value {
    display: block;
    font-size: 28px;
    font-weight: 700;
    color: $color-text-primary;
    margin-bottom: 4px;
  }

  &__stat-label {
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__risk-high {
    color: $color-danger;
    font-weight: 600;
  }

  &__risk-medium {
    color: $color-warning;
    font-weight: 600;
  }

  &__similarity {
    font-size: 15px;
    font-weight: 700;

    &.is-danger {
      color: $color-danger;
    }

    &.is-warning {
      color: $color-warning;
    }

    &.is-success {
      color: $color-success;
    }
  }
}
</style>
