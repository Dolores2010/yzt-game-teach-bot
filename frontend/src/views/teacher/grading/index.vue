<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getSubmissions } from '@/api/modules/grading'
import { formatDate } from '@/utils/format'
import { useLoading } from '@/composables/useLoading'
import { ElMessage } from 'element-plus'

const router = useRouter()
const { loading, withLoading } = useLoading()

const submissions = ref<CodeSubmission[]>([])
const activeTab = ref<'pending' | 'graded' | 'all'>('pending')

const statusMap: Record<string, { label: string; type: 'warning' | 'success' }> = {
  pending: { label: '待批阅', type: 'warning' },
  graded: { label: '已批阅', type: 'success' },
}

/** 智能体决策在列表中的标记，便于教师优先处理被流转的提交 */
const aiActionMap: Record<
  AiGradingAction,
  { label: string; type: 'success' | 'warning' | 'info' }
> = {
  auto_graded: { label: '智能体已定分', type: 'success' },
  needs_review: { label: '待教师裁定', type: 'warning' },
  failed: { label: '批阅未完成', type: 'info' },
}

const filteredSubmissions = computed(() => {
  if (activeTab.value === 'all') return submissions.value
  return submissions.value.filter((s) => s.status === activeTab.value)
})

const pendingCount = computed(() => submissions.value.filter((s) => s.status === 'pending').length)
const gradedCount = computed(() => submissions.value.filter((s) => s.status === 'graded').length)

async function fetchSubmissions() {
  await withLoading(async () => {
    try {
      const { data } = await getSubmissions()
      submissions.value = data.data
    } catch {
      ElMessage.error('加载批阅列表失败')
    }
  })
}

function handleGrade(row: CodeSubmission) {
  router.push({ name: 'TeacherGradingDetail', params: { id: row.id } })
}

onMounted(() => {
  fetchSubmissions()
})
</script>

<template>
  <div v-loading="loading" class="teacher-grading">
    <div class="teacher-grading__header">
      <h2 class="teacher-grading__title">代码题批阅</h2>
      <p class="teacher-grading__desc">选择题 / 判断题由系统自动评分，教师仅需批阅代码题</p>
    </div>

    <el-tabs v-model="activeTab" class="teacher-grading__tabs">
      <el-tab-pane :label="`待批阅 (${pendingCount})`" name="pending" />
      <el-tab-pane :label="`已批阅 (${gradedCount})`" name="graded" />
      <el-tab-pane label="全部" name="all" />
    </el-tabs>

    <el-table :data="filteredSubmissions" stripe style="width: 100%">
      <el-table-column prop="studentName" label="学生" min-width="90" sortable />
      <el-table-column label="关卡" min-width="120" sortable show-overflow-tooltip>
        <template #default="{ row }">
          <span class="teacher-grading__level">{{ row.levelLabel }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="levelCategory" label="知识点" min-width="90" />
      <el-table-column label="题型" min-width="80">
        <template #default>
          <el-tag type="success" size="small" effect="plain">代码题</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="满分" min-width="70">
        <template #default="{ row }">
          {{ row.maxScore }}
        </template>
      </el-table-column>
      <el-table-column label="得分" min-width="80">
        <template #default="{ row }">
          <span v-if="row.status === 'graded'" class="teacher-grading__score">
            {{ row.score }}
          </span>
          <span v-else class="teacher-grading__score teacher-grading__score--pending">—</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" min-width="90" sortable>
        <template #default="{ row }">
          <el-tag :type="statusMap[row.status]?.type ?? 'info'" size="small">
            {{ statusMap[row.status]?.label ?? row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="aiAction" label="智能体" min-width="110" sortable>
        <template #default="{ row }">
          <el-tag
            v-if="row.aiAction"
            :type="aiActionMap[row.aiAction as AiGradingAction]?.type ?? 'info'"
            size="small"
            effect="plain"
          >
            {{ aiActionMap[row.aiAction as AiGradingAction]?.label ?? row.aiAction }}
          </el-tag>
          <span v-else class="teacher-grading__score--pending">未批阅</span>
        </template>
      </el-table-column>
      <el-table-column label="提交时间" min-width="150" sortable>
        <template #default="{ row }">
          {{ formatDate(row.submittedAt) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="90" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link size="small" @click="handleGrade(row as CodeSubmission)">
            {{ row.status === 'pending' ? '批阅' : '查看' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style lang="scss" scoped>
.teacher-grading {
  padding: $spacing-md;

  &__header {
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

  &__tabs {
    margin-bottom: $spacing-md;
  }

  &__level {
    font-weight: 600;
    color: $color-text-primary;
  }

  &__score {
    font-size: 15px;
    font-weight: 700;
    color: $color-success;

    &--pending {
      color: $color-text-placeholder;
      font-weight: 400;
    }
  }
}
</style>
