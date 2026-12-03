<script setup lang="ts">
import { onMounted, computed } from 'vue'
import { User, School, TrendCharts, Warning } from '@element-plus/icons-vue'
import StatCard from '@/components/dashboard/StatCard.vue'
import ProgressChart from '@/components/dashboard/ProgressChart.vue'
import RiskAlert from '@/components/dashboard/RiskAlert.vue'
import SubmitRateCard from '@/components/dashboard/SubmitRateCard.vue'
import { useDashboardStore } from '@/stores/dashboard'
import { useLoading } from '@/composables/useLoading'

const dashboardStore = useDashboardStore()
const { loading, withLoading } = useLoading()

const classCount = computed(() => dashboardStore.classProgress.length)
const totalStudents = computed(() =>
  dashboardStore.classProgress.reduce((sum, c) => sum + c.totalStudents, 0),
)
const averageProgress = computed(() => {
  if (dashboardStore.classProgress.length === 0) return '0%'
  const avg =
    dashboardStore.classProgress.reduce((sum, c) => sum + c.averageProgress, 0) /
    dashboardStore.classProgress.length
  return `${Math.round(avg * 100)}%`
})
const riskCount = computed(() => dashboardStore.riskStudents.length)

onMounted(async () => {
  await withLoading(() => dashboardStore.fetchOverview())
})
</script>

<template>
  <div v-loading="loading" class="teacher-dashboard">
    <h2 class="teacher-dashboard__title">学情看板</h2>

    <!-- Top row: stat cards -->
    <div class="teacher-dashboard__stats">
      <StatCard title="班级总数" :value="classCount" :icon="School" color="#409EFF" />
      <StatCard title="学生总数" :value="totalStudents" :icon="User" color="#67C23A" />
      <StatCard title="平均进度" :value="averageProgress" :icon="TrendCharts" color="#E6A23C" />
      <StatCard title="预警学生数" :value="riskCount" :icon="Warning" color="#F56C6C" />
    </div>

    <!-- Middle: progress chart -->
    <div class="teacher-dashboard__chart">
      <h3 class="teacher-dashboard__section-title">班级进度概览</h3>
      <ProgressChart :data="dashboardStore.classProgress" />
    </div>

    <!-- Bottom: risk alerts + submit rates -->
    <div class="teacher-dashboard__bottom">
      <div class="teacher-dashboard__bottom-left">
        <h3 class="teacher-dashboard__section-title">预警学生</h3>
        <RiskAlert :students="dashboardStore.riskStudents" />
      </div>
      <div class="teacher-dashboard__bottom-right">
        <h3 class="teacher-dashboard__section-title">作业提交率</h3>
        <SubmitRateCard :stats="dashboardStore.submitStats" />
      </div>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.teacher-dashboard {
  padding: $spacing-md;

  &__title {
    font-size: 22px;
    font-weight: 700;
    color: $color-text-primary;
    margin: 0 0 $spacing-lg;
  }

  &__section-title {
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
    margin: 0 0 $spacing-md;
  }

  &__stats {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: $spacing-md;
    margin-bottom: $spacing-lg;

    @media (max-width: 1024px) {
      grid-template-columns: repeat(2, 1fr);
    }
  }

  &__chart {
    margin-bottom: $spacing-lg;
  }

  &__bottom {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: $spacing-lg;

    @media (max-width: 1024px) {
      grid-template-columns: 1fr;
    }
  }

  &__bottom-left,
  &__bottom-right {
    min-width: 0;
  }
}
</style>
