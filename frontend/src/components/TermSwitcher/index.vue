<script setup lang="ts">
/**
 * 学期切换器：展示当前查看的学年学期，支持切换数据视角。
 *
 * - 学生：仅能在自己有选课记录的学期间切换，纯查看历史；
 * - 教师 / 组长：可查看全部学期，并可把系统「当前学期」推进到新学年
 *   （原学期随即归档为只读）。
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Calendar } from '@element-plus/icons-vue'
import { useTermStore } from '@/stores/term'
import { useAuthStore } from '@/stores/auth'
import { createTerm } from '@/api/modules/term'

const termStore = useTermStore()
const authStore = useAuthStore()

/** 切换学期后通知父级刷新当前页数据 */
const emit = defineEmits<{ (e: 'change', termId: string): void }>()

const switching = ref(false)
const creating = ref(false)

/** 仅教师 / 组长可推进系统当前学期 */
const canAdvance = computed(() => ['teacher', 'leader'].includes(authStore.role))

const options = computed(() =>
  termStore.terms.map((t) => ({
    value: t.termId,
    label: t.name,
    isCurrent: t.termId === termStore.currentTermId,
  })),
)

onMounted(() => {
  if (!termStore.terms.length) {
    termStore.loadTerms().catch(() => ElMessage.error('学期列表加载失败'))
  }
})

/** 切换查看的学期；选中非当前学期时提示只读 */
function handleChange(termId: string) {
  termStore.selectTerm(termId)
  emit('change', termId)
}

async function handleCreate() {
  let academicYear: string
  try {
    const result = await ElMessageBox.prompt('输入学年，例如 2026-2027', '新建学期', {
      inputPattern: /^\d{4}-\d{4}$/,
      inputErrorMessage: '格式应为 2026-2027',
      confirmButtonText: '创建',
      cancelButtonText: '取消',
    })
    academicYear = result.value.trim()
  } catch {
    return
  }
  creating.value = true
  try {
    const { data } = await createTerm({ academicYear, semester: 2 })
    await termStore.loadTerms()
    termStore.selectTerm(data.data.termId)
    emit('change', data.data.termId)
    ElMessage.success('学期已创建；需要使用时请点击「设为当前学期」')
  } catch (err) {
    ElMessage.error((err as Error).message || '创建失败')
  } finally {
    creating.value = false
  }
}

/** 把系统当前学期推进到选中学年（原学期归档只读） */
async function handleAdvance() {
  const target = termStore.selectedTerm
  if (!target) return
  try {
    await ElMessageBox.confirm(
      `确认将系统当前学期切换为「${target.name}」？切换后原学期数据将归档为只读。`,
      '切换当前学期',
      { type: 'warning', confirmButtonText: '确认切换', cancelButtonText: '取消' },
    )
  } catch {
    return // 用户取消
  }
  switching.value = true
  try {
    await termStore.switchCurrent(target.termId)
    ElMessage.success('当前学期已切换')
    emit('change', target.termId)
  } catch (err) {
    ElMessage.error((err as Error).message || '切换失败')
  } finally {
    switching.value = false
  }
}
</script>

<template>
  <div class="term-switcher">
    <el-icon class="term-switcher__icon"><Calendar /></el-icon>
    <el-select
      :model-value="termStore.selectedTermId"
      :loading="termStore.loading"
      class="term-switcher__select"
      placeholder="选择学期"
      @change="handleChange"
    >
      <el-option v-for="item in options" :key="item.value" :label="item.label" :value="item.value">
        <span class="term-switcher__option">
          <span>{{ item.label }}</span>
          <el-tag v-if="item.isCurrent" size="small" type="success" effect="plain">进行中</el-tag>
        </span>
      </el-option>
    </el-select>

    <el-tag v-if="!termStore.writable" size="small" type="info" effect="plain"> 只读 </el-tag>

    <el-button
      v-if="authStore.role === 'leader'"
      size="small"
      text
      type="primary"
      :loading="creating"
      @click="handleCreate"
      >新建学期</el-button
    >

    <el-button
      v-if="canAdvance && !termStore.writable && termStore.selectedTermId"
      :loading="switching"
      size="small"
      text
      type="primary"
      @click="handleAdvance"
    >
      设为当前学期
    </el-button>
  </div>
</template>

<style lang="scss" scoped>
.term-switcher {
  display: flex;
  align-items: center;
  gap: $spacing-xs;

  &__icon {
    color: $color-text-secondary;
  }

  &__select {
    width: 200px;
  }

  &__option {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-sm;
  }
}
</style>
