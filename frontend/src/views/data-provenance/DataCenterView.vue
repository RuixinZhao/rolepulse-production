<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, shallowRef } from 'vue'
import { Collection, OfficeBuilding, Share } from '@element-plus/icons-vue'
import { useMock } from '@/api/client'
import { getDataLibraryOverview } from '@/api/dataProvenance'
import DataState from '@/components/DataState.vue'
import { useAsync } from '@/composables/useAsync'
import type { DataLibraryOverview } from '@/types/dataProvenance'
import { companyChartLimit, copy, jdLibraryCopy, overviewCopy as text } from './copy'

const JdLibraryPanel = defineAsyncComponent(() => import('./JdLibraryPanel.vue'))
const showLibrary = ref(false)
const overview = shallowRef<DataLibraryOverview>()
const { status, run } = useAsync()
const jd = computed(() => overview.value?.jd)
const graphs = computed(() => overview.value?.graphs)
const state = computed(() => {
  if (status.value === 'idle') return 'loading'
  if (status.value !== 'success') return status.value
  if (!jd.value && !graphs.value) return 'error'
  if (jd.value?.total === 0 && graphs.value?.version_count === 0) return 'empty'
  return 'success'
})

const number = new Intl.NumberFormat('zh-CN')
const percent = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 1 })
const companyPercent = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 2 })
const sourceColors = ['#14957e', '#d88236', '#7655d4', '#4381da', '#d6698b', '#7d8da1']
const companyColors = ['#14957e', '#7655d4', '#df8a35', '#4381da', '#d6698b', '#689143', '#28a0b6', '#a569b6']
const format = (value?: number) => value === undefined ? text.missing : number.format(value)
const coverage = computed(() => [
  { key: 'companies', label: text.companies, value: jd.value?.company_count, icon: OfficeBuilding },
  { key: 'graphs', label: text.roles, value: graphs.value?.role_count, icon: Share },
  { key: 'versions', label: text.versions, value: graphs.value?.version_count, icon: Collection },
])
const sourceMix = computed(() => {
  const layers = (jd.value?.source_layers ?? []).filter((item) => item.count > 0)
  const total = layers.reduce((sum, item) => sum + item.count, 0)
  return {
    total,
    rows: layers.map((item, index) => ({
      ...item,
      name: text.sourceLayers[item.layer] ?? item.layer,
      share: item.count / total,
      color: sourceColors[index % sourceColors.length],
    })),
  }
})
const sourceStatsMissing = computed(() => Boolean(jd.value?.total && !sourceMix.value.total))
const companyStatsMissing = computed(() => Boolean(jd.value?.company_count
  && jd.value.companies?.length !== jd.value.company_count))
const companyMix = computed(() => {
  const companies = jd.value?.companies?.slice(0, companyChartLimit) ?? []
  const total = companies.reduce((sum, item) => sum + item.count, 0)
  if (!total || companyStatsMissing.value) return { total, slices: [], ringFill: undefined }

  let counted = 0
  const slices = companies.map((item, index) => {
    const start = (counted / total * 100).toFixed(5)
    const color = companyColors[index % companyColors.length]
    counted += item.count
    return {
      ...item,
      color,
      share: item.count / total,
      segment: `${color} ${start}% ${(counted / total * 100).toFixed(5)}%`,
    }
  })
  const ringFill = slices.length > 1
    ? `conic-gradient(${slices.map((slice) => slice.segment).join(', ')})`
    : slices[0].color
  return { total, slices, ringFill }
})

async function load() {
  overview.value = await run(getDataLibraryOverview)
}

onMounted(load)
</script>

<template>
  <div
    class="page-grid"
    data-testid="data-center"
  >
    <header
      class="panel overview-hero"
      data-testid="data-center-overview-hero"
    >
      <svg
        v-if="state === 'success'"
        class="hero-orbits"
        viewBox="0 0 520 270"
        fill="none"
        aria-hidden="true"
      >
        <g stroke="currentColor">
          <ellipse
            cx="282"
            cy="137"
            rx="218"
            ry="86"
            transform="rotate(-19 282 137)"
          />
          <ellipse
            cx="282"
            cy="137"
            rx="192"
            ry="72"
            transform="rotate(22 282 137)"
          />
          <ellipse
            cx="282"
            cy="137"
            rx="131"
            ry="131"
            stroke-dasharray="3 7"
          />
          <circle
            cx="131"
            cy="176"
            r="14"
          />
          <circle
            cx="410"
            cy="67"
            r="17"
          />
        </g>
        <circle
          cx="131"
          cy="176"
          r="5"
          fill="#15997f"
        />
        <circle
          cx="410"
          cy="67"
          r="6"
          fill="#8865eb"
        />
        <circle
          cx="445"
          cy="180"
          r="4"
          fill="#d98239"
        />
        <circle
          cx="180"
          cy="63"
          r="4"
          fill="#568aef"
        />
      </svg>

      <div class="hero-main">
        <div>
          <div class="heading-label">
            <h2>{{ text.title }}</h2>
            <el-tag
              v-if="useMock"
              type="warning"
            >
              {{ copy.sample }}
            </el-tag>
          </div>
          <dl
            v-if="state === 'success'"
            class="hero-count"
          >
            <dt>{{ text.jdTotal }}</dt>
            <dd data-testid="data-center-metric-jd">
              {{ format(jd?.total) }}
            </dd>
          </dl>
        </div>
        <div class="hero-controls">
          <slot name="navigation" />
          <div class="hero-actions">
            <el-button
              v-if="state === 'success' && (!jd || !graphs || sourceStatsMissing || companyStatsMissing)"
              data-testid="data-center-retry"
              @click="load"
            >
              {{ text.retry }}
            </el-button>
            <el-button
              :aria-expanded="showLibrary"
              data-testid="data-center-open-jds"
              @click="showLibrary = !showLibrary"
            >
              {{ showLibrary ? jdLibraryCopy.close : jdLibraryCopy.open }}
            </el-button>
          </div>
        </div>
      </div>

      <template v-if="state === 'success'">
        <dl class="coverage">
          <div
            v-for="item in coverage"
            :key="item.key"
            class="coverage-item"
          >
            <dt>
              <el-icon
                class="coverage-icon"
                aria-hidden="true"
              >
                <component :is="item.icon" />
              </el-icon>
              <span>{{ item.label }}</span>
            </dt>
            <dd :data-testid="`data-center-metric-${item.key}`">
              {{ format(item.value) }}
            </dd>
          </div>
        </dl>
      </template>
    </header>

    <JdLibraryPanel
      v-if="showLibrary"
      @updated="load"
    />

    <DataState
      :status="state"
      :empty-text="text.empty"
      :error-text="text.unavailable"
      retryable
      @retry="load"
    >
      <div class="overview-charts">
        <section
          class="panel source-panel"
          aria-labelledby="data-center-source-heading"
          data-testid="data-center-source-chart"
        >
          <div class="panel-header">
            <h2
              id="data-center-source-heading"
              class="panel-title"
            >
              {{ text.sourceChart }}
            </h2>
            <span class="chart-caption">{{ text.sourceGrouping }}</span>
          </div>
          <ul
            v-if="sourceMix.total"
            class="source-bars"
          >
            <li
              v-for="row in sourceMix.rows"
              :key="row.layer"
              data-testid="data-center-source-category"
            >
              <div class="source-bar-label">
                <strong>{{ row.name }}</strong>
                <span class="source-bar-stats">
                  <strong>{{ format(row.count) }}</strong>
                  <span>{{ percent.format(row.share) }}</span>
                </span>
              </div>
              <div
                class="source-bar-track"
                aria-hidden="true"
              >
                <span
                  class="source-bar-fill"
                  :style="{ width: `${row.share * 100}%`, '--bar-color': row.color }"
                />
              </div>
            </li>
          </ul>
          <p
            v-else
            class="chart-message"
          >
            {{ !jd ? text.jdUnavailable : sourceStatsMissing ? text.sourceStatsMissing : text.noSources }}
          </p>
        </section>

        <section
          class="panel company-panel"
          aria-labelledby="data-center-company-heading"
          data-testid="data-center-company-chart"
        >
          <div class="panel-header">
            <h2
              id="data-center-company-heading"
              class="panel-title"
            >
              {{ text.companyChart }}
            </h2>
            <span class="chart-caption">{{ text.companyLegend }}</span>
          </div>
          <div
            v-if="companyMix.slices.length"
            class="company-breakdown"
          >
            <div
              class="company-ring"
              :style="{ background: companyMix.ringFill }"
              data-testid="data-center-company-ring"
            >
              <div class="company-ring-center">
                <strong>{{ format(companyMix.total) }}</strong>
                <span>{{ text.companyChartTotal }}</span>
              </div>
            </div>
            <ul
              class="company-legend"
              tabindex="0"
              :aria-label="text.companyLegend"
              data-testid="data-center-company-legend"
            >
              <li
                v-for="slice in companyMix.slices"
                :key="slice.name"
                data-testid="data-center-company-category"
              >
                <span
                  class="company-swatch"
                  :style="{ backgroundColor: slice.color }"
                  aria-hidden="true"
                />
                <span class="company-name">{{ slice.name }}</span>
                <span class="company-stats">
                  <strong>{{ format(slice.count) }}</strong>
                  <span>{{ companyPercent.format(slice.share) }}</span>
                </span>
              </li>
            </ul>
          </div>
          <p
            v-else
            class="chart-message"
          >
            {{ !jd ? text.jdUnavailable : companyStatsMissing ? text.companyStatsMissing : text.noCompanies }}
          </p>
        </section>
      </div>
    </DataState>
  </div>
</template>

<style scoped>
.overview-hero {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  padding: clamp(16px, 2.5vw, 34px);
  background:
    radial-gradient(ellipse at 80% 28%, #eadfff 0%, transparent 54%),
    radial-gradient(ellipse at 92% 100%, #ffead6 0%, transparent 42%),
    linear-gradient(118deg, #f5fffa 8%, #e9f7f3 55%, #f5effc);
  border-color: #dde8e6;
}
.hero-main {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, max-content);
  align-items: center;
  gap: 18px 24px;
}
.heading-label, .hero-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.heading-label h2 { margin: 0; font-size: clamp(17px, 2vw, 23px); color: #254971; }
.hero-controls { display: grid; justify-items: end; gap: 10px; min-width: 0; }
.hero-actions { justify-content: flex-end; }
.hero-actions .el-button {
  margin: 0;
  border-color: rgba(108, 94, 164, .18);
  color: #354d75;
  background: rgba(255, 255, 255, .53);
}
.hero-actions .el-button:hover { border-color: #87acf0; background: #f5f8ff; color: #164fac; }
.hero-orbits {
  position: absolute;
  z-index: -1;
  top: 10px;
  right: 0;
  width: min(55%, 540px);
  height: calc(100% - 30px);
  color: #8b77c8;
  opacity: .42;
  pointer-events: none;
}
.hero-count { margin: 16px 0 0; }
.hero-count dt { color: #365e8e; font-weight: 700; }
.hero-count dd {
  margin: 2px 0 0;
  color: #09705e;
  font-size: clamp(38px, 6.8vw, 90px);
  line-height: 1.05;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  letter-spacing: -.055em;
}
.coverage {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 22px 0 0;
}
.coverage-item {
  position: relative;
  display: grid;
  gap: 2px;
  min-width: 0;
  padding: 10px 12px 10px 55px;
  border: 1px solid #d8ede2;
  border-radius: 8px;
  background: #f0faf4;
}
.coverage-item:nth-child(2) { background: #f6f0ff; border-color: #eadff8; }
.coverage-item:nth-child(3) { background: #fff5e8; border-color: #f2e4d0; }
.coverage-icon {
  position: absolute;
  inset-inline-start: 12px;
  top: 50%;
  transform: translateY(-50%);
  padding: 7px;
  width: auto;
  height: auto;
  border-radius: 7px;
  color: #138068;
  background: #def4e7;
}
.coverage-item:nth-child(2) .coverage-icon { color: #6246b0; background: #ede9fe; }
.coverage-item:nth-child(3) .coverage-icon { color: #95511c; background: #fde8cf; }
.coverage-item dt { color: #526988; font-size: 13px; }
.coverage-item dd { margin: 0; color: #203d65; font-size: clamp(17px, 2vw, 25px); font-weight: 750; }
.overview-charts { display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: 16px; }
.overview-charts > * { min-width: 0; }
.overview-charts .panel-header { flex-direction: row; align-items: center; flex-wrap: wrap; }
.overview-charts .panel-title { font-size: 16px; }
.source-panel { border-top: 3px solid #52b8a1; }
.company-panel { border-top: 3px solid #a991e2; }
.chart-caption, .chart-message { color: var(--color-text-secondary); }
.chart-caption { font-size: 13px; }
.chart-message { display: grid; min-height: 250px; place-items: center; margin: 14px 0 0; text-align: center; }
.source-bars {
  display: grid;
  align-content: center;
  gap: 21px;
  min-height: 250px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.source-bar-label, .source-bar-stats { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.source-bar-label { flex-wrap: wrap; margin-bottom: 8px; }
.source-bar-stats { gap: 14px; }
.source-bar-stats > span, .company-stats > span { color: #526988; }
.source-bar-track { height: 13px; border-radius: 8px; background: #f0f0f6; overflow: hidden; }
.source-bar-fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--bar-color);
  background: linear-gradient(90deg, var(--bar-color), color-mix(in srgb, var(--bar-color), white 25%));
}
.company-breakdown {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 205px), 1fr));
  align-items: center;
  min-height: 250px;
  gap: 16px;
}
.company-ring {
  display: grid;
  place-items: center;
  justify-self: center;
  width: min(100%, 220px);
  aspect-ratio: 1;
  border-radius: 50%;
}
.company-ring-center {
  display: grid;
  place-content: center;
  width: 71%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: #fff;
  text-align: center;
  color: #526988;
  font-size: 13px;
}
.company-ring-center strong { color: #203d65; font-size: 29px; font-weight: 800; line-height: 1.1; }
.company-legend {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 118px), 1fr));
  align-content: start;
  gap: 6px;
  max-height: 284px;
  overflow-y: auto;
  overscroll-behavior-y: contain;
  scrollbar-gutter: stable;
  margin: 0;
  padding: 0 4px 0 0;
  list-style: none;
}
.company-legend li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 3px 8px;
  padding: 6px 8px;
  border-radius: 7px;
  background: #f7f5fa;
}
.company-swatch { width: 9px; height: 9px; border-radius: 50%; }
.company-name { font-weight: 650; overflow-wrap: anywhere; }
.company-stats { grid-column: 2; display: flex; justify-content: space-between; gap: 6px; color: #203d65; }
@media (max-width: 940px) {
  .overview-charts { grid-template-columns: minmax(0, 1fr); }
  .source-bars { min-height: 0; padding: 6px 0; }
}
@media (max-width: 760px) {
  .hero-main { grid-template-columns: minmax(0, 1fr); }
  .hero-controls { justify-items: stretch; }
  .hero-actions { justify-content: flex-start; }
}
@media (max-width: 580px) {
  .hero-orbits { width: 64%; opacity: .3; }
  .coverage { gap: 6px; }
  .coverage-item { padding: 6px 7px; }
  .coverage-icon { display: none; }
  .coverage-item dt { font-size: 12px; }
}
</style>
