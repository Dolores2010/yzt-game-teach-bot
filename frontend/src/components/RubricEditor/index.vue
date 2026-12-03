<script setup lang="ts">
/**
 * 代码题评分要点录入。
 *
 * 组长在此按「要点名 + 满分」逐条列出评分依据，批阅智能体据此逐项打分。
 * 留空也能跑——智能体会退回到从课程资料检索兜底，但置信度会被封顶、
 * 不允许自动定分，因此填写与否直接决定这道题能否自动批阅。
 */
import { computed } from 'vue'

const props = defineProps<{
  /** 评分要点列表 */
  modelValue: RubricItem[]
  /** 本题总满分，用于校验各要点分值之和 */
  maxScore: number
}>()

const emit = defineEmits<{
  'update:modelValue': [value: RubricItem[]]
}>()

/** 各要点分值之和，与总满分不符时给出提示 */
const total = computed(() => props.modelValue.reduce((sum, item) => sum + (item.maxScore || 0), 0))

function update(next: RubricItem[]) {
  emit('update:modelValue', next)
}

function addItem() {
  update([...props.modelValue, { name: '', maxScore: 0 }])
}

function removeItem(index: number) {
  update(props.modelValue.filter((_, i) => i !== index))
}

function setName(index: number, name: string) {
  update(props.modelValue.map((item, i) => (i === index ? { ...item, name } : item)))
}

function setScore(index: number, maxScore: number) {
  update(props.modelValue.map((item, i) => (i === index ? { ...item, maxScore } : item)))
}
</script>

<template>
  <div class="rubric-editor">
    <div v-for="(item, index) in modelValue" :key="index" class="rubric-editor__row">
      <el-input
        :model-value="item.name"
        placeholder="如：正确实现插入逻辑"
        class="rubric-editor__name"
        @update:model-value="setName(index, $event)"
      />
      <el-input-number
        :model-value="item.maxScore"
        :min="0"
        :max="maxScore"
        :step="1"
        controls-position="right"
        class="rubric-editor__score"
        @update:model-value="setScore(index, Number($event ?? 0))"
      />
      <el-button text type="danger" size="small" @click="removeItem(index)">删除</el-button>
    </div>

    <div class="rubric-editor__footer">
      <el-button text type="primary" size="small" @click="addItem">+ 添加评分要点</el-button>
      <span
        v-if="modelValue.length"
        class="rubric-editor__total"
        :class="{
          'rubric-editor__total--mismatch': total !== maxScore,
        }"
      >
        合计 {{ total }} / {{ maxScore }} 分
      </span>
      <span v-else class="rubric-editor__empty">
        留空则由批阅智能体从课程资料检索兜底，但不会自动定分
      </span>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.rubric-editor {
  width: 100%;

  &__row {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    margin-bottom: $spacing-sm;
  }

  &__name {
    flex: 1;
    max-width: 380px;
  }

  &__score {
    width: 120px;
  }

  &__footer {
    display: flex;
    align-items: center;
    gap: $spacing-md;
  }

  &__total {
    font-size: 13px;
    color: $color-text-secondary;

    &--mismatch {
      color: $color-warning;
      font-weight: 600;
    }
  }

  &__empty {
    font-size: 12px;
    color: $color-text-placeholder;
  }
}
</style>
