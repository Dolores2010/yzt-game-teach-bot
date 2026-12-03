<script setup lang="ts">
import { formatDate } from '@/utils/format'

defineProps<{
  stats: SubmitStat[]
}>()
</script>

<template>
  <div class="submit-rate-card">
    <el-table :data="stats" stripe style="width: 100%" max-height="320">
      <el-table-column
        prop="assignmentTitle"
        label="作业名称"
        min-width="140"
        show-overflow-tooltip
      />
      <el-table-column label="提交率" min-width="180">
        <template #default="{ row }">
          <div class="submit-rate-card__progress">
            <el-progress
              :percentage="Math.round(row.submitRate * 100)"
              :stroke-width="14"
              :format="(val: number) => `${val}%`"
            />
          </div>
        </template>
      </el-table-column>
      <el-table-column label="截止时间" min-width="160">
        <template #default="{ row }">
          <span class="submit-rate-card__deadline">{{ formatDate(row.deadline) }}</span>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style lang="scss" scoped>
.submit-rate-card {
  @include card-style;

  &__progress {
    width: 100%;
  }

  &__deadline {
    font-size: 13px;
    color: $color-text-secondary;
  }
}
</style>
