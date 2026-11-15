<script setup lang="ts">
import type { Metric } from '@/types/domain'

defineProps<{ metric: Metric }>()
</script>

<template>
  <div class="metric-card panel" :data-testid="`metric-${metric.label}`">
    <span class="metric-label">{{ metric.label }}</span>
    <strong :class="metric.tone ?? 'primary'">{{ metric.value }}{{ metric.unit ?? '' }}</strong>
    <small v-if="metric.trend">{{ metric.trend }}</small>
  </div>
</template>

<style scoped>
.metric-card { min-height: 104px; display: flex; flex-direction: column; justify-content: space-between; }
.metric-label { color: #52647b; font-size: 13px; font-weight: 650; letter-spacing: .01em; }
strong { font-size: 30px; font-weight: 780; line-height: 1; text-shadow: 0 4px 14px rgba(0, 108, 255, .12); }
small { color: #71839c; font-weight: 550; }
</style>
