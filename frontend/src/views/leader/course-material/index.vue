<script setup lang="ts">
/**
 * 课程资料管理（组长）—— 文件资源管理器式界面。
 * 左侧文件夹树 + 右侧双击进入浏览；文件夹与文件均支持增删改查 + 下载；
 * 上传 / 替换 / 删除自动同步知识库（后端 material_rag 桥接）。
 * 资料按学期隔离，可「从旧学年继承」把往届资料选择性复制到本学期。
 */
import { computed, onActivated, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Refresh,
  Upload,
  FolderAdd,
  FolderOpened,
  Folder,
  Document,
  Delete,
  Edit,
  Download,
  RefreshRight,
  CopyDocument,
} from '@element-plus/icons-vue'
import {
  getMaterialFolders,
  createMaterialFolder,
  updateMaterialFolder,
  deleteMaterialFolder,
  getMaterialFiles,
  uploadMaterialFile,
  replaceMaterialFile,
  reindexMaterialFile,
  renameMaterialFile,
  deleteMaterialFile,
  downloadMaterialFile,
  downloadMaterialFolder,
  saveBlob,
} from '@/api/modules/course'
import { formatFileSize, formatDate } from '@/utils/format'
import { useTermStore } from '@/stores/term'

/** 允许上传的文件类型
 *  与后端 material.MATERIAL_ALLOWED_EXTENSIONS 对齐（后端引 settings.SUPPORTED_EXTENSIONS）
 *  文件夹上传时浏览器不按 accept 过滤，需靠 ALLOWED_EXTS 自行筛选 */
const ALLOWED_EXTS = [
  '.pdf',
  '.doc',
  '.docx',
  '.ppt',
  '.pptx',
  '.xls',
  '.xlsx',
  '.htm',
  '.html',
  '.txt',
  '.md',
  '.csv',
]
const ACCEPT = ALLOWED_EXTS.join(',')

function isAllowedFile(name: string): boolean {
  const dot = name.lastIndexOf('.')
  return dot >= 0 && ALLOWED_EXTS.includes(name.slice(dot).toLowerCase())
}

/** 入库状态 -> 标签样式与文案 */
const STATUS_MAP: Record<
  MaterialFile['status'],
  { type: 'success' | 'info' | 'danger' | 'primary'; text: string }
> = {
  indexed: { type: 'success', text: '已入库' },
  skipped: { type: 'info', text: '未入库' },
  failed: { type: 'danger', text: '入库失败' },
  pending: { type: 'primary', text: '处理中' },
}

type PathItem = { name: string; folder_id: string | null }

const loading = ref(false)
const termStore = useTermStore()
/** 归档学期只读：隐藏全部写操作入口，避免提交后被后端以 4003 拒绝 */
const writable = computed(() => termStore.writable)
/** 「从旧学年继承」弹窗开关 */
const inheritVisible = ref(false)
const flatFolders = ref<MaterialFolder[]>([])
const files = ref<MaterialFile[]>([])
/** 当前浏览所在文件夹（null = 根目录） */
const currentFolder = ref<MaterialFolder | null>(null)
/** 左侧树选中项（高亮 + 操作目标） */
const selectedFolder = ref<MaterialFolder | null>(null)
/** 面包屑路径 */
const currentPath = ref<PathItem[]>([{ name: '根目录', folder_id: null }])

/** 嵌套树（左侧栏） */
const folderTree = computed(() => buildFolderTree(flatFolders.value))
/** 当前文件夹下的子文件夹（右侧主区） */
const currentSubfolders = computed(() =>
  flatFolders.value.filter(
    (f) => (f.parent_id || null) === (currentFolder.value?.folder_id || null),
  ),
)

function buildFolderTree(list: MaterialFolder[]): MaterialFolder[] {
  const map = new Map<string, MaterialFolder>()
  const roots: MaterialFolder[] = []
  list.forEach((f) => map.set(f.folder_id, { ...f, children: [] }))
  list.forEach((f) => {
    const node = map.get(f.folder_id)!
    if (f.parent_id && map.has(f.parent_id)) map.get(f.parent_id)!.children!.push(node)
    else roots.push(node)
  })
  return roots
}

/** 计算某文件夹的完整面包屑路径（含根目录） */
function getFolderPath(folder: MaterialFolder): PathItem[] {
  const path: PathItem[] = []
  let cur: MaterialFolder | undefined = folder
  const byId = new Map(flatFolders.value.map((f) => [f.folder_id, f]))
  while (cur) {
    path.unshift({ name: cur.folder_name, folder_id: cur.folder_id })
    cur = cur.parent_id ? byId.get(cur.parent_id) : undefined
  }
  path.unshift({ name: '根目录', folder_id: null })
  return path
}

async function fetchFolders() {
  try {
    const { data } = await getMaterialFolders()
    flatFolders.value = data.data
  } catch (err) {
    ElMessage.error((err as Error).message || '加载文件夹失败')
  }
}

async function fetchFiles(folderId?: string | null) {
  try {
    const { data } = await getMaterialFiles(folderId || undefined)
    files.value = data.data.items
  } catch (err) {
    ElMessage.error((err as Error).message || '加载文件失败')
  }
}

async function refresh() {
  loading.value = true
  try {
    await fetchFolders()
    await fetchFiles(currentFolder.value?.folder_id)
  } finally {
    loading.value = false
  }
}

/** 进入文件夹（双击 / 树节点双击） */
async function enterFolder(folder: MaterialFolder) {
  currentFolder.value = folder
  selectedFolder.value = folder
  currentPath.value = getFolderPath(folder)
  loading.value = true
  try {
    await fetchFiles(folder.folder_id)
  } finally {
    loading.value = false
  }
}

/** 面包屑跳转到某层 */
async function goToPathIndex(index: number) {
  const item = currentPath.value[index]
  currentPath.value = currentPath.value.slice(0, index + 1)
  currentFolder.value = item.folder_id
    ? flatFolders.value.find((f) => f.folder_id === item.folder_id) || null
    : null
  selectedFolder.value = currentFolder.value
  loading.value = true
  try {
    await fetchFiles(item.folder_id)
  } finally {
    loading.value = false
  }
}

/** 左侧树单击：选中（不进入） */
function selectFolder(folder: MaterialFolder) {
  selectedFolder.value = folder
}

// ---------------- 文件夹 CRUD ----------------
const folderDialog = ref({
  visible: false,
  mode: 'create' as 'create' | 'rename',
  name: '',
  parentId: '' as string | '',
  targetId: '',
})

function openCreateFolder(parent?: MaterialFolder | null) {
  folderDialog.value = {
    visible: true,
    mode: 'create',
    name: '',
    parentId: parent?.folder_id || currentFolder.value?.folder_id || '',
    targetId: '',
  }
}

function openRenameFolder(folder: MaterialFolder) {
  folderDialog.value = {
    visible: true,
    mode: 'rename',
    name: folder.folder_name,
    parentId: '',
    targetId: folder.folder_id,
  }
}

async function submitFolderDialog() {
  const name = folderDialog.value.name.trim()
  if (!name) {
    ElMessage.warning('请输入文件夹名称')
    return
  }
  try {
    if (folderDialog.value.mode === 'create') {
      await createMaterialFolder({ folder_name: name, parent_id: folderDialog.value.parentId })
      ElMessage.success('文件夹创建成功')
    } else {
      await updateMaterialFolder(folderDialog.value.targetId, name)
      ElMessage.success('重命名成功')
    }
    folderDialog.value.visible = false
    await refresh()
  } catch (err) {
    ElMessage.error((err as Error).message || '操作失败')
  }
}

async function handleDeleteFolder(folder: MaterialFolder) {
  try {
    await ElMessageBox.confirm(
      `确定删除文件夹「${folder.folder_name}」及其全部子文件夹与文件？相关内容将同步从知识库移除，且不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    const { data } = await deleteMaterialFolder(folder.folder_id)
    const r = data.data
    ElMessage.success(`已删除 ${r.removed_folders} 个文件夹、${r.removed_files} 个文件`)
    // 若删除的是当前所在路径，回退到根目录
    if (currentPath.value.some((p) => p.folder_id === folder.folder_id)) {
      currentFolder.value = null
      selectedFolder.value = null
      currentPath.value = [{ name: '根目录', folder_id: null }]
    }
    await refresh()
  } catch (err) {
    ElMessage.error((err as Error).message || '删除失败')
  }
}

// ---------------- 文件操作 ----------------
const uploadInput = ref<HTMLInputElement>()
const folderInput = ref<HTMLInputElement>()
const replaceInput = ref<HTMLInputElement>()
const replaceTargetId = ref('')
/** 批量/目录上传时的进度文案（绑定到 v-loading） */
const uploadProgress = ref('')

function triggerUpload() {
  uploadInput.value?.click()
}

function triggerFolderUpload() {
  // webkitdirectory 作为 DOM 属性设置（比模板属性更可靠且类型安全），使文件选择器变为目录选择
  if (folderInput.value) {
    folderInput.value.webkitdirectory = true
    folderInput.value.click()
  }
}

type UploadStats = {
  indexed: number
  storedOnly: number
  ingestFailed: number
  uploadFailed: number
}

function emptyUploadStats(): UploadStats {
  return { indexed: 0, storedOnly: 0, ingestFailed: 0, uploadFailed: 0 }
}

/** 汇总提示文件上传和知识库入库两个阶段的结果。 */
function notifyUploadResult(stats: UploadStats, unsupported: number) {
  const parts: string[] = []
  if (stats.indexed) parts.push(`上传并入库 ${stats.indexed} 个`)
  if (stats.storedOnly) parts.push(`仅上传 ${stats.storedOnly} 个（类型不可入库）`)
  if (stats.ingestFailed) parts.push(`上传成功但入库失败 ${stats.ingestFailed} 个`)
  if (stats.uploadFailed) parts.push(`上传失败 ${stats.uploadFailed} 个`)
  if (unsupported) parts.push(`跳过 ${unsupported} 个不支持的类型`)
  const msg = parts.join('，')
  if (stats.ingestFailed || stats.uploadFailed) ElMessage.warning(msg)
  else if (stats.indexed || stats.storedOnly) ElMessage.success(msg)
  else ElMessage.error(msg || '没有可上传的文件')
}

/**
 * 顺序上传一批文件（各自入库），返回成功/失败数。
 * 必须顺序执行：请求层会取消同 method+url 的重复在途请求，并发会互相取消。
 */
async function uploadBatch(items: { file: File; folderId: string | null }[]): Promise<UploadStats> {
  const stats = emptyUploadStats()
  for (let i = 0; i < items.length; i++) {
    uploadProgress.value = `正在上传并入库 ${i + 1}/${items.length}：${items[i].file.name}`
    try {
      const { data } = await uploadMaterialFile(items[i].file, items[i].folderId || undefined)
      if (data.data.status === 'indexed') stats.indexed++
      else if (data.data.status === 'failed') stats.ingestFailed++
      else stats.storedOnly++
    } catch {
      stats.uploadFailed++
    }
  }
  return stats
}

/** 上传文件（支持单选与多选，统一进入当前文件夹） */
async function handleUploadChange(e: Event) {
  const input = e.target as HTMLInputElement
  const all = Array.from(input.files || [])
  input.value = ''
  if (!all.length) return
  const valid = all.filter((f) => isAllowedFile(f.name))
  const skipped = all.length - valid.length
  if (!valid.length) {
    ElMessage.warning('未选择受支持的文件类型')
    return
  }
  loading.value = true
  try {
    const folderId = currentFolder.value?.folder_id || null
    const stats = await uploadBatch(valid.map((file) => ({ file, folderId })))
    notifyUploadResult(stats, skipped)
    await fetchFiles(currentFolder.value?.folder_id)
  } finally {
    loading.value = false
    uploadProgress.value = ''
  }
}

/** (parent_id, name) -> 唯一键，用于复用已存在的文件夹 */
function folderKey(parentId: string | null, name: string): string {
  return `${parentId || ''}/${name}`
}

/** 确保相对目录链在 rootId 下存在（已存在则复用，缺失则创建），返回叶子 folder_id。 */
async function ensureFolderPath(
  dirs: string[],
  rootId: string | null,
  cache: Map<string, string>,
): Promise<string | null> {
  let parentId: string | null = rootId
  for (const name of dirs) {
    const key = folderKey(parentId, name)
    let fid = cache.get(key)
    if (!fid) {
      const { data } = await createMaterialFolder({
        folder_name: name,
        parent_id: parentId || undefined,
      })
      fid = data.data.folder_id
      cache.set(key, fid)
    }
    parentId = fid
  }
  return parentId
}

/** 上传整个文件夹（保留相对目录结构，自动创建缺失子文件夹并复用已有） */
async function handleFolderUploadChange(e: Event) {
  const input = e.target as HTMLInputElement
  const all = Array.from(input.files || [])
  input.value = ''
  if (!all.length) return
  const valid = all.filter((f) => isAllowedFile(f.name))
  const skipped = all.length - valid.length
  if (!valid.length) {
    ElMessage.warning('所选文件夹内没有受支持的文件类型')
    return
  }
  loading.value = true
  try {
    // 以当前文件夹为根：先拉取现有文件夹，建立 (parent_id, name) -> folder_id 缓存以复用
    uploadProgress.value = '正在准备目录结构…'
    await fetchFolders()
    const cache = new Map<string, string>()
    flatFolders.value.forEach((f) =>
      cache.set(folderKey(f.parent_id || null, f.folder_name), f.folder_id),
    )

    const rootId = currentFolder.value?.folder_id || null
    const items: { file: File; folderId: string | null }[] = []
    let treeFail = 0
    for (const file of valid) {
      // webkitRelativePath 形如 "所选文件夹/子目录/a.pdf"，去掉文件名即目录链
      const rel = file.webkitRelativePath || file.name
      const dirs = rel.split('/').filter(Boolean).slice(0, -1)
      try {
        const leaf = await ensureFolderPath(dirs, rootId, cache)
        items.push({ file, folderId: leaf })
      } catch {
        treeFail++
      }
    }
    const stats = await uploadBatch(items)
    stats.uploadFailed += treeFail
    notifyUploadResult(stats, skipped)
    await refresh()
  } finally {
    loading.value = false
    uploadProgress.value = ''
  }
}

function triggerReplace(file: MaterialFile) {
  replaceTargetId.value = file.file_id
  replaceInput.value?.click()
}

async function handleReplaceChange(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || !replaceTargetId.value) return
  loading.value = true
  try {
    const { data } = await replaceMaterialFile(replaceTargetId.value, file)
    if (data.data.status === 'indexed') ElMessage.success('替换并重新入库成功')
    else if (data.data.status === 'failed') ElMessage.warning('文件替换成功，但知识库入库失败')
    else ElMessage.success('文件替换成功；该类型不支持知识库入库')
    await fetchFiles(currentFolder.value?.folder_id)
  } catch (err) {
    ElMessage.error((err as Error).message || '替换失败')
  } finally {
    loading.value = false
    input.value = ''
    replaceTargetId.value = ''
  }
}

async function handleReindexFile(file: MaterialFile) {
  loading.value = true
  uploadProgress.value = `正在重新入库：${file.file_name}`
  try {
    const { data } = await reindexMaterialFile(file.file_id)
    if (data.data.status === 'indexed') {
      ElMessage.success(`重新入库成功，共 ${data.data.chunk_count} 个切片`)
    } else {
      // 直接用后端 msg：它区分了「格式不支持」「解析失败」「嵌入服务不可用」，
      // 统一换成「请检查知识库服务」会把格式问题误报成服务问题，无从排查
      ElMessage.warning(data.msg || '重新入库失败')
    }
    await fetchFiles(currentFolder.value?.folder_id)
  } catch (err) {
    ElMessage.error((err as Error).message || '重新入库失败')
  } finally {
    loading.value = false
    uploadProgress.value = ''
  }
}

async function handleRenameFile(file: MaterialFile) {
  try {
    const { value } = await ElMessageBox.prompt('请输入新的文件名（含后缀）', '重命名文件', {
      inputValue: file.file_name,
      confirmButtonText: '确定',
      cancelButtonText: '取消',
    })
    const name = value.trim()
    if (!name || name === file.file_name) return
    const { data } = await renameMaterialFile(file.file_id, name)
    if (data.data.status === 'failed') ElMessage.warning('重命名成功，但知识库重新入库失败')
    else ElMessage.success('重命名成功')
    await fetchFiles(currentFolder.value?.folder_id)
  } catch {
    /* 用户取消 */
  }
}

async function handleDeleteFile(file: MaterialFile) {
  try {
    await ElMessageBox.confirm(
      `确定删除文件「${file.file_name}」？删除后将同步从知识库移除其全部切片。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await deleteMaterialFile(file.file_id)
    ElMessage.success('删除成功')
    await fetchFiles(currentFolder.value?.folder_id)
  } catch (err) {
    ElMessage.error((err as Error).message || '删除失败')
  }
}

async function handleDownloadFile(file: MaterialFile) {
  try {
    const resp = await downloadMaterialFile(file.file_id)
    await saveBlob(resp, file.file_name)
  } catch (err) {
    ElMessage.error((err as Error).message || '下载失败')
  }
}

async function handleDownloadFolder(folder: MaterialFolder) {
  try {
    const resp = await downloadMaterialFolder(folder.folder_id)
    await saveBlob(resp, `${folder.folder_name}.zip`)
  } catch (err) {
    ElMessage.error((err as Error).message || '下载失败')
  }
}

onMounted(refresh)
onActivated(refresh)
</script>

<template>
  <div v-loading="loading" :element-loading-text="uploadProgress" class="material-mgr">
    <div class="material-mgr__head">
      <div>
        <h2 class="material-mgr__title">课程资料管理</h2>
        <p class="material-mgr__desc">
          组长在此上传与组织课程资料。支持单个 /
          批量文件与整个文件夹上传（保留目录结构），以及嵌套文件夹的增删改查、下载；上传 / 替换 /
          删除会自动同步「课堂小助手」知识库。
        </p>
      </div>
      <div class="material-mgr__actions">
        <el-button :icon="Refresh" @click="refresh">刷新</el-button>
        <template v-if="writable">
          <el-button :icon="CopyDocument" @click="inheritVisible = true">从旧学年继承</el-button>
          <el-button :icon="FolderAdd" @click="openCreateFolder(currentFolder)"
            >新建文件夹</el-button
          >
          <el-button type="primary" :icon="Upload" @click="triggerUpload">上传文件</el-button>
          <el-button type="primary" plain :icon="FolderOpened" @click="triggerFolderUpload"
            >上传文件夹</el-button
          >
        </template>
      </div>
    </div>

    <el-alert
      v-if="!writable"
      type="warning"
      :closable="false"
      show-icon
      class="material-mgr__readonly"
      :title="`当前查看的是归档学期「${termStore.selectedTermName}」，资料仅可浏览与下载`"
      description="如需整理资料，请在右上角切回进行中的学期。"
    />

    <div class="material-mgr__body">
      <!-- 左侧文件夹树 -->
      <aside class="material-mgr__aside">
        <div class="material-mgr__aside-title">文件夹</div>
        <div
          class="material-mgr__root"
          :class="{ 'is-active': !selectedFolder }"
          @click="goToPathIndex(0)"
        >
          <el-icon><Folder /></el-icon><span>根目录</span>
        </div>
        <MaterialFolderTree
          v-for="node in folderTree"
          :key="node.folder_id"
          :folder="node"
          :depth="0"
          :selected-folder="selectedFolder"
          :readonly="!writable"
          @select="selectFolder"
          @enter="enterFolder"
          @create="openCreateFolder"
          @rename="openRenameFolder"
          @delete="handleDeleteFolder"
        />
        <el-empty v-if="!folderTree.length" description="暂无文件夹" :image-size="60" />
      </aside>

      <!-- 右侧主区 -->
      <section class="material-mgr__main">
        <el-breadcrumb class="material-mgr__crumb" separator="/">
          <el-breadcrumb-item v-for="(item, i) in currentPath" :key="i" @click="goToPathIndex(i)">
            <span class="material-mgr__crumb-link">{{ item.name }}</span>
          </el-breadcrumb-item>
        </el-breadcrumb>

        <div v-if="currentSubfolders.length || files.length" class="material-mgr__list">
          <div class="material-mgr__list-head">
            <span class="material-mgr__col-name">名称</span>
            <span class="material-mgr__col-size">大小</span>
            <span class="material-mgr__col-time">更新时间</span>
            <span class="material-mgr__col-status">状态</span>
            <span class="material-mgr__col-ops">操作</span>
          </div>

          <!-- 子文件夹 -->
          <div
            v-for="folder in currentSubfolders"
            :key="folder.folder_id"
            class="material-mgr__row material-mgr__row--folder"
            :class="{ 'is-selected': selectedFolder?.folder_id === folder.folder_id }"
            title="双击进入"
            @click="selectFolder(folder)"
            @dblclick="enterFolder(folder)"
          >
            <div class="material-mgr__col-name">
              <el-icon class="material-mgr__row-icon material-mgr__row-icon--folder"
                ><Folder
              /></el-icon>
              <span class="material-mgr__row-name" :title="folder.folder_name">
                {{ folder.folder_name }}
              </span>
            </div>
            <span class="material-mgr__col-size">—</span>
            <span class="material-mgr__col-time">
              {{ formatDate(folder.updated_at, 'YYYY-MM-DD') }}
            </span>
            <span class="material-mgr__col-status">
              <el-tag type="warning" size="small" effect="light">文件夹</el-tag>
            </span>
            <div class="material-mgr__col-ops" @click.stop @dblclick.stop>
              <el-button
                text
                :icon="Download"
                size="small"
                title="下载(zip)"
                @click="handleDownloadFolder(folder)"
              />
              <el-button
                v-if="writable"
                text
                :icon="Edit"
                size="small"
                title="重命名"
                @click="openRenameFolder(folder)"
              />
              <el-button
                v-if="writable"
                text
                type="danger"
                :icon="Delete"
                size="small"
                title="删除"
                @click="handleDeleteFolder(folder)"
              />
            </div>
          </div>

          <!-- 文件 -->
          <div v-for="file in files" :key="file.file_id" class="material-mgr__row">
            <div class="material-mgr__col-name">
              <el-icon class="material-mgr__row-icon material-mgr__row-icon--file"
                ><Document
              /></el-icon>
              <span class="material-mgr__row-name" :title="file.file_name">
                {{ file.file_name }}
              </span>
            </div>
            <span class="material-mgr__col-size">{{ formatFileSize(file.file_size) }}</span>
            <span class="material-mgr__col-time">
              {{ formatDate(file.uploaded_at, 'YYYY-MM-DD') }}
            </span>
            <span class="material-mgr__col-status">
              <el-tag :type="STATUS_MAP[file.status].type" size="small" effect="light">
                {{ STATUS_MAP[file.status].text
                }}<template v-if="file.status === 'indexed'">
                  · {{ file.chunk_count }} 切片</template
                >
              </el-tag>
            </span>
            <div class="material-mgr__col-ops">
              <el-button
                v-if="writable && file.status === 'failed'"
                text
                type="warning"
                :icon="Refresh"
                size="small"
                title="重新入库"
                @click="handleReindexFile(file)"
              />
              <el-button
                text
                :icon="Download"
                size="small"
                title="下载"
                @click="handleDownloadFile(file)"
              />
              <el-button
                v-if="writable"
                text
                :icon="RefreshRight"
                size="small"
                title="替换"
                @click="triggerReplace(file)"
              />
              <el-button
                v-if="writable"
                text
                :icon="Edit"
                size="small"
                title="重命名"
                @click="handleRenameFile(file)"
              />
              <el-button
                v-if="writable"
                text
                type="danger"
                :icon="Delete"
                size="small"
                title="删除"
                @click="handleDeleteFile(file)"
              />
            </div>
          </div>
        </div>

        <el-empty
          v-else
          :description="
            writable ? '此文件夹为空，点击右上角「上传文件」或「从旧学年继承」' : '此文件夹为空'
          "
        />
      </section>
    </div>

    <!-- 从旧学年继承资料 -->
    <MaterialInheritDialog v-model="inheritVisible" @done="refresh" />

    <!-- 新建/重命名文件夹弹窗 -->
    <el-dialog
      v-model="folderDialog.visible"
      :title="folderDialog.mode === 'create' ? '新建文件夹' : '重命名文件夹'"
      width="420px"
    >
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="文件夹名">
          <el-input
            v-model="folderDialog.name"
            placeholder="请输入文件夹名称"
            maxlength="50"
            @keyup.enter="submitFolderDialog"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="folderDialog.visible = false">取消</el-button>
        <el-button type="primary" @click="submitFolderDialog">确定</el-button>
      </template>
    </el-dialog>

    <!-- 隐藏文件输入 -->
    <input
      ref="uploadInput"
      type="file"
      :accept="ACCEPT"
      multiple
      hidden
      @change="handleUploadChange"
    />
    <input ref="folderInput" type="file" multiple hidden @change="handleFolderUploadChange" />
    <input ref="replaceInput" type="file" :accept="ACCEPT" hidden @change="handleReplaceChange" />
  </div>
</template>

<style lang="scss" scoped>
.material-mgr {
  padding: $spacing-lg;

  &__head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: $spacing-lg;
    margin-bottom: $spacing-md;
  }

  &__title {
    margin: 0 0 $spacing-xs;
    font-size: 20px;
    font-weight: 700;
    color: $color-text-primary;
  }

  &__desc {
    max-width: 640px;
    margin: 0;
    font-size: 13px;
    line-height: 1.6;
    color: $color-text-secondary;
  }

  &__actions {
    display: flex;
    flex-shrink: 0;
    gap: $spacing-sm;
  }

  &__readonly {
    margin-bottom: $spacing-md;
  }

  &__body {
    display: flex;
    gap: $spacing-md;
    min-height: 520px;
  }

  &__aside {
    flex-shrink: 0;
    width: 240px;
    padding: $spacing-sm;
    background: $color-bg-card;
    border: 1px solid $color-border;
    border-radius: $radius-md;
  }

  &__aside-title {
    padding: $spacing-xs $spacing-sm;
    margin-bottom: $spacing-xs;
    font-size: 12px;
    font-weight: 600;
    color: $color-text-secondary;
  }

  &__root {
    display: flex;
    gap: $spacing-xs;
    align-items: center;
    padding: $spacing-xs $spacing-sm;
    font-size: 13px;
    color: $color-text-primary;
    cursor: pointer;
    border-radius: $radius-sm;
    transition: all 0.3s;

    &:hover {
      background: rgba($color-primary, 0.06);
    }

    &.is-active {
      font-weight: 500;
      color: $color-primary;
      background: rgba($color-primary, 0.1);
    }
  }

  &__main {
    flex: 1;
    min-width: 0;
    padding: $spacing-md;
    background: $color-bg-card;
    border: 1px solid $color-border;
    border-radius: $radius-md;
  }

  &__crumb {
    padding-bottom: $spacing-md;
    margin-bottom: $spacing-md;
    border-bottom: 1px solid $color-divider;
  }

  &__crumb-link {
    cursor: pointer;

    &:hover {
      color: $color-primary;
    }
  }

  // 资料区为信息列表：名称列占满剩余宽度，其余字段定宽，长文件名不再被卡片宽度截断
  &__list {
    overflow: hidden;
    border: 1px solid $color-border;
    border-radius: $radius-md;
  }

  &__list-head,
  &__row {
    display: flex;
    gap: $spacing-md;
    align-items: center;
    padding: 0 $spacing-md;
  }

  &__list-head {
    height: 40px;
    background: $color-bg-page;
    border-bottom: 1px solid $color-divider;
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__row {
    min-height: 48px;
    border-bottom: 1px solid $color-divider;
    transition: background-color 0.2s;

    &--folder {
      cursor: pointer;
    }

    &:last-child {
      border-bottom: none;
    }

    &:hover {
      background: rgba($color-primary, 0.04);
    }

    &.is-selected {
      background: rgba($color-primary, 0.08);
    }
  }

  &__row-icon {
    flex-shrink: 0;
    font-size: 18px;

    &--folder {
      color: $color-warning;
    }

    &--file {
      color: $color-primary;
    }
  }

  &__col-name {
    display: flex;
    flex: 1;
    gap: $spacing-sm;
    align-items: center;
    min-width: 0;
  }

  &__row-name {
    overflow: hidden;
    min-width: 0;
    font-size: 14px;
    font-weight: 500;
    color: $color-text-primary;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__col-size {
    flex: 0 0 90px;
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__col-time {
    flex: 0 0 110px;
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__col-status {
    flex: 0 0 150px;
  }

  &__col-ops {
    display: flex;
    flex: 0 0 180px;
    flex-shrink: 0;
    justify-content: flex-end;

    .el-button + .el-button {
      margin-left: 0;
    }
  }
}
</style>
