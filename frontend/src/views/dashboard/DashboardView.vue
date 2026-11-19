<script setup lang="ts">
import { taskProgressLabel } from '@/utils/modelBrand'
import { computed, onMounted, ref } from 'vue'
import type { EChartsOption } from 'echarts'
import ChartPanel from '@/components/ChartPanel.vue'
import DataState from '@/components/DataState.vue'
import EvidenceDrawer from '@/components/EvidenceDrawer.vue'
import MetricCard from '@/components/MetricCard.vue'
import SpotlightCard from '@/components/react-bits/SpotlightCard.vue'
import { getDashboardSummary, type DashboardViewModel, type RadarRole } from '@/api/dashboard'
import { getEmergingRoleEvidences } from '@/api/emergingRoles'
import { useAsync } from '@/composables/useAsync'
import type { Evidence } from '@/types/domain'

const { status, errorText, run } = useAsync()
const dashboard = ref<DashboardViewModel>()
const verbatimRate = computed(() => {
  const data = dashboard.value
  if (!data?.evidenceTotal || data.evidenceVerbatim == null) return '—'
  return (100 * data.evidenceVerbatim / data.evidenceTotal).toFixed(1) + '%'
})
const selectedRoleId = ref('')
const roles = computed(() => dashboard.value?.radar?.roles ?? [])
const selectedRole = computed(() => roles.value.find(role => role.id === selectedRoleId.value))
const drawerVisible = ref(false)
const evidences = ref<Evidence[]>([])
const evidenceStatus = ref('')

function optionLabel(role: RadarRole) {
  return [role.display_name || role.name, ...(role.tags ?? [])].join(' · ')
}

async function openEvidence() {
  const roleId = selectedRoleId.value
  drawerVisible.value = true
  evidences.value = []
  evidenceStatus.value = '正在读取招聘证据…'
  try {
    const items = await getEmergingRoleEvidences(roleId)
    if (roleId !== selectedRoleId.value) return
    evidences.value = items
    evidenceStatus.value = items.length ? '' : '该岗位暂无关联招聘证据'
  } catch {
    if (roleId === selectedRoleId.value) evidenceStatus.value = '招聘证据读取失败，请关闭后重试'
  }
}

const trendOption = computed<EChartsOption>(() => ({
  backgroundColor: 'transparent',
  tooltip: { trigger: 'axis', backgroundColor: '#fff', borderColor: '#dbe9ff', textStyle: { color: '#172b4d' } },
  grid: { left: 16, right: 42, top: 28, bottom: 16, containLabel: true },
  xAxis: { type: 'category', boundaryGap: false, data: (dashboard.value?.radar?.trends ?? []).map((item) => item.date), axisLabel: { color: '#667085', showMinLabel: true, showMaxLabel: true, hideOverlap: true }, axisLine: { lineStyle: { color: '#d8e0eb' } } },
  yAxis: { type: 'value', minInterval: 1, axisLabel: { color: '#667085' }, splitLine: { lineStyle: { color: 'rgba(16,24,40,.08)' } } },
  series: [{
    type: 'line',
    smooth: 0.35,
    smoothMonotone: 'x',
    name: '首次观察岗位',
    symbol: 'circle',
    symbolSize: 8,
    lineStyle: { color: '#006cff', width: 3 },
    areaStyle: {
      color: {
        type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
        colorStops: [{ offset: 0, color: 'rgba(0,108,255,.16)' }, { offset: 1, color: 'rgba(0,108,255,0)' }],
      },
    },
    data: (dashboard.value?.radar?.trends ?? []).map((item) => item.value),
    itemStyle: { color: '#006cff', borderColor: '#fff', borderWidth: 2 },
  }],
}))

async function loadDashboard() {
  dashboard.value = await run(getDashboardSummary)
  selectedRoleId.value = roles.value[0]?.id ?? ''
}
onMounted(loadDashboard)
</script>

<template>
  <DataState :status="status" :error-text="errorText" retryable @retry="loadDashboard">
    <div v-if="dashboard" class="page-grid">
      <SpotlightCard class="dashboard-hero" spotlight-color="#00b9ef" data-testid="dashboard-hero">
        <div>
          <h2>岗位与招聘数据总览</h2>
          <p v-if="dashboard.radar">雷达样本 {{ dashboard.radar.record_count }} 条</p>
          <p v-else>岗位雷达样本暂不可用。</p>
        </div>
        <div class="hero-score">
          <strong>{{ verbatimRate }}</strong>
          <span :title="dashboard.evidenceTotal != null && dashboard.evidenceVerbatim != null ? dashboard.evidenceVerbatim + ' / ' + dashboard.evidenceTotal + ' 条在用证据的摘录与同一来源存档逐字吻合' : undefined">证据摘录原文核对率</span>
          <p v-if="dashboard.evidenceTotal == null || dashboard.evidenceVerbatim == null">证据库暂不可用</p>
        </div>
      </SpotlightCard>
      <div class="metric-row">
        <MetricCard v-for="metric in dashboard.metrics" :key="metric.label" :metric="metric" />
      </div>
      <div class="page-grid grid-2">
        <ChartPanel v-if="dashboard.radar?.trends.length" title="候选岗位首次出现月份（样本内）" :option="trendOption" />
        <section v-else class="panel"><h2 class="panel-title">候选岗位首次出现月份</h2><el-empty :description="dashboard.radar ? '样本中暂无符合条件的候选岗位' : '雷达样本读取失败'" /></section>
        <section class="panel emerging-panel" data-testid="dashboard-emerging-panel">
          <div class="panel-header">
            <div>
              <h2 class="panel-title">样本中新观察到的岗位</h2>
              <p v-if="dashboard.radar?.cutoff" class="panel-sub">首次发布日期晚于 {{ dashboard.radar.cutoff }}，且仍有披露企业的有效招聘记录。</p>
            </div>
            <el-button type="primary" text :disabled="!selectedRole" data-testid="dashboard-role-evidence" @click="openEvidence">查看关联证据</el-button>
          </div>
          <template v-if="selectedRole">
            <el-select v-model="selectedRoleId" class="role-select" data-testid="dashboard-role-select" filterable>
              <el-option v-for="role in roles" :key="role.id" :label="optionLabel(role)" :value="role.id">
                <span>{{ role.display_name || role.name }}</span>
                <el-tag v-for="tag in role.tags" :key="tag" class="role-tag" size="small" effect="plain">{{ tag }}</el-tag>
              </el-option>
            </el-select>
            <div class="emerging-detail" data-testid="dashboard-role-detail">
              <header class="detail-header"><div>
                <h3>{{ selectedRole.display_name || selectedRole.name }}
                  <el-tag v-for="tag in selectedRole.tags" :key="tag" class="role-tag" size="small" effect="plain">{{ tag }}</el-tag>
                </h3>
                <p class="muted"><span>首次观察 {{ selectedRole.first_seen_at }}</span><span>最近观察 {{ selectedRole.last_observed_at ?? '—' }}</span></p>
              </div></header>
              <div class="detail-metrics">
                <div class="metric-block"><span>同名有效 JD</span><strong>{{ selectedRole.effective_jd_count }}</strong></div>
                <div class="metric-block"><span>已披露企业</span><strong>{{ selectedRole.company_count }}</strong></div>
                <div class="metric-block"><span>已知招聘来源</span><strong>{{ selectedRole.source_count }}</strong></div>
              </div>
            </div>
          </template>
          <el-empty v-else :description="dashboard.radar ? '暂无候选岗位' : '雷达样本暂不可用'" />
        </section>
      </div>
      <div class="page-grid grid-2">
        <section class="panel">
          <h2 class="panel-title">最近的数据治理任务</h2>
          <el-timeline v-if="dashboard.tasks?.length">
            <el-timeline-item v-for="task in dashboard.tasks" :key="task.task_id ?? task.id" :timestamp="task.created_at">
              <span>{{ task.name || taskProgressLabel(task.message) || task.stage || task.status }}</span>
              <el-progress v-if="typeof task.progress === 'number'" :percentage="task.progress" :status="task.status === 'failed' ? 'exception' : task.status === 'success' ? 'success' : undefined" />
            </el-timeline-item>
          </el-timeline>
          <el-empty v-else :description="dashboard.tasks ? '暂无任务记录' : '任务列表暂不可用'" :image-size="50" />
        </section>
        <section class="panel">
          <h2 class="panel-title">JD 治理统计</h2>
          <div class="detail-metrics"><MetricCard v-for="metric in dashboard.governance" :key="metric.label" :metric="metric" /></div>
        </section>
      </div>
      <EvidenceDrawer v-model="drawerVisible" :evidences="evidences" :status-text="evidenceStatus" />
    </div>
  </DataState>
</template>

<style scoped>
.dashboard-hero {
  position: relative;
  min-height: 0;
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

.dashboard-hero :deep(.spotlight-card__content) {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 32px;
  align-items: center;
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
.hero-score { position: relative; z-index: 1; }
.hero-score p { margin-top: 6px; font-size: 12px; }
.hero-score strong { display: block; color: #075fe1; font-size: 40px; font-weight: 780; text-shadow: 0 6px 16px rgba(7, 95, 225, .14); }
.hero-score span { color: #788ba7; font-size: 12px; letter-spacing: .08em; }

.emerging-panel { display: flex; flex-direction: column; gap: 14px; }
.panel-sub { margin: 4px 0 0; color: var(--color-text-secondary); font-size: 12px; }
.role-select { width: 100%; }
.role-tag { margin-inline-start: 6px; vertical-align: middle; }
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
  grid-template-columns: repeat(3, minmax(0, 1fr));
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

@media (max-width: 900px) {
  .dashboard-hero { min-height: 0; padding: 24px; }
  .dashboard-hero h2 { font-size: 24px; }
  .dashboard-hero :deep(.spotlight-card__content) { grid-template-columns: 1fr; gap: 16px; }
  .hero-score { text-align: left; }
  .detail-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
