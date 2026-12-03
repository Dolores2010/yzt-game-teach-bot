<script setup lang="ts">
/**
 * 教师新增 / 编辑对话框。
 *
 * 组长在教师团队页复用一个表单完成两件事：
 * - 新增：创建教师账号（用户名即登录账号，初始密码默认 123456）
 * - 编辑：修改姓名 / 邮箱 / 负责班级 / 状态，可选重置密码（留空不改）
 *
 * 提交成功后触发 `saved`，由父页面重新拉取团队列表（学生数为实时聚合值）。
 */
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { createTeamMember, updateTeamMember } from '@/api/modules/course'

const props = withDefaults(
  defineProps<{
    /** 是否显示（配合 v-model 使用） */
    modelValue: boolean
    /** 表单模式：新增 / 编辑 */
    mode: 'create' | 'edit'
    /** 编辑模式下的目标成员 */
    member?: TeamMember | null
    /** 当前学期可分配班级 */
    classOptions: ClassOption[]
  }>(),
  { member: null },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  saved: []
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const isEdit = computed(() => props.mode === 'edit')
const formRef = ref<FormInstance>()
const submitting = ref(false)

const form = reactive({
  realName: '',
  username: '',
  email: '',
  classIds: [] as string[],
  status: 'active' as 'active' | 'inactive',
  password: '',
})

const rules: FormRules = {
  realName: [{ required: true, message: '请输入教师姓名', trigger: 'blur' }],
  username: [{ required: true, message: '请输入登录账号', trigger: 'blur' }],
  password: [
    {
      validator: (_rule, value: string, callback) => {
        if (value && value.length < 6) {
          callback(new Error('密码至少 6 位'))
          return
        }
        callback()
      },
      trigger: 'blur',
    },
  ],
}

/** 打开时按模式回填表单：编辑不回显密码，留空即不修改。 */
function resetForm() {
  const member = props.member
  form.realName = isEdit.value ? (member?.realName ?? '') : ''
  form.username = isEdit.value ? (member?.username ?? '') : ''
  form.email = isEdit.value ? (member?.email ?? '') : ''
  // 只回填本学期可选班级：往届班级已不在选项里，保留它会在提交时被判 4004
  const assignable = new Set(props.classOptions.map((c) => c.classId))
  form.classIds = isEdit.value ? (member?.classIds ?? []).filter((id) => assignable.has(id)) : []
  form.status = isEdit.value ? ((member?.status as 'active' | 'inactive') ?? 'active') : 'active'
  form.password = isEdit.value ? '' : '123456'
  formRef.value?.clearValidate()
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) resetForm()
  },
)

async function handleSubmit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    if (isEdit.value && props.member) {
      await updateTeamMember(props.member.userId, {
        realName: form.realName,
        email: form.email,
        classIds: form.classIds,
        status: form.status,
        password: form.password || undefined,
      })
      ElMessage.success(form.password ? '已保存，密码已重置' : '已保存')
    } else {
      const classNames = props.classOptions
        .filter((c) => form.classIds.includes(c.classId))
        .map((c) => c.className)
      await createTeamMember({
        realName: form.realName,
        username: form.username,
        email: form.email || undefined,
        classIds: form.classIds,
        classNames,
        password: form.password || '123456',
      })
      ElMessage.success('教师账号创建成功')
    }
    visible.value = false
    emit('saved')
  } catch {
    ElMessage.error(isEdit.value ? '保存失败，请稍后重试' : '创建失败，账号可能已存在')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="isEdit ? '编辑教师' : '新增教师'"
    width="480px"
    destroy-on-close
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
      <el-form-item label="姓名" prop="realName">
        <el-input v-model="form.realName" placeholder="如：王老师" />
      </el-form-item>
      <el-form-item label="登录账号" prop="username">
        <el-input v-model="form.username" :disabled="isEdit" placeholder="即登录用户名" />
      </el-form-item>
      <el-form-item label="邮箱" prop="email">
        <el-input v-model="form.email" placeholder="选填" />
      </el-form-item>
      <el-form-item label="负责班级" prop="classIds">
        <el-select
          v-model="form.classIds"
          multiple
          placeholder="可留空，导入学生时自动分配班级"
          style="width: 100%"
        >
          <el-option
            v-for="c in classOptions"
            :key="c.classId"
            :label="c.className"
            :value="c.classId"
          />
        </el-select>
      </el-form-item>
      <el-form-item v-if="isEdit" label="状态" prop="status">
        <el-radio-group v-model="form.status">
          <el-radio value="active">在职</el-radio>
          <el-radio value="inactive">停用</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item :label="isEdit ? '重置密码' : '初始密码'" prop="password">
        <el-input
          v-model="form.password"
          :placeholder="isEdit ? '留空则不修改密码' : '留空默认 123456'"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">
        {{ isEdit ? '保存' : '创建' }}
      </el-button>
    </template>
  </el-dialog>
</template>
