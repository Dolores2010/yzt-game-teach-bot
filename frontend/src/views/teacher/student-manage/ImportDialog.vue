<script setup lang="ts">
/**
 * 学生 Excel 批量创建对话框。
 *
 * 解析 → 预览校验 → 只提交有效行；成功后触发 `imported`，由父页面刷新名单。
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadFile } from 'element-plus'
import { Upload, Download } from '@element-plus/icons-vue'
import { batchCreateStudents } from '@/api/modules/student'
import { parseStudentExcel, downloadStudentTemplate } from '@/utils/excel'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  imported: []
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const previews = ref<StudentImportPreview[]>([])
const importing = ref(false)

const validCount = computed(() => previews.value.filter((p) => p.valid).length)
const invalidCount = computed(() => previews.value.filter((p) => !p.valid).length)

async function handleExcelChange(uploadFile: UploadFile) {
  const file = uploadFile.raw
  if (!file) return
  if (!/\.xlsx?$/i.test(file.name)) {
    ElMessage.warning('请上传 .xlsx 或 .xls 文件')
    return
  }
  try {
    previews.value = await parseStudentExcel(file)
    if (previews.value.length === 0) {
      ElMessage.warning('未解析到任何数据行')
    }
  } catch {
    ElMessage.error('Excel 解析失败，请检查文件格式')
  }
}

async function handleConfirm() {
  if (importing.value) return
  const valid = previews.value.filter((p) => p.valid)
  if (valid.length === 0) {
    ElMessage.warning('没有可导入的有效数据')
    return
  }
  importing.value = true
  try {
    const payload: StudentBatchPayload = {
      students: valid.map((p) => ({
        username: p.row.studentNo,
        realName: p.row.realName,
        className: p.row.className || '',
        password: p.row.password || '123456',
      })),
    }
    const { data } = await batchCreateStudents(payload)
    const created = data.data.total
    const enrolled = data.data.enrolled
    ElMessage.success(
      `成功创建 ${created} 个学生账号${enrolled > 0 ? `，已有学号补选 ${enrolled} 个` : ''}`,
    )
    visible.value = false
    previews.value = []
    emit('imported')
  } catch (err) {
    ElMessage.error((err as Error).message || '导入失败')
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="批量创建学生"
    width="760px"
    destroy-on-close
    @closed="previews = []"
  >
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
        <el-button text :icon="Download" @click="downloadStudentTemplate">下载模板</el-button>
      </div>

      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="Excel 字段：学号、姓名必填；班级可填写新班级名称，留空仅适用于教师恰好负责一个班级；密码留空默认 123456"
        class="import-dialog__alert"
      />

      <el-alert
        v-if="previews.length > 0"
        :title="`共解析 ${previews.length} 行：有效 ${validCount} 行，错误 ${invalidCount} 行`"
        :type="invalidCount > 0 ? 'warning' : 'success'"
        :closable="false"
        show-icon
        class="import-dialog__alert"
      />

      <el-table
        v-if="previews.length > 0"
        :data="previews"
        max-height="340"
        style="width: 100%"
        :row-class-name="({ row }) => (row.valid ? '' : 'is-error-row')"
      >
        <el-table-column type="index" label="#" width="50" />
        <el-table-column label="学号" min-width="120">
          <template #default="{ row }">{{ row.row.studentNo }}</template>
        </el-table-column>
        <el-table-column label="姓名" min-width="90">
          <template #default="{ row }">{{ row.row.realName }}</template>
        </el-table-column>
        <el-table-column label="班级" min-width="110">
          <template #default="{ row }">{{ row.row.className || '自动匹配' }}</template>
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
      <el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="importing"
        :disabled="validCount === 0"
        @click="handleConfirm"
      >
        创建有效账号（{{ validCount }}）
      </el-button>
    </template>
  </el-dialog>
</template>

<style lang="scss" scoped>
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

  &__error {
    font-size: 12px;
    color: $color-danger;
  }

  :deep(.is-error-row) {
    background-color: rgba($color-danger, 0.04);
  }
}
</style>
