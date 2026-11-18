<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ChartPanel from '@/components/ChartPanel.vue'
import { getSkillMarket, getWeightHistory, type RoleWeights, type WeightedSkill, type SkillMarket, type WeightHistory } from '@/api/skillWeights'
import { marketChart, publishedChart, percentLabel, rawLabel } from './charts'

const props = defineProps<{ snapshot: RoleWeights; skill: WeightedSkill }>()
const market = ref<SkillMarket | null>(null)
const history = ref<WeightHistory | null>(null)
const marketError = ref('')
const historyError = ref('')
const retry = ref(0)
const activePeriod = ref('')
const tab = ref<'market' | 'history'>('market')
const userTab = ref(false)
function selectTab(value: 'market' | 'history') {
  tab.value = value
  userTab.value = true
}
const marketPoints = computed(() => market.value?.points ?? [])
const measured = computed(() => marketPoints.value.filter(point => point.rate !== null))
const selectedPoint = computed(() => marketPoints.value.find(point => point.period === activePeriod.value))
const selectedIndex = computed(() => marketPoints.value.findIndex(point => point.period === activePeriod.value))
const points = computed(() => [...(history.value?.points ?? [])].sort((a, b) => a.version - b.version))
const lastChange = computed(() => {
  for (let i = points.value.length - 1; i > 0; i--) {
    if (points.value[i].weight !== points.value[i - 1].weight) return points.value[i]
  }
  return null
})
function displayDate(value?: string | null) {
  if (!value) return ''
  if (value.length <= 10) return value
  const d = new Date(value)
  return Number.isNaN(d.valueOf()) ? value : d.toLocaleString('zh-CN', {hour12: false})
}
function selectPeriod(item: unknown) {
  if (typeof item !== 'object' || !item || !('dataIndex' in item) || typeof item.dataIndex !== 'number') return
  const point = marketPoints.value[item.dataIndex]
  if (point) activePeriod.value = point.period
}
function safeURL(raw?: string | null) {
  if (!raw) return undefined
  try {
    const url = new URL(raw)
    return ['http:', 'https:'].includes(url.protocol) ? url.href : undefined
  } catch {
    return undefined
  }
}
watch(() => [props.snapshot.role_id, props.skill.skill_id, props.snapshot.graph_id, retry.value] as const, ([role, skill], _, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  tab.value = 'market'
  userTab.value = false
  market.value = null
  history.value = null
  historyError.value = ''
  marketError.value = ''
  activePeriod.value = ''
  void getWeightHistory(role, skill).then(data => {
    if (!current) return
    history.value = data
    if (!userTab.value && lastChange.value) tab.value = 'history'
  }).catch(error => {
    if (current) historyError.value = error instanceof Error ? error.message : '权重历史读取失败'
  })
  void getSkillMarket(role, skill).then(data => {
    if (!current) return
    market.value = data
    activePeriod.value = data.points.filter(point => point.rate !== null).at(-1)?.period ?? ''
  }).catch(error => { if (current) marketError.value = error instanceof Error ? error.message : '市场趋势读取失败' })
}, { immediate: true })
</script>

<template>
  <section
    class="trend"
    data-testid="skill-weight-trend"
    :aria-label="snapshot.role_name + ' ' + skill.name"
  >
    <h3>{{ snapshot.role_name }} · {{ skill.name }}</h3>
    <div class="headline">
      <span>正式权重 <strong>{{ rawLabel(skill.weight) }}</strong></span>
      <span>岗位内占比 <strong>{{ percentLabel(skill.share) }}</strong></span>
      <span>发布版本 <strong>v{{ snapshot.version }}</strong></span>
    </div>
    <div
      class="tabset"
      role="group"
      aria-label="趋势类型"
    >
      <button
        type="button"
        :aria-pressed="tab === 'market'"
        @click="selectTab('market')"
      >
        市场需求
      </button>
      <button
        type="button"
        data-testid="show-weight-history"
        :aria-pressed="tab === 'history'"
        @click="selectTab('history')"
      >
        正式权重历史
      </button>
    </div>
    <template v-if="tab === 'market'">
      <div
        v-if="marketError"
        role="alert"
      >
        {{ marketError }} <button
          type="button"
          @click="retry++"
        >
          重试
        </button>
      </div>
      <p
        v-else-if="!market"
        role="status"
      >
        正在读取季度观测…
      </p>
      <p
        v-else-if="!measured.length"
        data-testid="market-empty"
      >
        {{ market.status === 'unmapped_role' ? '该岗位尚未关联可核实的市场岗位。' : market.status === 'unmapped_skill' ? '暂无可核实的该技能观测映射。' : '暂无可计算的季度招聘样本。' }}
      </p>
      <template v-else>
        <ChartPanel
          :option="marketChart(marketPoints)"
          title="招聘加权提及率"
          :height="183"
          @chart-click="selectPeriod"
        />
        <label class="quarter-choice">查看季度样本
          <select
            v-model="activePeriod"
            data-testid="market-period"
          >
            <option
              v-for="p in marketPoints"
              :key="p.period"
              :value="p.period"
            >{{ p.period }}</option>
          </select>
        </label>
        <div
          v-if="selectedPoint"
          class="detail"
          data-testid="market-evidence"
        >
          <strong>{{ percentLabel(selectedPoint.rate) }}</strong> · {{ selectedPoint.sample_count }} 条可观测招聘 · {{ selectedPoint.company_count }} 家企业
          <p v-if="selectedPoint.rate !== null">
            其中 {{ selectedPoint.mentions }} 条提及本技能<span v-if="!selectedPoint.sufficient">，该季样本较少</span>。
          </p>
          <p v-else>
            当季没有可计算的观测。
          </p>
          <p v-if="selectedPoint.observation_only_count">
            {{ selectedPoint.observation_only_count }} 条按历史观测日期计入季度。
          </p>
          <details
            v-if="selectedPoint.evidence_ids.length || selectedPoint.evidences?.length"
            :key="selectedIndex"
          >
            <summary>招聘证据</summary>
            <article
              v-for="ev in selectedPoint.evidences"
              :key="ev.id"
            >
              <a
                v-if="safeURL(ev.source_url)"
                :href="safeURL(ev.source_url)"
                target="_blank"
                rel="noopener noreferrer"
              >{{ ev.company || ev.id }} · 招聘原文</a>
              <strong v-else>{{ ev.company || ev.id }}</strong>
              <p>{{ ev.excerpt }}</p>
            </article>
            <p v-if="!selectedPoint.evidences?.length">
              {{ selectedPoint.evidence_ids.join('、') }}
            </p>
          </details>
        </div>
      </template>
    </template>
    <template v-else>
      <div
        v-if="historyError"
        role="alert"
      >
        {{ historyError }} <button
          type="button"
          @click="retry++"
        >
          重试
        </button>
      </div>
      <p
        v-else-if="!history"
        role="status"
      >
        正在读取已发布记录…
      </p>
      <p v-else-if="!points.length">
        暂无可核实的已发布记录。
      </p>
      <template v-else>
        <ChartPanel
          v-if="points.length > 1"
          title="各发布版本的正式权重"
          :option="publishedChart(points)"
          :height="180"
        />
        <p v-else>
          仅有一个已发布观测点。
        </p>
        <p v-if="lastChange">
          最近权重变更 · {{ displayDate(lastChange.published_at || lastChange.effective_from) || '发布日期未留存' }}
        </p>
        <ol class="history-list">
          <li
            v-for="p in points.slice().reverse()"
            :key="p.graph_id"
          >
            <strong>v{{ p.version }} · 权重 {{ rawLabel(p.weight) }}</strong> · 占比 {{ percentLabel(p.share) }}
            <p>{{ p.published_at ? '发布于 ' + displayDate(p.published_at) : p.effective_from ? '生效于 ' + displayDate(p.effective_from) : '历史发布日期未留存' }}</p>
            <p v-if="p.reason">
              {{ p.reason }}
            </p>
            <small v-if="p.evidence_ids.length">证据 {{ p.evidence_ids.join('、') }}</small>
          </li>
        </ol>
      </template>
    </template>
  </section>
</template>

<style scoped>
.trend { min-width: 0; display: grid; gap: 12px; color: var(--color-text, #172b4d); }
.trend h3,.trend p { margin: 0; }
.headline,.tabset { display:flex; flex-wrap:wrap; gap:8px 14px; align-items:center; }
.headline { font-size: 13px; color:#55677c; } .headline strong {color:#1f3760;}
.tabset button,.quarter-choice select {min-height: 34px; border:1px solid #cad7e4; background:white; color:#38526f; border-radius:6px; padding:5px 10px;}
button,summary,select {cursor:pointer;} .tabset button[aria-pressed="true"] {border-color:#006cff; color:#005bcf; background:#eef6ff;}
.quarter-choice {display:flex; gap:10px; align-items:center; flex-wrap:wrap;}
.detail,.history-list {background:#f5f8fc; padding:12px; border-radius:8px; font-size:13px; overflow-wrap:anywhere;}
.detail p,.history-list p,.detail details {margin-top:5px;} .history-list {padding-left:30px; margin:0;} .history-list li+li,.detail article {margin-top:10px;}
.trend :deep(.panel) {padding: 8px;min-width:0;} .trend :deep(.panel-title) {font-size:14px;}
</style>
