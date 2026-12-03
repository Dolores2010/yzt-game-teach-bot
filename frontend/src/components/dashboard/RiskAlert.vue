<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  students: StudentRisk[]
}>()

const riskLevelMap: Record<string, { type: 'danger' | 'warning' | 'info'; label: string }> = {
  high: { type: 'danger', label: '高风险' },
  medium: { type: 'warning', label: '中风险' },
  low: { type: 'info', label: '低风险' },
}

const sortedStudents = computed(() => {
  const order: Record<string, number> = { high: 0, medium: 1, low: 2 }
  return [...props.students].sort((a, b) => (order[a.riskLevel] ?? 3) - (order[b.riskLevel] ?? 3))
})
</script>

<template>
  <div class="risk-alert">
    <div v-if="sortedStudents.length === 0" class="risk-alert__empty">
      <el-empty description="暂无预警学生" :image-size="64" />
    </div>
    <div v-else class="risk-alert__list">
      <div v-for="student in sortedStudents" :key="student.studentId" class="risk-alert__item">
        <div class="risk-alert__item-left">
          <span class="risk-alert__name">{{ student.realName }}</span>
          <el-tag
            :type="riskLevelMap[student.riskLevel]?.type ?? 'info'"
            size="small"
            class="risk-alert__tag"
          >
            {{ riskLevelMap[student.riskLevel]?.label ?? student.riskLevel }}
          </el-tag>
        </div>
        <div class="risk-alert__reason">{{ student.reason }}</div>
      </div>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.risk-alert {
  @include card-style;

  &__empty {
    padding: $spacing-lg 0;
  }

  &__list {
    display: flex;
    flex-direction: column;
    gap: $spacing-sm;
    max-height: 320px;
    overflow-y: auto;
  }

  &__item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: $spacing-sm $spacing-md;
    border-radius: $radius-sm;
    background: $color-bg-page;
    gap: $spacing-md;

    &:hover {
      background: color.adjust($color-bg-page, $lightness: -2%);
    }
  }

  &__item-left {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    flex-shrink: 0;
  }

  &__name {
    font-size: 14px;
    font-weight: 500;
    color: $color-text-primary;
  }

  &__tag {
    flex-shrink: 0;
  }

  &__reason {
    font-size: 13px;
    color: $color-text-secondary;
    @include text-ellipsis(1);
  }
}
</style>
