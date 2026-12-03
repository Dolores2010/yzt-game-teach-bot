<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { TableInstance } from 'element-plus'
import { Upload, Download, Delete, Medal } from '@element-plus/icons-vue'
import { getStudents, deleteStudent, batchDeleteStudents } from '@/api/modules/student'
import { getClasses } from '@/api/modules/course'
import { downloadStudentTemplate } from '@/utils/excel'
import { formatDate } from '@/utils/format'
import { useLoading } from '@/composables/useLoading'
import { useTermStore } from '@/stores/term'
import {
  getStudentBadges,
  grantStudentBadge,
  revokeStudentBadge,
} from '@/api/modules/studentBadges'
import EmptyState from '@/components/EmptyState/index.vue'
import ImportDialog from './ImportDialog.vue'

const { loading, withLoading } = useLoading()
const termStore = useTermStore()
const badgeDialogVisible = ref(false)
const badgeStudent = ref<Student | null>(null)
const badges = ref<Badge[]>([])
const badgeSaving = ref<string | null>(null)

async function openBadges(student: Student) {
  badgeStudent.value = student
  try {
    const { data } = await getStudentBadges(student.id)
    badges.value = data.data
    badgeDialogVisible.value = true
  } catch (err) {
    ElMessage.error((err as Error).message || '徽章加载失败')
  }
}

async function setBadge(badge: Badge) {
  if (!badgeStudent.value || !termStore.writable) return
  badgeSaving.value = badge.id
  try {
    if (badge.unlocked) {
      await revokeStudentBadge(badgeStudent.value.id, badge.id)
    } else {
      await grantStudentBadge(badgeStudent.value.id, badge.id)
    }
    const { data } = await getStudentBadges(badgeStudent.value.id)
    badges.value = data.data
    ElMessage.success(badge.unlocked ? '已撤销徽章' : '已授予徽章')
  } catch (err) {
    ElMessage.error((err as Error).message || '徽章操作失败')
  } finally {
    badgeSaving.value = null
  }
}

const searchQuery = ref('')
const classFilter = ref('')
const riskFilter = ref('')
const classOptions = ref<ClassOption[]>([])
const currentPage = ref(1)
const pageSize = ref(20)
const students = ref<Student[]>([])
const selectedRows = ref<Student[]>([])
const tableRef = ref<TableInstance>()

const riskLevelMap: Record<string, { label: string; type: 'danger' | 'warning' | 'info' }> = {
  high: { label: '高风险', type: 'danger' },
  medium: { label: '中风险', type: 'warning' },
  low: { label: '低风险', type: 'info' },
}

/** 姓名/学号关键字与风险等级在前端过滤，班级筛选走接口（同时受教师所辖班级约束） */
const filteredStudents = computed(() => {
  let list = students.value
  if (searchQuery.value) {
    const q = searchQuery.value.toLowerCase()
    list = list.filter(
      (s) => s.realName.toLowerCase().includes(q) || s.username.toLowerCase().includes(q),
    )
  }
  if (riskFilter.value) {
    list = list.filter((s) => s.riskLevel === riskFilter.value)
  }
  return list
})

const pagedStudents = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredStudents.value.slice(start, start + pageSize.value)
})

async function fetchStudents() {
  await withLoading(async () => {
    const { data } = await getStudents({ classId: classFilter.value || undefined })
    students.value = data.data.list
    clearSelection()
  })
}

function clearSelection() {
  selectedRows.value = []
  tableRef.value?.clearSelection()
}

function handleSelectionChange(rows: Student[]) {
  selectedRows.value = rows
}

async function handleDelete(row: Student) {
  try {
    await ElMessageBox.confirm(
      `确定移除学生「${row.realName}（${row.username}）」吗？`,
      '移除确认',
      {
        type: 'warning',
        confirmButtonText: '移除',
        cancelButtonText: '取消',
      },
    )
    await deleteStudent(row.id)
    ElMessage.success('已移除')
    students.value = students.value.filter((s) => s.id !== row.id)
    clearSelection()
  } catch {
    // 取消
  }
}

async function handleBatchDelete() {
  if (selectedRows.value.length === 0) return
  try {
    await ElMessageBox.confirm(
      `确定将选中的 ${selectedRows.value.length} 名学生移出本学期名册吗？`,
      '批量移除确认',
      { type: 'warning', confirmButtonText: '移除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    const { data } = await batchDeleteStudents(selectedRows.value.map((s) => s.id))
    ElMessage.success(data.msg || '批量移除完成')
    await fetchStudents()
  } catch (err) {
    ElMessage.error((err as Error).message || '批量移除失败')
  }
}

function handlePageChange(page: number) {
  currentPage.value = page
}

// ── 筛选联动 ──
watch(classFilter, () => {
  currentPage.value = 1
  fetchStudents()
})
watch([searchQuery, riskFilter], () => {
  currentPage.value = 1
})

// ── Excel 批量创建 ──
const importDialogVisible = ref(false)

onMounted(async () => {
  await fetchStudents()
  try {
    const { data } = await getClasses()
    classOptions.value = data.data
  } catch {
    // 班级列表失败不阻塞学生名单展示
  }
})
</script>

<template>
  <div v-loading="loading" class="student-manage">
    <div class="student-manage__header">
      <div>
        <h2 class="student-manage__title">学生管理</h2>
        <p class="student-manage__desc">
          批量创建学生账号（学号即登录用户名），查看班级学情与风险预警
        </p>
      </div>
      <div class="student-manage__header-actions">
        <el-button :icon="Download" @click="downloadStudentTemplate">下载模板</el-button>
        <el-button type="primary" :icon="Upload" @click="importDialogVisible = true">
          批量创建学生
        </el-button>
      </div>
    </div>

    <div class="student-manage__toolbar">
      <el-select v-model="classFilter" placeholder="全部班级" clearable style="width: 180px">
        <el-option
          v-for="c in classOptions"
          :key="c.classId"
          :label="c.className"
          :value="c.classId"
        />
      </el-select>
      <el-select v-model="riskFilter" placeholder="全部风险等级" clearable style="width: 160px">
        <el-option label="高风险" value="high" />
        <el-option label="中风险" value="medium" />
        <el-option label="低风险" value="low" />
      </el-select>
      <el-input v-model="searchQuery" placeholder="搜索学号或姓名" clearable style="width: 240px" />
    </div>

    <div v-if="selectedRows.length > 0" class="student-manage__batch">
      <span class="student-manage__batch-text">已选 {{ selectedRows.length }} 名学生</span>
      <el-button type="danger" plain size="small" :icon="Delete" @click="handleBatchDelete">
        批量移除
      </el-button>
      <el-button size="small" text @click="clearSelection">取消选择</el-button>
    </div>

    <el-table
      ref="tableRef"
      :data="pagedStudents"
      stripe
      style="width: 100%"
      @selection-change="handleSelectionChange"
    >
      <el-table-column type="selection" width="44" />
      <el-table-column prop="username" label="学号" min-width="120" sortable />
      <el-table-column prop="realName" label="姓名" min-width="80" />
      <el-table-column prop="className" label="班级" min-width="110" />
      <el-table-column label="当前进度" min-width="180">
        <template #default="{ row }">
          <el-progress :percentage="Math.round(row.currentProgress * 100)" :stroke-width="14" />
        </template>
      </el-table-column>
      <el-table-column label="最近提交" min-width="160">
        <template #default="{ row }">
          {{ row.lastSubmitAt ? formatDate(row.lastSubmitAt) : '-' }}
        </template>
      </el-table-column>
      <el-table-column label="风险等级" min-width="100">
        <template #default="{ row }">
          <el-tag :type="riskLevelMap[row.riskLevel]?.type ?? 'info'" size="small">
            {{ riskLevelMap[row.riskLevel]?.label ?? row.riskLevel }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="150" fixed="right">
        <template #default="{ row }">
          <el-button link size="small" :icon="Medal" @click="openBadges(row as Student)">
            徽章
          </el-button>
          <el-button
            type="danger"
            link
            size="small"
            :icon="Delete"
            @click="handleDelete(row as Student)"
          >
            移除
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <EmptyState
      v-if="!loading && filteredStudents.length === 0"
      description="暂无学生，点击「批量创建学生」开始导入"
    />

    <div class="student-manage__pagination">
      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :total="filteredStudents.length"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        @current-change="handlePageChange"
      />
    </div>

    <ImportDialog v-model="importDialogVisible" @imported="fetchStudents" />

    <el-dialog
      v-model="badgeDialogVisible"
      :title="`管理徽章 · ${badgeStudent?.realName || ''}`"
      width="500px"
    >
      <el-table :data="badges" max-height="420">
        <el-table-column prop="name" label="徽章" min-width="110" />
        <el-table-column prop="description" label="说明" min-width="180" />
        <el-table-column label="操作" width="90">
          <template #default="{ row }">
            <el-button
              link
              :type="row.unlocked ? 'danger' : 'primary'"
              :disabled="!termStore.writable"
              :loading="badgeSaving === row.id"
              @click="setBadge(row as Badge)"
              >{{ row.unlocked ? '撤销' : '授予' }}</el-button
            >
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<style lang="scss" scoped>
.student-manage {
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

  &__toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: $spacing-sm;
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

  &__pagination {
    display: flex;
    justify-content: flex-end;
    margin-top: $spacing-lg;
  }
}
</style>
