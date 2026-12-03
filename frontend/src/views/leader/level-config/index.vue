<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Upload, Download, Delete, Search, RefreshLeft } from '@element-plus/icons-vue'
import type { TableInstance, UploadFile } from 'element-plus'
import {
  getLevelConfigs,
  getSectionConfigs,
  deleteLevelConfig,
  updateLevelConfig,
  batchImportLevels,
} from '@/api/modules/course'
import { parseLevelExcel, downloadLevelTemplate } from '@/utils/excel'
import * as levelFilter from '@/utils/level-filter'
import { useLoading } from '@/composables/useLoading'
import EmptyState from '@/components/EmptyState/index.vue'

const router = useRouter()
const { loading, withLoading } = useLoading()

const levels = ref<LevelConfig[]>([])

// ── 筛选与搜索（本地过滤，逻辑见 utils/level-filter.ts） ──
const searchKeyword = ref('')
const filterLevelType = ref<'all' | 'basic' | 'challenge'>('all')
/** 'all' 全部；NO_SECTION 未归属小节；其余为具体小节名 */
const filterSection = ref('all')
const filterEnabled = ref<'all' | 'enabled' | 'disabled'>('all')

/** 小节权威顺序（按 sortOrder），避免下拉按拼音排成「第二…第一」 */
const sectionOrder = ref<string[]>([])

/** 已出现的小节名，按小节自身顺序排列 */
const sectionNameOptions = computed(() =>
  levelFilter.collectSectionNames(levels.value, sectionOrder.value),
)

const hasActiveFilter = computed(() =>
  levelFilter.hasActiveFilter({
    keyword: searchKeyword.value,
    levelType: filterLevelType.value,
    section: filterSection.value,
    enabled: filterEnabled.value,
  }),
)

/** 按关键词 + 类型 + 小节 + 启停状态过滤后的关卡 */
const filteredLevels = computed(() =>
  levelFilter.filterLevels(levels.value, {
    keyword: searchKeyword.value,
    levelType: filterLevelType.value,
    section: filterSection.value,
    enabled: filterEnabled.value,
  }),
)

function resetFilters() {
  searchKeyword.value = ''
  filterLevelType.value = 'all'
  filterSection.value = 'all'
  filterEnabled.value = 'all'
}

const typeMap: Record<string, { label: string; tag: 'primary' | 'warning' | 'success' }> = {
  choice: { label: '选择题', tag: 'primary' },
  'true-false': { label: '判断题', tag: 'warning' },
  code: { label: '代码题', tag: 'success' },
}

const difficultyMap: Record<string, { label: string; tag: 'success' | 'warning' | 'danger' }> = {
  easy: { label: '简单', tag: 'success' },
  medium: { label: '中等', tag: 'warning' },
  hard: { label: '困难', tag: 'danger' },
}

async function fetchLevels() {
  await withLoading(async () => {
    const { data } = await getLevelConfigs()
    levels.value = data.data.list
  })
  // 小节顺序单独取（失败不影响列表展示，退化为按名称排序）
  try {
    const { data: secData } = await getSectionConfigs()
    sectionOrder.value = secData.data.map((s) => s.title)
  } catch {
    sectionOrder.value = []
  }
}

function handleCreate() {
  router.push({ name: 'LeaderLevelConfigCreate' })
}

function handleEdit(row: LevelConfig) {
  router.push({ name: 'LeaderLevelConfigEdit', params: { id: row.id } })
}

async function handleToggleEnabled(row: LevelConfig) {
  try {
    await updateLevelConfig(row.id, { enabled: !row.enabled })
    row.enabled = !row.enabled
    ElMessage.success(row.enabled ? '已启用' : '已禁用')
  } catch {
    ElMessage.error('操作失败')
  }
}

async function handleDelete(row: LevelConfig) {
  try {
    await ElMessageBox.confirm(`确定删除关卡「${row.title}」吗？`, '删除确认', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
    await deleteLevelConfig(row.id)
    ElMessage.success('删除成功')
    levels.value = levels.value.filter((l) => l.id !== row.id)
    clearSelection()
  } catch {
    // 取消
  }
}

// ── 批量操作 ──
const tableRef = ref<TableInstance>()
const selectedRows = ref<LevelConfig[]>([])

function handleSelectionChange(rows: LevelConfig[]) {
  selectedRows.value = rows
}

function clearSelection() {
  selectedRows.value = []
  tableRef.value?.clearSelection()
}

/** 逐条调用更新接口并汇总结果，单条失败不影响其余关卡 */
async function batchSetEnabled(enabled: boolean) {
  const action = enabled ? '启用' : '禁用'
  const rows = selectedRows.value.filter((r) => r.enabled !== enabled)
  if (rows.length === 0) {
    ElMessage.info(`所选关卡已全部${action}`)
    return
  }
  const results = await Promise.allSettled(rows.map((r) => updateLevelConfig(r.id, { enabled })))
  const ok = results.filter((r) => r.status === 'fulfilled').length
  const failed = results.length - ok
  if (failed > 0) {
    ElMessage.warning(`已${action} ${ok} 个关卡，${failed} 个失败`)
  } else {
    ElMessage.success(`已${action} ${ok} 个关卡`)
  }
  clearSelection()
  await fetchLevels()
}

async function handleBatchDelete() {
  const rows = [...selectedRows.value]
  if (rows.length === 0) return
  try {
    await ElMessageBox.confirm(
      `确定删除选中的 ${rows.length} 个关卡吗？该操作不可恢复。`,
      '批量删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  const results = await Promise.allSettled(rows.map((r) => deleteLevelConfig(r.id)))
  const ok = results.filter((r) => r.status === 'fulfilled').length
  const failed = results.length - ok
  if (failed > 0) {
    ElMessage.warning(`已删除 ${ok} 个关卡，${failed} 个失败`)
  } else {
    ElMessage.success(`已删除 ${ok} 个关卡`)
  }
  clearSelection()
  await fetchLevels()
}

// ── Excel 批量导入 ──
const importDialogVisible = ref(false)
const importPreviews = ref<LevelImportPreview[]>([])
const importing = ref(false)
/** 同名关卡处理策略：skip 跳过（默认）/ overwrite 覆盖 / create 全部新建 */
const onConflict = ref<'create' | 'skip' | 'overwrite'>('skip')

function openImportDialog() {
  importPreviews.value = []
  onConflict.value = 'skip'
  importDialogVisible.value = true
}

async function handleExcelChange(uploadFile: UploadFile) {
  const file = uploadFile.raw
  if (!file) return
  if (!/\.xlsx?$/i.test(file.name)) {
    ElMessage.warning('请上传 .xlsx 或 .xls 文件')
    return
  }
  try {
    const previews = await parseLevelExcel(file)
    importPreviews.value = previews
    if (previews.length === 0) {
      ElMessage.warning('未解析到任何数据行')
    }
  } catch {
    ElMessage.error('Excel 解析失败，请检查文件格式')
  }
}

const validCount = computed(() => importPreviews.value.filter((p) => p.valid).length)
const invalidCount = computed(() => importPreviews.value.filter((p) => !p.valid).length)

/** 现有本学期关卡的 (名称, 类型) 集合，用于在预览里提前标出同名冲突 */
const existingNames = computed(
  () => new Set(levels.value.map((lv) => `${lv.title}\u0000${lv.type}`)),
)

/** 本次导入中与现有题干同名的行数 */
const duplicateCount = computed(
  () =>
    importPreviews.value.filter(
      (p) => p.valid && p.config && existingNames.value.has(`${p.row.title}\u0000${p.config.type}`),
    ).length,
)

async function handleConfirmImport() {
  const valid = importPreviews.value.filter((p) => p.valid && p.config)
  if (valid.length === 0) {
    ElMessage.warning('没有可导入的有效数据')
    return
  }
  importing.value = true
  try {
    const { data } = await batchImportLevels(
      valid.map((p) => p.config!),
      onConflict.value,
    )
    const { created, updated, skipped } = data.data
    const parts = [`新建 ${created} 条`]
    if (updated) parts.push(`更新 ${updated} 条`)
    if (skipped) parts.push(`跳过 ${skipped} 条`)
    ElMessage.success(`导入完成：${parts.join('，')}`)
    importDialogVisible.value = false
    await fetchLevels()
  } catch {
    ElMessage.error('导入失败')
  } finally {
    importing.value = false
  }
}

onMounted(() => {
  fetchLevels()
})
</script>

<template>
  <div v-loading="loading" class="level-config-page">
    <div class="level-config-page__header">
      <div>
        <h2 class="level-config-page__title">关卡配置</h2>
        <p class="level-config-page__desc">
          配置闯关题目，支持单个新建与 Excel 批量导入（选择/判断/代码三种题型）
        </p>
      </div>
      <div class="level-config-page__header-actions">
        <el-button :icon="Download" @click="downloadLevelTemplate">下载模板</el-button>
        <el-button :icon="Upload" @click="openImportDialog">批量导入</el-button>
        <el-button type="primary" :icon="Plus" @click="handleCreate">新建关卡</el-button>
      </div>
    </div>

    <div v-if="selectedRows.length > 0" class="level-config-page__batch">
      <span class="level-config-page__batch-text">已选 {{ selectedRows.length }} 个关卡</span>
      <el-button size="small" type="success" plain @click="batchSetEnabled(true)">
        批量启用
      </el-button>
      <el-button size="small" type="warning" plain @click="batchSetEnabled(false)">
        批量禁用
      </el-button>
      <el-button size="small" type="danger" plain :icon="Delete" @click="handleBatchDelete">
        批量删除
      </el-button>
      <el-button size="small" text @click="clearSelection">取消选择</el-button>
    </div>

    <!-- 筛选与搜索：数据已一次性载入，这里做本地过滤，不额外发请求 -->
    <div class="level-config-page__filters">
      <el-input
        v-model="searchKeyword"
        :prefix-icon="Search"
        placeholder="搜索关卡名称 / 知识点 / 题干"
        clearable
        class="level-config-page__filters-search"
      />
      <el-select v-model="filterLevelType" class="level-config-page__filters-select">
        <el-option label="全部类型" value="all" />
        <el-option label="仅普通题" value="basic" />
        <el-option label="仅隐藏题" value="challenge" />
      </el-select>
      <el-select v-model="filterSection" class="level-config-page__filters-select">
        <el-option label="全部小节" value="all" />
        <el-option v-for="name in sectionNameOptions" :key="name" :label="name" :value="name" />
        <el-option label="未归属小节" value="__none__" />
      </el-select>
      <el-select v-model="filterEnabled" class="level-config-page__filters-select">
        <el-option label="全部状态" value="all" />
        <el-option label="已启用" value="enabled" />
        <el-option label="已禁用" value="disabled" />
      </el-select>
      <el-button v-if="hasActiveFilter" text :icon="RefreshLeft" @click="resetFilters">
        重置
      </el-button>
      <span class="level-config-page__filters-count">
        <template v-if="hasActiveFilter">
          筛选出 {{ filteredLevels.length }} / {{ levels.length }} 条
        </template>
        <template v-else>共 {{ levels.length }} 条</template>
      </span>
    </div>

    <el-table
      ref="tableRef"
      :data="filteredLevels"
      stripe
      style="width: 100%"
      @selection-change="handleSelectionChange"
    >
      <template #empty>
        <EmptyState
          :description="hasActiveFilter ? '没有符合条件的题目，试试调整筛选' : '暂无题目'"
        />
      </template>
      <el-table-column type="selection" width="44" />
      <el-table-column type="index" label="#" width="50" />
      <el-table-column prop="title" label="关卡名称" min-width="140" show-overflow-tooltip />
      <el-table-column prop="category" label="知识点" min-width="90" />
      <el-table-column label="关卡类型" width="100">
        <template #default="{ row }">
          <el-tag v-if="row.type === 'challenge'" type="danger" size="small" effect="dark">
            隐藏
          </el-tag>
          <el-tag v-else type="info" size="small" effect="plain">普通</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="所属小节" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">
          <span v-if="row.sectionTitle">{{ row.sectionTitle }}</span>
          <span v-else class="level-config-page__muted">未归属</span>
        </template>
      </el-table-column>
      <el-table-column label="题型" min-width="90">
        <template #default="{ row }">
          <el-tag :type="typeMap[row.question.type]?.tag ?? 'info'" size="small">
            {{ typeMap[row.question.type]?.label ?? row.question.type }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="难度" min-width="90">
        <template #default="{ row }">
          <el-tag :type="difficultyMap[row.difficulty]?.tag ?? 'info'" size="small" effect="plain">
            {{ difficultyMap[row.difficulty]?.label ?? row.difficulty }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="score" label="分值" min-width="70" />
      <el-table-column label="状态" min-width="90">
        <template #default="{ row }">
          <el-switch :model-value="row.enabled" @change="handleToggleEnabled(row as LevelConfig)" />
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="130" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link size="small" @click="handleEdit(row as LevelConfig)"
            >编辑</el-button
          >
          <el-button
            type="danger"
            link
            size="small"
            :icon="Delete"
            @click="handleDelete(row as LevelConfig)"
            >删除</el-button
          >
        </template>
      </el-table-column>
    </el-table>

    <EmptyState
      v-if="!loading && levels.length === 0"
      description="暂无关卡配置，点击「新建关卡」或「批量导入」开始"
    />

    <!-- 批量导入对话框 -->
    <el-dialog v-model="importDialogVisible" title="批量导入关卡" width="820px" destroy-on-close>
      <div class="import-dialog">
        <div class="import-dialog__top">
          <el-upload
            :auto-upload="false"
            :show-file-list="false"
            accept=".xlsx,.xls"
            :on-change="handleExcelChange"
          >
            <el-button type="primary" :icon="Upload">选择 Excel 文件</el-button>
          </el-upload>
          <el-button text :icon="Download" @click="downloadLevelTemplate">下载模板</el-button>
        </div>

        <el-alert
          v-if="importPreviews.length > 0"
          :title="`共解析 ${importPreviews.length} 行：有效 ${validCount} 行，错误 ${invalidCount} 行`"
          :type="invalidCount > 0 ? 'warning' : 'success'"
          :closable="false"
          show-icon
          class="import-dialog__alert"
        />

        <!-- 同名冲突处理策略 -->
        <div v-if="importPreviews.length > 0" class="import-dialog__conflict">
          <span class="import-dialog__conflict-label">同名关卡已存在时：</span>
          <el-radio-group v-model="onConflict" size="small">
            <el-radio-button value="skip">跳过（推荐）</el-radio-button>
            <el-radio-button value="overwrite">覆盖更新</el-radio-button>
            <el-radio-button value="create">全部新建</el-radio-button>
          </el-radio-group>
          <span v-if="duplicateCount > 0" class="import-dialog__conflict-hint">
            本次有 {{ duplicateCount }} 行与现有题干同名
          </span>
        </div>

        <el-table
          v-if="importPreviews.length > 0"
          :data="importPreviews"
          max-height="360"
          style="width: 100%"
          :row-class-name="({ row }) => (row.valid ? '' : 'is-error-row')"
        >
          <el-table-column type="index" label="#" width="50" />
          <el-table-column label="关卡名称" min-width="120" show-overflow-tooltip>
            <template #default="{ row }">{{ row.row.title }}</template>
          </el-table-column>
          <el-table-column label="知识点" min-width="80">
            <template #default="{ row }">{{ row.row.category }}</template>
          </el-table-column>
          <el-table-column label="题型" min-width="80">
            <template #default="{ row }">{{ row.row.type }}</template>
          </el-table-column>
          <el-table-column label="难度" min-width="70">
            <template #default="{ row }">{{ row.row.difficulty }}</template>
          </el-table-column>
          <el-table-column label="同名" width="90">
            <template #default="{ row }">
              <el-tag
                v-if="row.valid && existingNames.has(`${row.row.title}\u0000${row.config?.type}`)"
                type="warning"
                size="small"
              >
                已存在
              </el-tag>
              <span v-else class="import-dialog__new">新增</span>
            </template>
          </el-table-column>
          <el-table-column label="校验" min-width="220">
            <template #default="{ row }">
              <el-tag v-if="row.valid" type="success" size="small">通过</el-tag>
              <span v-else class="import-dialog__error">{{ row.error }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <template #footer>
        <el-button @click="importDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="importing"
          :disabled="validCount === 0"
          @click="handleConfirmImport"
        >
          导入有效数据（{{ validCount }}）
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style lang="scss" scoped>
.level-config-page {
  padding: $spacing-md;

  &__header {
    @include flex-between;

    margin-bottom: $spacing-lg;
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

  &__header-actions {
    display: flex;
    gap: $spacing-sm;
  }

  &__filters {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: $spacing-sm;
    margin-bottom: $spacing-md;
  }

  &__filters-search {
    width: 260px;
  }

  &__filters-select {
    width: 150px;
  }

  &__filters-count {
    margin-left: auto;
    font-size: 13px;
    color: $color-text-secondary;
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

  &__muted {
    font-size: 12px;
    color: $color-text-placeholder;
  }
}

.import-dialog {
  &__top {
    display: flex;
    align-items: center;
    gap: $spacing-md;
    margin-bottom: $spacing-md;
  }

  &__alert {
    margin-bottom: $spacing-md;
  }

  &__conflict {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: $spacing-sm;
    margin-bottom: $spacing-md;
  }

  &__conflict-label {
    font-size: 13px;
    color: $color-text-secondary;
  }

  &__conflict-hint {
    font-size: 12px;
    color: $color-warning;
  }

  &__new {
    font-size: 12px;
    color: $color-text-placeholder;
  }

  &__error {
    font-size: 12px;
    color: $color-danger;
  }

  :deep(.is-error-row) {
    background-color: rgba($color-danger, 0.04);
  }
}
</style>
