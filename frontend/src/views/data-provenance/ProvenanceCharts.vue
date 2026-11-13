<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ProvenanceSource } from '@/types/dataProvenance'
import { copy } from './copy'

const props = defineProps<{ sources: ProvenanceSource[] }>()
const activeSource = ref<string>()
const colors = [
  '#006cff', '#008d96', '#7357ff', '#da8312', '#188652', '#cb4e78',
  '#006aa1', '#8f54a5', '#af5e35', '#528021', '#6672c9', '#8495ad',
]
const number = new Intl.NumberFormat('zh-CN')
const percent = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 1 })

const validSources = computed(() => props.sources
  .filter((source) => source.valid_count > 0)
  .sort((a, b) => b.valid_count - a.valid_count || a.source_name.localeCompare(b.source_name, 'zh-CN')))
const total = computed(() => validSources.value.reduce((sum, source) => sum + source.valid_count, 0))
const slices = computed(() => {
  let start = 0
  return validSources.value.map((source, index) => {
    const share = source.valid_count / total.value
    const slice = { name: source.source_name, count: source.valid_count, share, start, color: colors[index % colors.length] }
    start += share
    return slice
  })
})
</script>

<template>
  <section data-testid="provenance-source-chart">
    <h3>{{ copy.sourceChart }}</h3>
    <p
      v-if="!slices.length"
      class="empty"
      data-testid="provenance-source-chart-empty"
    >
      {{ sources.length ? copy.noValidSources : copy.sourceEmpty }}
    </p>
    <div
      v-else
      class="distribution"
    >
      <div class="donut">
        <svg
          viewBox="0 0 200 200"
          aria-hidden="true"
          data-testid="provenance-source-donut"
        >
          <g transform="rotate(-90 100 100)">
            <circle
              v-for="slice in slices"
              :key="slice.name"
              cx="100"
              cy="100"
              r="79"
              pathLength="100"
              fill="none"
              stroke-width="30"
              :stroke="slice.color"
              :stroke-dasharray="`${slice.share * 100} 100`"
              :stroke-dashoffset="-slice.start * 100"
              :opacity="activeSource && activeSource !== slice.name ? 0.28 : 1"
              @pointerenter="activeSource = slice.name"
              @pointerleave="activeSource = undefined"
            >
              <title>{{ slice.name }} · {{ number.format(slice.count) }} {{ copy.count }} · {{ percent.format(slice.share) }}</title>
            </circle>
          </g>
        </svg>
        <div
          class="donut-total"
          data-testid="provenance-source-total"
        >
          <strong>{{ number.format(total) }}</strong>
          <span>{{ copy.valid }}</span>
        </div>
      </div>
      <ul class="legend">
        <li
          v-for="slice in slices"
          :key="slice.name"
          :class="{ active: activeSource === slice.name }"
          data-testid="provenance-source-legend-item"
          @pointerenter="activeSource = slice.name"
          @pointerleave="activeSource = undefined"
        >
          <span
            class="swatch"
            :style="{ backgroundColor: slice.color }"
            aria-hidden="true"
          />
          <span class="source-name">{{ slice.name }}</span>
          <span class="source-value">
            <strong>{{ number.format(slice.count) }} {{ copy.count }}</strong>
            <span>{{ percent.format(slice.share) }}</span>
          </span>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
h3 { margin: 0; font-size: 16px; }
.empty { margin: 12px 0 0; color: var(--color-text-secondary); }
.distribution {
  display: grid;
  grid-template-columns: minmax(0, 220px) minmax(0, 1fr);
  align-items: start;
  gap: 16px 24px;
  margin-top: 14px;
}
.donut { display: grid; place-items: center; width: 100%; max-width: 220px; margin: 0 auto; }
.donut svg, .donut-total { grid-area: 1 / 1; }
.donut svg { display: block; width: 100%; }
.donut-total { display: grid; gap: 4px; text-align: center; pointer-events: none; }
.donut-total strong { font-size: 28px; line-height: 1; }
.donut-total span, .source-value span { color: var(--color-text-secondary); }
.legend {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 225px), 1fr));
  gap: 6px 12px;
  list-style: none;
  margin: 0;
  padding: 0;
}
.legend li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  padding: 7px 9px;
  border-radius: 6px;
  background: #f4f7fb;
}
.legend li.active { background: #e6efff; }
.swatch { width: 9px; height: 9px; border-radius: 50%; }
.source-name { overflow-wrap: anywhere; }
.source-value { display: flex; align-items: baseline; gap: 8px; font-size: 13px; font-variant-numeric: tabular-nums; }
.source-value span { min-width: 42px; text-align: right; }
@media (max-width: 680px) {
  .distribution { grid-template-columns: minmax(0, 1fr); }
}
</style>
