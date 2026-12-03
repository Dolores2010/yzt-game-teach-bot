<template>
  <div class="code-editor">
    <div class="code-editor__toolbar">
      <span class="code-editor__label">代码编辑器</span>
      <el-button text size="small" @click="handleCopy">
        <el-icon><DocumentCopy /></el-icon>
        复制
      </el-button>
    </div>
    <div class="code-editor__body">
      <div class="code-editor__lines" ref="linesRef">
        <div v-for="n in lineCount" :key="n" class="code-editor__line-number">
          {{ n }}
        </div>
      </div>
      <textarea
        ref="textareaRef"
        class="code-editor__textarea"
        :value="modelValue"
        :readonly="readonly"
        spellcheck="false"
        @input="handleInput"
        @scroll="syncScroll"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import { DocumentCopy } from '@element-plus/icons-vue'

const props = withDefaults(
  defineProps<{
    modelValue: string
    readonly?: boolean
  }>(),
  {
    readonly: false,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
}>()

const textareaRef = ref<HTMLTextAreaElement>()
const linesRef = ref<HTMLDivElement>()

const lineCount = computed(() => {
  const lines = props.modelValue.split('\n').length
  return Math.max(lines, 1)
})

function handleInput(event: Event) {
  const target = event.target as HTMLTextAreaElement
  emit('update:modelValue', target.value)
}

function syncScroll() {
  if (textareaRef.value && linesRef.value) {
    linesRef.value.scrollTop = textareaRef.value.scrollTop
  }
}

async function handleCopy() {
  try {
    await navigator.clipboard.writeText(props.modelValue)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.error('复制失败')
  }
}

watch(
  () => props.modelValue,
  () => {
    nextTick(() => syncScroll())
  },
)
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.code-editor {
  border-radius: $radius-md;
  overflow: hidden;
  border: 1px solid #333;
  background: #1e1e1e;

  &__toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: $spacing-xs $spacing-sm;
    background: #2d2d2d;
    border-bottom: 1px solid #3e3e3e;
  }

  &__label {
    font-size: 12px;
    color: #999;
    font-family: $font-family-code;
  }

  &__body {
    display: flex;
    height: 400px;
    overflow: hidden;
  }

  &__lines {
    width: 48px;
    flex-shrink: 0;
    padding: $spacing-md $spacing-sm;
    background: #252526;
    overflow: hidden;
    user-select: none;
  }

  &__line-number {
    font-family: $font-family-code;
    font-size: 13px;
    line-height: 1.6;
    color: #858585;
    text-align: right;
  }

  &__textarea {
    flex: 1;
    padding: $spacing-md;
    background: #1e1e1e;
    color: #d4d4d4;
    border: none;
    outline: none;
    resize: none;
    font-family: $font-family-code;
    font-size: 13px;
    line-height: 1.6;
    tab-size: 2;
    overflow: auto;

    &::selection {
      background: rgba(#409eff, 0.3);
    }

    &:read-only {
      cursor: default;
      opacity: 0.9;
    }
  }
}
</style>
