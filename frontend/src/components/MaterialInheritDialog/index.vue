<script setup lang="ts">
/**
 * 跨学年课程资料继承弹窗（组长）。
 *
 * 从任一历史学期挑选文件夹 / 文件，复制到当前学期（复制而非引用，新学年可独立增删改）。
 * 树为懒加载：展开文件夹时才拉取其下文件，避免一次性 N+1 请求。
 * 勾选语义与后端一致——勾中文件夹即继承其整棵子树，单独勾文件则只取该文件。
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type Node from 'element-plus/es/components/tree/src/model/node'
import { getMaterialFolders, getMaterialFiles } from '@/api/modules/course'
import { inheritMaterials, getTermSummary } from '@/api/modules/term'
import { useTermStore } from '@/stores/term'

/** 树节点：文件夹与文件共用，kind 区分提交时归入 folderIds 还是 fileIds */
interface InheritNode {
  /** 节点唯一键：文件夹取 folder_id，文件取 file_id（两者命名空间不重叠） */
  key: string
  label: string
  kind: 'folder' | 'file'
  isLeaf: boolean
}

const visible = defineModel<boolean>({ required: true })

const emit = defineEmits<{
  /** 继承完成（含 0 文件的情况），宿主页面据此刷新列表 */
  done: []
}>()

const termStore = useTermStore()

const sourceTermId = ref('')
const submitting = ref(false)
/** 文件夹拉取完成后才渲染树：否则树会先以空目录发一次文件请求，与重建后的请求撞上被去重取消 */
const treeReady = ref(false)
/** 变更来源学期时自增，作为 el-tree 的 key 强制重建，清空既有勾选与缓存 */
const treeKey = ref(0)
const treeRef = ref<{ getCheckedNodes: () => InheritNode[] }>()
/** 来源学期的全部文件夹（扁平），供懒加载时就地取子级，无需重复请求 */
const flatFolders = ref<MaterialFolder[]>([])
/** 来源学期数据概况，用于在勾选前提示其资料存量；拉取失败不阻断继承 */
const sourceSummary = ref<TermSummary | null>(null)

/** 来源学期存量提示：资料数为 0 时提前告知，免得空勾一遍 */
const sourceHint = computed(() => {
  const s = sourceSummary.value
  if (!s) return ''
  return s.materialFileCount
    ? `该学期共有 ${s.materialFileCount} 份课程资料、${flatFolders.value.length} 个文件夹`
    : '该学期暂无课程资料，请另选来源学期'
})

/** 可选来源：除当前查看学期外的其他学期（通常是往届） */
const sourceOptions = computed(() =>
  termStore.terms.filter((t) => t.termId !== termStore.selectedTermId),
)

const treeProps = { label: 'label', isLeaf: 'isLeaf' }

async function handleSourceChange(termId: string) {
  treeReady.value = false
  flatFolders.value = []
  sourceSummary.value = null
  if (!termId) return
  // 两个请求 url 不同，不会被请求层的同址去重波及，可并发
  const [folders, summary] = await Promise.allSettled([
    getMaterialFolders(termId),
    getTermSummary(termId),
  ])
  if (folders.status === 'rejected') {
    ElMessage.error((folders.reason as Error).message || '加载来源学期文件夹失败')
    return
  }
  flatFolders.value = folders.value.data.data ?? []
  if (summary.status === 'fulfilled') sourceSummary.value = summary.value.data.data
  treeKey.value += 1
  treeReady.value = true
}

/**
 * 懒加载子节点：文件夹子级取自已拉取的扁平表，文件需按目录请求。
 * 请求层会取消同 method+url 的在途重复请求，故此处每次仅发一条。
 */
async function loadNode(node: Node, resolve: (data: InheritNode[]) => void) {
  const data = node.data as InheritNode | undefined
  if (!sourceTermId.value || (node.level > 0 && data?.kind === 'file')) {
    resolve([])
    return
  }
  const parentId = node.level === 0 ? null : (data?.key ?? null)

  const folders: InheritNode[] = flatFolders.value
    .filter((f) => (f.parent_id || null) === parentId)
    .map((f) => ({ key: f.folder_id, label: f.folder_name, kind: 'folder', isLeaf: false }))

  let files: InheritNode[] = []
  try {
    const { data: res } = await getMaterialFiles(parentId || undefined, sourceTermId.value)
    files = (res.data.items ?? []).map((f) => ({
      key: f.file_id,
      label: f.file_name,
      kind: 'file',
      isLeaf: true,
    }))
  } catch (err) {
    ElMessage.error((err as Error).message || '加载文件失败')
  }
  resolve([...folders, ...files])
}

async function handleSubmit() {
  if (!sourceTermId.value) {
    ElMessage.warning('请选择来源学期')
    return
  }
  const checked = treeRef.value?.getCheckedNodes() ?? []
  const folderIds = checked.filter((n) => n.kind === 'folder').map((n) => n.key)
  const fileIds = checked.filter((n) => n.kind === 'file').map((n) => n.key)
  if (!folderIds.length && !fileIds.length) {
    ElMessage.warning('请至少勾选一个文件夹或文件')
    return
  }

  submitting.value = true
  try {
    const { data } = await inheritMaterials({
      fromTermId: sourceTermId.value,
      folderIds,
      fileIds,
    })
    const r = data.data
    const text = `新建文件夹 ${r.folders} 个，复制文件 ${r.files} 个，跳过 ${r.skipped} 个`
    if (r.files) ElMessage.success(`继承完成：${text}`)
    else ElMessage.warning(`未复制任何文件：${text}`)
    visible.value = false
    emit('done')
  } catch (err) {
    ElMessage.error((err as Error).message || '继承失败')
  } finally {
    submitting.value = false
  }
}

/** 关闭时重置，下次打开从干净状态开始 */
function handleClosed() {
  sourceTermId.value = ''
  flatFolders.value = []
  sourceSummary.value = null
  treeReady.value = false
  treeKey.value += 1
}
</script>

<template>
  <el-dialog v-model="visible" title="从旧学年继承课程资料" width="560px" @closed="handleClosed">
    <el-alert type="info" :closable="false" show-icon class="inherit-dialog__tip">
      资料将<strong>复制</strong>到当前学期「{{
        termStore.selectedTermName
      }}」，旧学年数据保持不变。
      勾选文件夹即连同其子文件夹与全部文件一并继承；目标目录下已存在同名文件会自动跳过，可分批多次执行。
    </el-alert>

    <el-form label-width="88px" class="inherit-dialog__form">
      <el-form-item label="来源学期">
        <el-select
          v-model="sourceTermId"
          placeholder="请选择要继承的学年"
          class="inherit-dialog__select"
          @change="handleSourceChange"
        >
          <el-option v-for="t in sourceOptions" :key="t.termId" :label="t.name" :value="t.termId" />
        </el-select>
        <div v-if="sourceHint" class="inherit-dialog__hint">{{ sourceHint }}</div>
      </el-form-item>
    </el-form>

    <div class="inherit-dialog__tree">
      <el-tree
        v-if="treeReady"
        :key="treeKey"
        ref="treeRef"
        lazy
        show-checkbox
        node-key="key"
        :props="treeProps"
        :load="loadNode"
      />
      <el-empty v-else description="请先选择来源学期" :image-size="60" />
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">开始继承</el-button>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.inherit-dialog {
  &__tip {
    margin-bottom: $spacing-md;
    line-height: 1.7;
  }

  &__form {
    margin-bottom: $spacing-sm;
  }

  &__select {
    width: 100%;
  }

  &__hint {
    width: 100%;
    font-size: 12px;
    line-height: 1.6;
    color: $color-text-secondary;
  }

  &__tree {
    max-height: 320px;
    padding: $spacing-sm;
    overflow-y: auto;
    border: 1px solid $color-border;
    border-radius: $radius-sm;
  }
}
</style>
