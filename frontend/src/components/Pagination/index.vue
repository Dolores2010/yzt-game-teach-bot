<template>
  <div class="pagination-wrapper">
    <el-pagination
      :current-page="page"
      :page-size="pageSize"
      :total="total"
      layout="prev, pager, next, sizes"
      :page-sizes="[10, 20, 50]"
      background
      @current-change="(val: number) => emit('update:page', val)"
      @size-change="(val: number) => emit('update:pageSize', val)"
    />
  </div>
</template>

<script setup lang="ts">
defineProps<{
  total: number
  page: number
  pageSize: number
}>()

const emit = defineEmits<{
  'update:page': [value: number]
  'update:pageSize': [value: number]
}>()
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.pagination-wrapper {
  display: flex;
  justify-content: center;
  padding: $spacing-md 0;

  :deep(.el-pagination) {
    .el-pager li.is-active {
      background-color: $color-primary;
    }
  }
}
</style>
