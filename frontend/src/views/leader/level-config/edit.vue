<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft } from '@element-plus/icons-vue'
import {
  getLevelConfigs,
  createLevelConfig,
  updateLevelConfig,
  getSectionConfigs,
} from '@/api/modules/course'
import RubricEditor from '@/components/RubricEditor/index.vue'
import { scoreOf } from '@/utils/excel'
import { useLoading } from '@/composables/useLoading'

const route = useRoute()
const router = useRouter()
const { loading, withLoading } = useLoading()

const isEdit = computed(() => !!route.params.id)
const editingId = computed(() => (route.params.id as string) || '')

const difficultyScore = computed(() => scoreOf(form.difficulty))

const form = reactive({
  title: '',
  label: '',
  category: '',
  type: 'choice' as QuestionType,
  difficulty: 'easy' as Difficulty,
  questionTitle: '',
  // choice
  optionA: '',
  optionB: '',
  optionC: '',
  optionD: '',
  correctAnswer: '',
  // true-false / code
  codeTemplate: '',
  /** 代码题评分要点，供批阅智能体逐项打分 */
  rubric: [] as RubricItem[],
  hints: '',
  enabled: true,
  /** 是否为隐藏关卡（对应 Level.type = challenge） */
  isHidden: false,
  /** 所属小节名；隐藏题必填，普通题可留空 */
  sectionTitle: '',
})

/** 已有小节，供下拉选择；也允许直接输入新小节名 */
const sectionOptions = ref<Section[]>([])

const difficultyOptions = [
  { label: '简单（10 分）', value: 'easy' as Difficulty },
  { label: '中等（20 分）', value: 'medium' as Difficulty },
  { label: '困难（30 分）', value: 'hard' as Difficulty },
]

async function fetchDetail() {
  await withLoading(async () => {
    // 小节列表：编辑时要回填当前归属，新建时供下拉选择
    try {
      const { data: secData } = await getSectionConfigs()
      sectionOptions.value = secData.data
    } catch {
      sectionOptions.value = []
    }

    if (!isEdit.value) return

    const { data } = await getLevelConfigs()
    const config = data.data.list.find((l) => l.id === editingId.value)
    if (config) {
      form.title = config.title
      form.label = config.label
      form.category = config.category
      form.type = config.question.type
      form.difficulty = config.difficulty
      form.questionTitle = config.question.title
      form.correctAnswer = config.question.correctAnswer ?? ''
      form.enabled = config.enabled
      form.hints = config.hints.join('；')
      // 隐藏题与所属小节
      form.isHidden = config.type === 'challenge'
      form.sectionTitle = config.sectionTitle ?? ''
      if (config.question.type === 'choice' && config.question.options) {
        form.optionA = config.question.options[0]?.label ?? ''
        form.optionB = config.question.options[1]?.label ?? ''
        form.optionC = config.question.options[2]?.label ?? ''
        form.optionD = config.question.options[3]?.label ?? ''
      }
      if (config.question.type === 'code') {
        form.codeTemplate = config.question.codeTemplate ?? ''
        form.rubric = (config.question.rubric ?? []).map((item) => ({ ...item }))
      }
    }
  })
}

function buildConfig(): LevelConfig | null {
  if (!form.title || !form.category || !form.questionTitle) {
    ElMessage.warning('请填写关卡名称、知识点、题干')
    return null
  }
  // 隐藏题必须指明所属小节，否则不知道在哪一节完成后解锁
  if (form.isHidden && !form.sectionTitle.trim()) {
    ElMessage.warning('隐藏关卡必须选择所属小节')
    return null
  }

  const hints = form.hints
    .split(/[；;]/)
    .map((h) => h.trim())
    .filter(Boolean)

  let question: Question
  if (form.type === 'choice') {
    if (!form.optionA || !form.optionB || !form.optionC || !form.optionD) {
      ElMessage.warning('选择题需填写 4 个选项')
      return null
    }
    if (!['A', 'B', 'C', 'D'].includes(form.correctAnswer)) {
      ElMessage.warning('请选择正确答案')
      return null
    }
    question = {
      type: 'choice',
      title: form.questionTitle,
      correctAnswer: form.correctAnswer,
      options: [
        { label: form.optionA, value: 'A' },
        { label: form.optionB, value: 'B' },
        { label: form.optionC, value: 'C' },
        { label: form.optionD, value: 'D' },
      ],
    }
  } else if (form.type === 'true-false') {
    if (!['true', 'false'].includes(form.correctAnswer)) {
      ElMessage.warning('请选择正确答案')
      return null
    }
    question = {
      type: 'true-false',
      title: form.questionTitle,
      correctAnswer: form.correctAnswer,
    }
  } else {
    // 评分要点允许留空（智能体走课程资料兜底），但填了就必须写全要点名
    const rubric = form.rubric.filter((item) => item.name.trim())
    if (rubric.length !== form.rubric.length) {
      ElMessage.warning('评分要点的名称不能为空')
      return null
    }
    question = {
      type: 'code',
      title: form.questionTitle,
      codeTemplate: form.codeTemplate,
      ...(rubric.length ? { rubric } : {}),
    }
  }

  const sectionTitle = form.sectionTitle.trim()

  return {
    id: editingId.value || '',
    title: form.title,
    label: form.label || `${form.category}题`,
    category: form.category,
    // 隐藏题落为 challenge，其 sectionKey / 小节归属由后端按 sectionTitle 绑定
    type: form.isHidden ? 'challenge' : 'basic',
    order: 0,
    status: 'locked',
    difficulty: form.difficulty,
    score: difficultyScore.value,
    hints,
    question,
    enabled: form.enabled,
    // 始终带上（可为空串）：清空下拉时要真的把小节归属移除，
    // 传 undefined 会被 JSON 丢弃，后端就当成「不调整」了
    sectionTitle,
  }
}

async function handleSave() {
  const config = buildConfig()
  if (!config) return

  await withLoading(async () => {
    if (isEdit.value) {
      await updateLevelConfig(editingId.value, config)
      ElMessage.success('保存成功')
    } else {
      await createLevelConfig(config)
      ElMessage.success('创建成功')
    }
    router.push({ name: 'LeaderLevelConfig' })
  })
}

function goBack() {
  router.push({ name: 'LeaderLevelConfig' })
}

onMounted(() => {
  fetchDetail()
})
</script>

<template>
  <div v-loading="loading" class="level-edit-page">
    <div class="level-edit-page__back">
      <el-button text :icon="ArrowLeft" @click="goBack">返回关卡配置</el-button>
    </div>

    <h2 class="level-edit-page__title">{{ isEdit ? '编辑关卡' : '新建关卡' }}</h2>

    <div class="level-edit-page__form common-card">
      <el-form label-width="90px" label-position="right">
        <el-form-item label="关卡名称" required>
          <el-input v-model="form.title" placeholder="如：数组访问" style="max-width: 360px" />
        </el-form-item>
        <el-form-item label="简短标签">
          <el-input
            v-model="form.label"
            placeholder="如：数组第一题（留空则自动生成）"
            style="max-width: 360px"
          />
        </el-form-item>
        <el-form-item label="知识点" required>
          <el-input
            v-model="form.category"
            placeholder="如：数组、链表、二叉树"
            style="max-width: 360px"
          />
        </el-form-item>
        <el-form-item label="是否为隐藏关卡">
          <el-switch v-model="form.isHidden" active-text="隐藏题" inactive-text="普通题" />
          <span class="level-edit-page__score-hint">
            隐藏题需先完成所属小节的全部普通题才会解锁
          </span>
        </el-form-item>
        <el-form-item label="所属小节" :required="form.isHidden">
          <el-select
            v-model="form.sectionTitle"
            filterable
            allow-create
            default-first-option
            clearable
            placeholder="选择或输入小节名（可直接输入新小节）"
            style="width: 360px"
          >
            <el-option
              v-for="sec in sectionOptions"
              :key="sec.id"
              :label="sec.title"
              :value="sec.title"
            />
          </el-select>
          <span class="level-edit-page__score-hint">
            {{ form.isHidden ? '隐藏题所属的小节' : '普通题归入的小节（可留空）' }}
          </span>
        </el-form-item>
        <el-form-item label="题型" required>
          <el-radio-group v-model="form.type">
            <el-radio-button value="choice">选择题</el-radio-button>
            <el-radio-button value="true-false">判断题</el-radio-button>
            <el-radio-button value="code">代码题</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="难度" required>
          <el-select v-model="form.difficulty" style="width: 200px">
            <el-option
              v-for="opt in difficultyOptions"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
          <span class="level-edit-page__score-hint">分值：{{ difficultyScore }} 分</span>
        </el-form-item>
        <el-form-item label="题干" required>
          <el-input
            v-model="form.questionTitle"
            type="textarea"
            :rows="2"
            placeholder="题目标题/要求"
          />
        </el-form-item>

        <!-- 选择题选项 -->
        <template v-if="form.type === 'choice'">
          <el-form-item label="选项 A" required>
            <el-input v-model="form.optionA" placeholder="选项 A 内容" style="max-width: 480px" />
          </el-form-item>
          <el-form-item label="选项 B" required>
            <el-input v-model="form.optionB" placeholder="选项 B 内容" style="max-width: 480px" />
          </el-form-item>
          <el-form-item label="选项 C" required>
            <el-input v-model="form.optionC" placeholder="选项 C 内容" style="max-width: 480px" />
          </el-form-item>
          <el-form-item label="选项 D" required>
            <el-input v-model="form.optionD" placeholder="选项 D 内容" style="max-width: 480px" />
          </el-form-item>
          <el-form-item label="正确答案" required>
            <el-radio-group v-model="form.correctAnswer">
              <el-radio-button value="A">A</el-radio-button>
              <el-radio-button value="B">B</el-radio-button>
              <el-radio-button value="C">C</el-radio-button>
              <el-radio-button value="D">D</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="选择题由系统按正确答案自动评分，无需教师批阅"
            class="level-edit-page__alert"
          />
        </template>

        <!-- 判断题 -->
        <template v-else-if="form.type === 'true-false'">
          <el-form-item label="正确答案" required>
            <el-radio-group v-model="form.correctAnswer">
              <el-radio-button value="true">正确</el-radio-button>
              <el-radio-button value="false">错误</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="判断题由系统自动评分，无需教师批阅。答案在导入或由系统配置时设定。"
            class="level-edit-page__alert"
          />
        </template>

        <!-- 代码题模板 -->
        <template v-else>
          <el-form-item label="代码模板">
            <el-input
              v-model="form.codeTemplate"
              type="textarea"
              :rows="6"
              placeholder="学生作答时的初始代码模板"
              class="level-edit-page__code-input"
            />
          </el-form-item>
          <el-form-item label="评分要点">
            <RubricEditor v-model="form.rubric" :max-score="difficultyScore" />
          </el-form-item>
          <el-alert
            type="warning"
            :closable="false"
            show-icon
            title="代码题先由批阅智能体逐项评分：证据充分且把握足够时自动定分，否则流转教师复核"
            class="level-edit-page__alert"
          />
        </template>

        <el-form-item label="提示">
          <el-input
            v-model="form.hints"
            type="textarea"
            :rows="2"
            placeholder="多个提示用分号（；）分隔"
          />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>

        <el-form-item>
          <el-button @click="goBack">取消</el-button>
          <el-button type="primary" @click="handleSave">{{ isEdit ? '保存' : '创建' }}</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.level-edit-page {
  padding: $spacing-md;
  max-width: 760px;
  margin: 0 auto;

  &__back {
    margin-bottom: $spacing-md;
  }

  &__title {
    font-size: 22px;
    font-weight: 700;
    color: $color-text-primary;
    margin: 0 0 $spacing-lg;
  }

  &__score-hint {
    margin-left: $spacing-md;
    font-size: 13px;
    color: $color-warning;
    font-weight: 600;
  }

  &__alert {
    margin: 0 0 $spacing-lg;
  }

  &__code-input {
    :deep(.el-textarea__inner) {
      font-family: $font-family-code;
      font-size: 13px;
    }
  }
}
</style>
