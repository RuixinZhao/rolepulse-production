<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { EChartsOption } from 'echarts'
import ChartPanel from '@/components/ChartPanel.vue'
import DataState from '@/components/DataState.vue'
import EvidenceDrawer from '@/components/EvidenceDrawer.vue'
import MetricCard from '@/components/MetricCard.vue'
import SpotlightCard from '@/components/react-bits/SpotlightCard.vue'
import { getDashboardSummary } from '@/api/dashboard'
import { useAsync } from '@/composables/useAsync'
import type { EmergingRole, Evidence, Metric, TaskItem, TrendPoint } from '@/types/domain'

const { status, errorText, run } = useAsync()
const metrics = ref<Metric[]>([])
const roles = ref<EmergingRole[]>([])
const evidences = ref<Evidence[]>([])
const tasks = ref<TaskItem[]>([])
const trends = ref<TrendPoint[]>([])
const drawerVisible = ref(false)
const selectedRoleId = ref<string>('')

const selectedRole = computed<EmergingRole | null>(() => {
  if (!selectedRoleId.value) return null
  return roles.value.find((role) => role.id === selectedRoleId.value) ?? null
})

const selectedRoleIndex = computed(() => {
  if (!selectedRoleId.value) return -1
  return roles.value.findIndex((role) => role.id === selectedRoleId.value)
})

function formatPercent(value: number | null | undefined): string {
  return `${Math.round((value ?? 0) * 100)}%`
}

function stageLabel(stage: EmergingRole['stage']): string {
  const labels: Record<string, string> = {
    seed: '种子期',
    emerging: '涌现期',
    scaling: '扩张期',
    mature: '成熟期',
  }
  return labels[stage ?? ''] ?? '阶段未定'
}

function stageTone(stage: EmergingRole['stage']): 'success' | 'warning' | 'info' | 'primary' {
  if (stage === 'emerging') return 'warning'
  if (stage === 'scaling') return 'success'
  if (stage === 'mature') return 'info'
  if (stage === 'seed') return 'primary'
  return 'info'
}

const trendOption = computed<EChartsOption>(() => ({
  backgroundColor: 'transparent',
  tooltip: { trigger: 'axis', backgroundColor: '#fff', borderColor: '#dbe9ff', textStyle: { color: '#172b4d' } },
  grid: { left: 42, right: 18, top: 28, bottom: 30 },
  xAxis: { type: 'category', data: trends.value.map((item) => item.date), axisLabel: { color: '#667085' }, axisLine: { lineStyle: { color: '#d8e0eb' } } },
  yAxis: { type: 'value', axisLabel: { color: '#667085' }, splitLine: { lineStyle: { color: 'rgba(16,24,40,.08)' } } },
  series: [{
    type: 'line',
    smooth: true,
    symbol: 'circle',
    symbolSize: 7,
    data: trends.value.map((item) => item.value),
    areaStyle: { color: 'rgba(0,108,255,.08)' },
    lineStyle: { color: '#006cff', width: 3 },
    itemStyle: { color: '#006cff', borderColor: '#fff', borderWidth: 2 },
  }],
}))

async function loadDashboard() {
  const data = await run(getDashboardSummary)
  if (!data) return
  metrics.value = data.metrics
  roles.value = data.emergingRoles
  evidences.value = data.evidences
  tasks.value = data.tasks
  trends.value = data.trends
  if (data.emergingRoles.length && !selectedRoleId.value) {
    selectedRoleId.value = data.emergingRoles[0].id
  }
}

onMounted(loadDashboard)
</script>

<template>
  <DataState :status="status" :error-text="errorText" retryable @retry="loadDashboard">
    <div class="page-grid">
      <SpotlightCard class="dashboard-hero" spotlight-color="#00b9ef" data-testid="dashboard-hero">
        <div>
          <span class="eyebrow">TALENT INTELLIGENCE COCKPIT</span>
          <h2>岗位变化正在发生，证据链已同步</h2>
          <p>简历解析支持科大讯飞星火大模型，当前由 DeepSeek 提取技能与项目证据。</p>
          <div class="hero-signals">
            <span><i class="online-dot" />跨源数据正常</span>
            <span>证据可追溯</span>
            <span>模型结论需审核</span>
          </div>
        </div>
        <div class="hero-score">
          <strong>94.8%</strong>
          <span>平均证据可信度</span>
        </div>
      </SpotlightCard>
      <div class="metric-row">
        <MetricCard v-for="metric in metrics" :key="metric.label" :metric="metric" />
      </div>
      <div class="page-grid grid-2">
        <ChartPanel title="新岗位涌现趋势" :option="trendOption" />
        <section class="panel emerging-panel" data-testid="dashboard-emerging-panel">
          <div class="panel-header">
            <div>
              <h2 class="panel-title">最近发现的新岗位</h2>
              <p class="panel-sub">从下拉框中选择一个岗位查看完整指标与证据</p>
            </div>
            <el-button type="primary" text :disabled="!selectedRole" @click="drawerVisible = true">查看证据</el-button>
          </div>
          <div class="emerging-selector">
            <span class="selector-label">候选岗位</span>
            <el-select
              v-model="selectedRoleId"
              placeholder="请选择候选岗位"
              class="role-select"
              data-testid="dashboard-role-select"
              filterable
            >
              <el-option
                v-for="(role, index) in roles"
                :key="role.id"
                :value="role.id"
                :label="role.name"
              >
                <div class="role-option">
                  <strong>{{ role.name }}</strong>
                  <span>{{ formatPercent(role.confidence) }} 置信度 · 第 {{ index + 1 }} 位</span>
                </div>
              </el-option>
            </el-select>
            <span class="selector-counter">共 {{ roles.length }} 个候选岗位 · 当前查看第 {{ selectedRoleIndex + 1 || 0 }} 个</span>
          </div>
          <div v-if="selectedRole" class="emerging-detail" data-testid="dashboard-role-detail">
            <header class="detail-header">
              <div>
                <h3>{{ selectedRole.name }}</h3>
                <p class="muted">
                  <span>首次观察 {{ selectedRole.first_seen_at || '暂无有效日期' }}</span>
                  <span v-if="selectedRole.last_observed_at">最近观察 {{ selectedRole.last_observed_at }}</span>
                </p>
              </div>
              <el-tag :type="stageTone(selectedRole.stage)" effect="dark">
                {{ stageLabel(selectedRole.stage) }}
              </el-tag>
            </header>
            <div class="detail-metrics">
              <div class="metric-block">
                <span>涌现指数</span>
                <strong>{{ selectedRole.emergence_index ?? '—' }}</strong>
                <small>越高代表近期增长越快</small>
              </div>
              <div class="metric-block">
                <span>置信度</span>
                <strong>{{ formatPercent(selectedRole.confidence) }}</strong>
                <small>多源证据交叉验证结果</small>
              </div>
              <div class="metric-block">
                <span>已披露企业</span>
                <strong>{{ selectedRole.company_count }}</strong>
                <small>覆盖广度</small>
              </div>
              <div class="metric-block">
                <span>招聘来源</span>
                <strong>{{ selectedRole.source_count }}</strong>
                <small>JD 渠道数</small>
              </div>
              <div class="metric-block">
                <span>有效 JD</span>
                <strong>{{ selectedRole.effective_jd_count }}</strong>
                <small>通过日期与去重校验</small>
              </div>
            </div>
            <div v-if="selectedRole.recruitment_summary" class="recruitment-block">
              <div>
                <span>证据范围</span>
                <strong>{{ selectedRole.recruitment_summary.scope_label }}</strong>
              </div>
              <div>
                <span>平均匹配度</span>
                <strong>{{ formatPercent(selectedRole.recruitment_summary.average_match_score) }}</strong>
              </div>
              <div>
                <span>口径内 JD</span>
                <strong>{{ selectedRole.recruitment_summary.jd_count }} 条</strong>
              </div>
            </div>
            <div v-if="selectedRole.recruitment_summary?.evidence_gap" class="detail-warning">
              <el-alert :title="selectedRole.recruitment_summary.evidence_gap" type="warning" :closable="false" show-icon />
            </div>
          </div>
          <el-empty v-else description="请从下拉框选择候选岗位以查看详细数据" :image-size="60" />
          <details class="role-list-collapsed" data-testid="dashboard-role-list">
            <summary>展开候选岗位列表（共 {{ roles.length }} 个）</summary>
            <ul>
              <li v-for="(role, index) in roles" :key="role.id" :class="{ active: role.id === selectedRoleId }">
                <button type="button" @click="selectedRoleId = role.id">
                  <span class="rank">{{ index + 1 }}</span>
                  <strong>{{ role.name }}</strong>
                  <span class="confidence">{{ formatPercent(role.confidence) }}</span>
                </button>
              </li>
            </ul>
          </details>
        </section>
      </div>
      <div class="page-grid grid-2">
        <section class="panel">
          <h2 class="panel-title">任务状态</h2>
          <el-timeline>
            <el-timeline-item v-for="task in tasks" :key="task.id" :timestamp="task.created_at">
              <span>{{ task.name }}</span>
              <el-progress :percentage="task.progress" :status="task.status === 'failed' ? 'exception' : task.status === 'success' ? 'success' : undefined" />
            </el-timeline-item>
          </el-timeline>
        </section>
        <section class="panel">
          <h2 class="panel-title">评测指标</h2>
          <div class="page-grid grid-4">
            <MetricCard :metric="{ label: 'JD 解析', value: '92.1%', tone: 'success' }" />
            <MetricCard :metric="{ label: '简历解析', value: '91.3%', tone: 'success' }" />
            <MetricCard :metric="{ label: '匹配准确', value: '90.4%', tone: 'primary' }" />
            <MetricCard :metric="{ label: '覆盖率', value: '68%', tone: 'warning' }" />
          </div>
        </section>
      </div>
      <EvidenceDrawer v-model="drawerVisible" :evidences="evidences" />
    </div>
  </DataState>
</template>

<style scoped>
.dashboard-hero {
  position: relative;
  min-height: 220px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 32px;
  overflow: hidden;
  padding: 32px 36px;
  border: 1px solid rgba(103, 150, 255, .18);
  border-radius: 10px;
  background:
    radial-gradient(circle at 88% 55%, rgba(0, 185, 239, .18), transparent 18%),
    radial-gradient(circle at 72% 10%, rgba(115, 87, 255, .15), transparent 28%),
    linear-gradient(118deg, #ffffff 0%, #f2f7ff 54%, #eaf0ff 100%);
  box-shadow: 0 16px 46px rgba(60, 91, 150, .09);
}

.dashboard-hero::after {
  content: "";
  position: absolute;
  right: 82px;
  top: -90px;
  width: 260px;
  height: 260px;
  border: 1px dashed rgba(0, 108, 255, .22);
  border-radius: 50%;
}

.dashboard-hero h2 { margin: 10px 0 10px; color: #102a4d; font-size: 30px; font-weight: 780; line-height: 1.25; }
.dashboard-hero p { max-width: 720px; margin: 0; color: #52647b; line-height: 1.8; }
.hero-signals { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
.hero-signals span { padding: 7px 10px; border: 1px solid rgba(0, 108, 255, .14); border-radius: 4px; background: rgba(255, 255, 255, .74); color: #536781; font-size: 12px; }
.hero-score { position: relative; z-index: 1; min-width: 190px; text-align: right; }
.hero-score strong { display: block; color: #075fe1; font-size: 40px; font-weight: 780; text-shadow: 0 6px 16px rgba(7, 95, 225, .14); }
.hero-score span { color: #788ba7; font-size: 12px; letter-spacing: .08em; }

.emerging-panel { display: flex; flex-direction: column; gap: 14px; }
.panel-sub { margin: 4px 0 0; color: var(--color-text-secondary); font-size: 12px; }
.emerging-selector {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid rgba(0, 108, 255, .18);
  border-radius: 10px;
  background: linear-gradient(115deg, rgba(0, 108, 255, .04), rgba(115, 87, 255, .04));
}
.selector-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-primary);
  letter-spacing: .04em;
}
.role-select { width: 100%; }
.role-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.role-option strong { color: #172b4d; font-weight: 600; }
.role-option span { color: var(--color-text-secondary); font-size: 12px; }
.selector-counter {
  white-space: nowrap;
  color: var(--color-text-secondary);
  font-size: 12px;
}

.emerging-detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: rgba(255, 255, 255, .82);
}
.detail-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.detail-header h3 { margin: 0; color: #172b4d; font-size: 18px; }
.detail-header .muted { display: flex; gap: 10px; flex-wrap: wrap; }
.detail-header .muted span { color: var(--color-text-secondary); font-size: 12px; }
.detail-metrics {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}
.metric-block {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 9px;
  background: rgba(0, 108, 255, .04);
}
.metric-block span {
  font-size: 11px;
  color: var(--color-text-secondary);
  letter-spacing: .04em;
}
.metric-block strong {
  color: var(--color-primary);
  font-size: 22px;
  line-height: 1.2;
}
.metric-block small { color: var(--color-text-secondary); font-size: 11px; }

.recruitment-block {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid rgba(36, 179, 126, .28);
  border-radius: 9px;
  background: rgba(36, 179, 126, .05);
}
.recruitment-block > div { display: flex; flex-direction: column; gap: 4px; }
.recruitment-block span { font-size: 12px; color: var(--color-text-secondary); }
.recruitment-block strong { color: var(--color-success); font-size: 14px; }

.detail-warning :deep(.el-alert) { padding: 8px 12px; }

.role-list-collapsed {
  border-top: 1px dashed var(--color-border);
  padding-top: 8px;
}
.role-list-collapsed summary {
  cursor: pointer;
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 600;
  padding: 6px 0;
  list-style: none;
}
.role-list-collapsed summary::-webkit-details-marker { display: none; }
.role-list-collapsed summary::before { content: '▸ '; transition: transform .15s ease; }
.role-list-collapsed[open] summary::before { content: '▾ '; }
.role-list-collapsed ul {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.role-list-collapsed button {
  display: grid;
  grid-template-columns: 24px 1fr auto;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--color-border);
  border-radius: 7px;
  background: #fff;
  cursor: pointer;
  text-align: left;
  transition: border-color .15s ease, background .15s ease;
}
.role-list-collapsed button:hover { border-color: var(--color-primary); background: rgba(0, 108, 255, .04); }
.role-list-collapsed li.active button { border-color: var(--color-primary); background: rgba(0, 108, 255, .08); }
.role-list-collapsed .rank { color: var(--color-text-secondary); font-size: 12px; font-weight: 600; }
.role-list-collapsed strong { color: #172b4d; font-size: 13px; }
.role-list-collapsed .confidence { color: var(--color-primary); font-size: 12px; font-weight: 600; }

@media (max-width: 900px) {
  .dashboard-hero { min-height: 0; padding: 24px; }
  .dashboard-hero h2 { font-size: 24px; }
  .hero-score { display: none; }
  .emerging-selector { grid-template-columns: 1fr; }
  .selector-counter { white-space: normal; }
  .detail-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .recruitment-block { grid-template-columns: 1fr; }
  .role-list-collapsed ul { grid-template-columns: 1fr; }
}
</style>
