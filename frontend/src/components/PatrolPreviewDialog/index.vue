<script setup lang="ts">
/**
 * 巡检异常预览弹窗：只读展示「仅预览异常」的扫描结果，不落库。
 */
import { computed } from 'vue'

const props = defineProps<{
  modelValue: boolean
  preview: PatrolPreview | null
}>()

const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})
</script>

<template>
  <el-dialog v-model="visible" title="异常预览（未写入任何数据）" width="860px">
    <p v-if="preview?.notice" class="patrol-preview__note">{{ preview.notice }}</p>
    <p class="patrol-preview__note">
      扫描 {{ preview?.stats.classes ?? 0 }} 个班级 / {{ preview?.stats.students ?? 0 }} 名学生 /
      {{ preview?.stats.levels ?? 0 }} 个基础关卡，共 {{ preview?.findings.length ?? 0 }} 处异常
      <template v-if="preview?.stats.source === 'legacy'">
        （本学期暂无尝试事件，按关卡完成时间估算）
      </template>
    </p>
    <el-empty
      v-if="!preview?.findings.length"
      description="未发现需要干预的异常"
      :image-size="70"
    />
    <el-table v-else :data="preview?.findings ?? []" size="small" border>
      <el-table-column label="严重度" width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="row.severity === 'danger' ? 'danger' : 'warning'">
            {{ row.severity === 'danger' ? '危险' : '关注' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="className" label="班级" min-width="90" />
      <el-table-column prop="levelTitle" label="关卡" min-width="110" show-overflow-tooltip />
      <el-table-column prop="title" label="异常" min-width="240" show-overflow-tooltip />
      <el-table-column prop="detail" label="说明" min-width="260" show-overflow-tooltip />
    </el-table>
  </el-dialog>
</template>

<style lang="scss" scoped>
.patrol-preview {
  &__note {
    margin: 0 0 $spacing-sm;
    font-size: 13px;
    color: $color-text-secondary;
  }
}
</style>
