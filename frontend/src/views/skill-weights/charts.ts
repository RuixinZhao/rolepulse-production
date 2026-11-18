import type { EChartsOption } from 'echarts'
import type { MarketPoint, WeightPoint } from '@/api/skillWeights'

export const percentLabel = (value: number | null) => value === null ? '—' : (value * 100).toFixed(2) + '%'
export const rawLabel = (value: number | null) => value === null ? '—' : String(Number(value.toFixed(4)))
const chartBase: EChartsOption = {
  animation: false,
  grid: { top: 14, bottom: 12, left: 4, right: 16, containLabel: true },
  tooltip: { trigger: 'axis', renderMode: 'richText', confine: true, triggerOn: 'mousemove|click' },
}
export function marketChart(points: MarketPoint[]): EChartsOption {
  const solid = points.map(p => p.sufficient && p.rate !== null ? +(p.rate * 100).toFixed(2) : null)
  return {
    ...chartBase,
    xAxis: { type: 'category', data: points.map(p => p.period), boundaryGap: true },
    yAxis: { type: 'value', min: 0, max: 100, axisLabel: {formatter: '{value}%'} },
    series: [
      { name: '加权提及率（%）', type: 'line', smooth: 0.2, smoothMonotone: 'x', connectNulls: false,
        symbol: 'circle', symbolSize: 8, showSymbol: true, itemStyle: {color: '#006cff'}, data: solid },
      { name: '小样本（%）', type: 'scatter', symbolSize: 7, itemStyle: {color: '#a1adbf'},
        data: points.map(p => !p.sufficient && p.rate !== null ? +(p.rate * 100).toFixed(2) : null) },
    ],
  }
}
export function publishedChart(points: WeightPoint[]): EChartsOption {
  return {
    ...chartBase,
    xAxis: { type: 'category', data: points.map(p => 'v' + p.version) },
    yAxis: { type: 'value', min: 0, max: 1 },
    series: [{ name: '正式权重', type: 'line', step: 'end', connectNulls: false,
      symbol: 'circle', symbolSize: 8, itemStyle: {color: '#167c70'}, data: points.map(p => p.weight) }],
  }
}
