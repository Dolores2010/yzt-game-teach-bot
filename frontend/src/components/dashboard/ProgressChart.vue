<script setup lang="ts">
import * as echarts from 'echarts'
import type { TooltipComponentFormatterCallbackParams } from 'echarts'
import { ref, onMounted, watch, onBeforeUnmount } from 'vue'

const props = defineProps<{
  data: ClassProgress[]
}>()

const chartRef = ref<HTMLDivElement>()
let chartInstance: echarts.ECharts | null = null

function renderChart() {
  if (!chartRef.value) return

  if (!chartInstance) {
    chartInstance = echarts.init(chartRef.value)
  }

  const classNames = props.data.map((item) => item.className)
  const progressValues = props.data.map((item) => Math.round(item.averageProgress * 100))

  chartInstance.setOption({
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: TooltipComponentFormatterCallbackParams) => {
        const item = Array.isArray(params) ? params[0] : params
        return `${item.name}<br/>平均进度: ${String(item.value)}%`
      },
    },
    grid: {
      left: '3%',
      right: '4%',
      bottom: '3%',
      top: '12%',
      containLabel: true,
    },
    xAxis: {
      type: 'category' as const,
      data: classNames,
      axisLabel: {
        color: '#909399',
      },
      axisTick: { alignWithLabel: true },
    },
    yAxis: {
      type: 'value' as const,
      name: '平均进度 (%)',
      max: 100,
      axisLabel: {
        color: '#909399',
        formatter: '{value}%',
      },
    },
    series: [
      {
        name: '平均进度',
        type: 'bar' as const,
        barWidth: '40%',
        data: progressValues,
        itemStyle: {
          color: '#409EFF',
          borderRadius: [4, 4, 0, 0],
        },
      },
    ],
  })
}

function handleResize() {
  chartInstance?.resize()
}

onMounted(() => {
  renderChart()
  window.addEventListener('resize', handleResize)
})

watch(
  () => props.data,
  () => {
    renderChart()
  },
  { deep: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  chartInstance?.dispose()
  chartInstance = null
})
</script>

<template>
  <div class="progress-chart">
    <div ref="chartRef" class="progress-chart__canvas" />
  </div>
</template>

<style lang="scss" scoped>
.progress-chart {
  @include card-style;

  &__canvas {
    width: 100%;
    height: 320px;
  }
}
</style>
