<script setup lang="ts">
/**
 * 相似学生关系图：以力导向图展示查重结果中学生间的相似链路。
 * 节点=学生（大小按相似关联数），连线=一对相似记录（颜色按风险、粗细按综合相似度），
 * 力导向自动聚簇 → 直观呈现"抄袭团伙"；点选节点高亮其相邻链路。
 */
import * as echarts from 'echarts'
import type { TooltipComponentFormatterCallbackParams } from 'echarts'
import { ref, onMounted, watch, onBeforeUnmount } from 'vue'

const props = defineProps<{
  records: PlagiarismRecord[]
}>()

const emit = defineEmits<{
  'select-student': [payload: { id: string; name: string }]
}>()

// 与设计令牌一致的图表配色（ECharts 配置需 JS 值，沿用项目图表组件既有做法）
const RISK_COLOR: Record<string, string> = {
  high: '#F56C6C',
  medium: '#E6A23C',
  low: '#67C23A',
}

const chartRef = ref<HTMLDivElement>()
let chartInstance: echarts.ECharts | null = null

interface GraphNode {
  id: string
  name: string
  value: number
}
interface GraphLink {
  source: string
  target: string
  value: number
  sourceName: string
  targetName: string
  lineStyle: { color: string; width: number }
}

function buildGraph(): { nodes: GraphNode[]; links: GraphLink[] } {
  const nodeMap = new Map<string, GraphNode>()
  const links: GraphLink[] = []

  for (const r of props.records) {
    const aId = r.student_a_id || r.student_a_name
    const bId = r.student_b_id || r.student_b_name
    if (!aId || !bId) continue

    if (!nodeMap.has(aId)) nodeMap.set(aId, { id: aId, name: r.student_a_name || aId, value: 0 })
    if (!nodeMap.has(bId)) nodeMap.set(bId, { id: bId, name: r.student_b_name || bId, value: 0 })
    nodeMap.get(aId)!.value += 1
    nodeMap.get(bId)!.value += 1

    links.push({
      source: aId,
      target: bId,
      value: r.combined_similarity,
      sourceName: r.student_a_name || aId,
      targetName: r.student_b_name || bId,
      lineStyle: {
        color: RISK_COLOR[r.risk_level] ?? '#C0C4CC',
        width: 0.4 + r.combined_similarity * 2,
      },
    })
  }

  return { nodes: [...nodeMap.values()], links }
}

function nodeSize(degree: number): number {
  // sqrt 缩放：高度数不再恒顶格，避免节点圆圈过大互相遮挡
  return Math.round(8 + Math.sqrt(degree) * 4)
}

function renderChart() {
  if (!chartRef.value) return
  if (!chartInstance) {
    chartInstance = echarts.init(chartRef.value)
    chartInstance.on('click', (params) => {
      const p = params as unknown as { dataType?: string; data: { id?: string; name?: string } }
      if (p.dataType === 'node' && p.data.id) {
        emit('select-student', { id: p.data.id, name: p.data.name || p.data.id })
      }
    })
  }

  const { nodes, links } = buildGraph()
  // 节点数越多，斥力越大、边越长，让整图铺开、连线可辨
  const repulsion = Math.max(300, nodes.length * 14)

  chartInstance.setOption(
    {
      tooltip: {
        formatter: (params: TooltipComponentFormatterCallbackParams) => {
          const p = (Array.isArray(params) ? params[0] : params) as unknown as {
            dataType?: string
            data: { name?: string; value?: number; sourceName?: string; targetName?: string }
          }
          if (p.dataType === 'edge') {
            return `${p.data.sourceName} ↔ ${p.data.targetName}<br/>综合相似度: ${(
              (p.data.value ?? 0) * 100
            ).toFixed(1)}%`
          }
          return `${p.data.name}<br/>相似关联: ${p.data.value ?? 0} 人`
        },
      },
      series: [
        {
          type: 'graph' as const,
          layout: 'force' as const,
          roam: true,
          draggable: true,
          // 标签默认隐藏，仅悬停/选中时显示，避免 30+ 节点标签互相压盖
          label: {
            show: false,
            position: 'right' as const,
            color: '#303133',
            fontSize: 11,
          },
          emphasis: {
            focus: 'adjacency' as const,
            label: { show: true },
            lineStyle: { width: 4 },
          },
          force: {
            repulsion,
            edgeLength: [80, 220],
            gravity: 0.05,
            friction: 0.2,
          },
          itemStyle: {
            color: '#409EFF',
            borderColor: '#fff',
            borderWidth: 1,
          },
          lineStyle: { opacity: 0.32, curveness: 0.12 },
          data: nodes.map((n) => ({ ...n, symbolSize: nodeSize(n.value) })),
          links,
        },
      ],
    },
    true,
  )
}

/** 导出当前关系图为 PNG（供父组件"导出"按钮调用） */
function exportPng(fileName: string): void {
  if (!chartInstance) return
  const url = chartInstance.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: '#fff' })
  const a = document.createElement('a')
  a.href = url
  a.download = fileName
  a.click()
}

/** 高亮指定学生节点及其相邻链路 */
function highlight(id: string): void {
  if (!chartInstance) return
  chartInstance.dispatchAction({ type: 'downplay', seriesIndex: 0 })
  chartInstance.dispatchAction({ type: 'highlight', seriesIndex: 0, name: id })
}

defineExpose({ exportPng, highlight })

function handleResize() {
  chartInstance?.resize()
}

onMounted(() => {
  renderChart()
  window.addEventListener('resize', handleResize)
})

watch(
  () => props.records,
  () => renderChart(),
  { deep: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  chartInstance?.dispose()
  chartInstance = null
})
</script>

<template>
  <div class="similarity-graph">
    <div class="similarity-graph__legend">
      <span class="similarity-graph__legend-item">
        <i class="similarity-graph__dot similarity-graph__dot--high" />高风险
      </span>
      <span class="similarity-graph__legend-item">
        <i class="similarity-graph__dot similarity-graph__dot--medium" />中风险
      </span>
      <span class="similarity-graph__legend-item">
        <i class="similarity-graph__dot similarity-graph__dot--low" />低风险
      </span>
      <span class="similarity-graph__legend-hint"
        >连线越粗相似度越高 · 可拖拽/缩放 · 点节点高亮链路</span
      >
    </div>
    <div ref="chartRef" class="similarity-graph__canvas" />
  </div>
</template>

<style lang="scss" scoped>
.similarity-graph {
  width: 100%;

  &__legend {
    display: flex;
    align-items: center;
    gap: $spacing-md;
    margin-bottom: $spacing-sm;
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__legend-item {
    display: inline-flex;
    align-items: center;
    gap: $spacing-xs;
  }

  &__dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;

    &--high {
      background: $color-danger;
    }

    &--medium {
      background: $color-warning;
    }

    &--low {
      background: $color-success;
    }
  }

  &__legend-hint {
    margin-left: auto;
    color: $color-text-placeholder;
  }

  &__canvas {
    width: 100%;
    height: 520px;
    border: 1px solid $color-border;
    border-radius: $radius-md;
  }
}
</style>
