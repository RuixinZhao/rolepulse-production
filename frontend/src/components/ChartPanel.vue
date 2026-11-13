<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, toRaw, watch } from 'vue'
import type { EChartsOption } from 'echarts'
import { init, type ECharts } from '@/lib/echarts'

const props = defineProps<{
  title: string
  option: EChartsOption
  height?: number
}>()

const emit = defineEmits<{ chartClick: [parameters: unknown] }>()

const chartRef = ref<HTMLDivElement>()
let chart: ECharts | undefined
let resizeObserver: ResizeObserver | undefined

function plainOption<T>(value: T): T {
  const raw = toRaw(value)
  if (Array.isArray(raw)) return raw.map((item) => plainOption(item)) as T
  if (raw && typeof raw === 'object') {
    return Object.fromEntries(
      Object.entries(raw).map(([key, item]) => [key, plainOption(item)]),
    ) as T
  }
  return raw
}

const render = () => {
  if (!chartRef.value) return
  if (!chart) {
    chart = init(chartRef.value)
    chart.on('click', (parameters) => emit('chartClick', parameters))
  }
  // ECharts data providers require plain arrays/objects. Vue computed options
  // are proxies, which ECharts 5 may reject as an invalid data provider.
  chart.setOption(plainOption(props.option), true)
}

onMounted(() => {
  render()
  if (typeof ResizeObserver !== 'undefined' && chartRef.value) {
    resizeObserver = new ResizeObserver(() => chart?.resize())
    resizeObserver.observe(chartRef.value)
  } else {
    window.addEventListener('resize', render)
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  window.removeEventListener('resize', render)
  chart?.off('click')
  chart?.dispose()
})

watch(() => props.option, render, { deep: true })
</script>

<template>
  <section class="panel">
    <div class="panel-header">
      <h2 class="panel-title">{{ title }}</h2>
      <slot name="action" />
    </div>
    <div ref="chartRef" class="chart" :style="{ height: `${height ?? 280}px` }" data-testid="chart-panel" />
  </section>
</template>

<style scoped>
.chart { width: 100%; }
</style>
