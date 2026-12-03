<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import {
  getTeamMembers,
  getCourseInfo,
  updateTeamMember,
  batchUpdateTeamStatus,
  getClasses,
} from '@/api/modules/course'
import { useLoading } from '@/composables/useLoading'
import EmptyState from '@/components/EmptyState/index.vue'
import TeamMemberCard from '@/components/TeamMemberCard/index.vue'
import TeacherFormDialog from '@/components/TeacherFormDialog/index.vue'

const { loading, withLoading } = useLoading()

const members = ref<TeamMember[]>([])
const course = ref<CourseInfo | null>(null)
const searchQuery = ref('')
const statusFilter = ref<'all' | 'active' | 'inactive'>('all')
const selectedIds = ref<string[]>([])

/** 可分配班级（从接口获取，禁止硬编码） */
const classOptions = ref<ClassOption[]>([])

const filteredMembers = computed(() => {
  let list = members.value
  if (statusFilter.value !== 'all') {
    list = list.filter((m) => m.status === statusFilter.value)
  }
  if (searchQuery.value) {
    const q = searchQuery.value.toLowerCase()
    list = list.filter(
      (m) => m.realName.toLowerCase().includes(q) || m.username.toLowerCase().includes(q),
    )
  }
  // 组长置顶
  return [...list].sort((a, b) => {
    if (a.role === 'leader' && b.role !== 'leader') return -1
    if (a.role !== 'leader' && b.role === 'leader') return 1
    return 0
  })
})

/** 可批量操作的对象：组长账号不参与启用/停用 */
const selectableIds = computed(() =>
  filteredMembers.value.filter((m) => m.role !== 'leader').map((m) => m.userId),
)
const allSelected = computed(
  () =>
    selectableIds.value.length > 0 &&
    selectableIds.value.every((id) => selectedIds.value.includes(id)),
)
const partiallySelected = computed(
  () => !allSelected.value && selectableIds.value.some((id) => selectedIds.value.includes(id)),
)

async function fetchData() {
  await withLoading(async () => {
    const [teamRes, courseRes, classesRes] = await Promise.all([
      getTeamMembers(),
      getCourseInfo(),
      getClasses(),
    ])
    members.value = teamRes.data.data.list
    course.value = courseRes.data.data
    classOptions.value = classesRes.data.data
    // 清掉已不在列表中的选择
    const visible = new Set(members.value.map((m) => m.userId))
    selectedIds.value = selectedIds.value.filter((id) => visible.has(id))
  })
}

function isSelected(id: string) {
  return selectedIds.value.includes(id)
}

function setSelected(id: string, selected: boolean) {
  if (selected) {
    if (!isSelected(id)) selectedIds.value = [...selectedIds.value, id]
  } else {
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
  }
}

function toggleSelectAll(value: boolean | string | number) {
  const ids = selectableIds.value
  if (value) {
    selectedIds.value = [...new Set([...selectedIds.value, ...ids])]
  } else {
    selectedIds.value = selectedIds.value.filter((id) => !ids.includes(id))
  }
}

async function handleToggleStatus(member: TeamMember) {
  const newStatus = member.status === 'active' ? 'inactive' : 'active'
  try {
    const { data } = await updateTeamMember(member.userId, { status: newStatus })
    Object.assign(member, data.data)
    ElMessage.success(newStatus === 'active' ? '已启用' : '已停用')
  } catch {
    ElMessage.error('操作失败')
  }
}

async function handleBatchStatus(status: 'active' | 'inactive') {
  if (selectedIds.value.length === 0) return
  const action = status === 'active' ? '启用' : '停用'
  try {
    await ElMessageBox.confirm(
      `确认${action}选中的 ${selectedIds.value.length} 位教师？`,
      `${action}确认`,
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    const { data } = await batchUpdateTeamStatus(selectedIds.value, status)
    ElMessage.success(data.msg || `已${action} ${selectedIds.value.length} 位教师`)
    selectedIds.value = []
    await fetchData()
  } catch {
    ElMessage.error('操作失败，请稍后重试')
  }
}

// ── 新增 / 编辑教师 ──
const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const editingMember = ref<TeamMember | null>(null)

function openAddDialog() {
  dialogMode.value = 'create'
  editingMember.value = null
  dialogVisible.value = true
}

function openEditDialog(member: TeamMember) {
  dialogMode.value = 'edit'
  editingMember.value = member
  dialogVisible.value = true
}

onMounted(() => {
  fetchData()
})
</script>

<template>
  <div v-loading="loading" class="team-page">
    <div class="team-page__header">
      <div>
        <h2 class="team-page__title">教师团队</h2>
        <p class="team-page__desc">
          {{ course ? `${course.name} · 共 ${course.teacherCount} 位导师` : '加载中...' }}
        </p>
      </div>
      <el-button type="primary" :icon="Plus" @click="openAddDialog">新增教师</el-button>
    </div>

    <div class="team-page__toolbar">
      <div class="team-page__toolbar-left">
        <el-radio-group v-model="statusFilter">
          <el-radio-button value="all">全部</el-radio-button>
          <el-radio-button value="active">在职</el-radio-button>
          <el-radio-button value="inactive">停用</el-radio-button>
        </el-radio-group>
        <el-checkbox
          v-if="selectableIds.length > 0"
          :model-value="allSelected"
          :indeterminate="partiallySelected"
          @change="toggleSelectAll"
        >
          全选
        </el-checkbox>
      </div>
      <el-input v-model="searchQuery" placeholder="搜索姓名或账号" clearable style="width: 220px" />
    </div>

    <div v-if="selectedIds.length > 0" class="team-page__batch">
      <span class="team-page__batch-text">已选 {{ selectedIds.length }} 位教师</span>
      <el-button size="small" type="success" plain @click="handleBatchStatus('active')">
        批量启用
      </el-button>
      <el-button size="small" type="warning" plain @click="handleBatchStatus('inactive')">
        批量停用
      </el-button>
      <el-button size="small" text @click="selectedIds = []">取消选择</el-button>
    </div>

    <div class="team-page__grid">
      <TeamMemberCard
        v-for="member in filteredMembers"
        :key="member.userId"
        :member="member"
        :selected="isSelected(member.userId)"
        @select="(value) => setSelected(member.userId, value)"
        @toggle="handleToggleStatus(member)"
        @edit="openEditDialog(member)"
      />
    </div>

    <EmptyState v-if="!loading && filteredMembers.length === 0" description="暂无符合条件的导师" />

    <TeacherFormDialog
      v-model="dialogVisible"
      :mode="dialogMode"
      :member="editingMember"
      :class-options="classOptions"
      @saved="fetchData"
    />
  </div>
</template>

<style lang="scss" scoped>
.team-page {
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

  &__toolbar {
    @include flex-between;

    gap: $spacing-md;
    margin-bottom: $spacing-md;
  }

  &__toolbar-left {
    display: flex;
    align-items: center;
    gap: $spacing-md;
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

  &__grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: $spacing-md;
  }
}
</style>
