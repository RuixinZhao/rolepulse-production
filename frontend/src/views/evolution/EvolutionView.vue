<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { EChartsOption } from 'echarts'
import ChartPanel from '@/components/ChartPanel.vue'
import DataState from '@/components/DataState.vue'
import {
  createEvolutionAiAnalysis,
  createEvolutionReport,
  getQuarterSkillEvidences,
  getQuarterWorkspace,
  recomputeEvolution,
  type EvolutionScopeQuery,
} from '@/api/evolution'
import { getRoleAssignmentCandidates, getRoleNormalizationSummary, getUnassignedRoleClusters, listJobs, reviewRoleAssignment, type RoleAssignmentCandidate, type RoleNormalizationSummary, type UnassignedRoleAction, type UnassignedRoleClusterResult } from '@/api/jobs'
import { useAsync } from '@/composables/useAsync'
import { providerName } from '@/utils/modelBrand'
import { buildEvolutionReportMarkdown, downloadMarkdownReport } from '@/utils/reportExport'
import type {
  Evidence,
  EvolutionAiAnalysis,
  EvolutionDiffItem,
  EvolutionEvent,
  EvolutionReport,
  EvolutionSegmentComparison,
  EvolutionQuarterWorkspace,
  QuarterSkillObservation,
  JobSummary,
} from '@/types/domain'

type ChangeKindFilter = 'all' | EvolutionDiffItem['change_kind']
type DetailView = 'segments' | 'reports'
type TimelineGranularity = 'quarter' | 'year'

const changeKindOptions: Array<{ label: string; value: ChangeKindFilter }> = [
  { label: '全部', value: 'all' },
  { label: '新增', value: 'add' },
  { label: '增强', value: 'enhance' },
  { label: '减弱', value: 'decrease' },
  { label: '本期未检出', value: 'remove' },
]

const detailViewOptions: Array<{ label: string; value: DetailView }> = [
  { label: '市场切片：行业对比', value: 'segments' },
  { label: '智能分析：AI 意见 / 演化报告', value: 'reports' },
]

const { status, errorText, run } = useAsync()

const loadingContext = ref(false)
const jobs = ref<JobSummary[]>([])
const workspace = ref<EvolutionQuarterWorkspace | null>(null)
const diffs = computed(() => workspace.value?.diffs ?? [])
const events = computed(() => workspace.value?.events ?? [])
const segmentComparisons = computed(() => workspace.value?.segments ?? [])
const comparison = computed(() => workspace.value?.comparison)
const periods = computed(() => workspace.value?.periods ?? [])
const quarterSkills = computed(() => workspace.value?.skills ?? [])
const reports = ref<EvolutionReport[]>([])
const selectedJobId = ref('')
const previousPeriod = computed(() => workspace.value?.previous_period ?? '')
const currentPeriod = computed(() => workspace.value?.current_period ?? '')
const selectedSkillId = ref('all')
const scopeIndustry = computed(() => [...new Set(segmentComparisons.value.map((item) => item.industry))].join('、'))
const selectedChangeKind = ref<ChangeKindFilter>('all')
const selectedDetailView = ref<DetailView>('segments')
const selectedTimelineGranularity = ref<TimelineGranularity>('quarter')
const skillTrend = computed(() => selectedTimelineGranularity.value === 'year' ? workspace.value?.annual_trend : workspace.value?.trend)
const reportGenerating = ref(false)
const recomputing = ref(false)
const aiAnalyzing = ref(false)
const aiErrorText = ref('')
const aiAnalysis = ref<EvolutionAiAnalysis | null>(null)
const eventDrawerVisible = ref(false)
const selectedEvidences = ref<Array<Evidence & { period_id?: string }>>([])
const evidenceSkill = ref<QuarterSkillObservation | null>(null)
const selectedEvent = ref<EvolutionEvent | null>(null)
const eventEvidenceLoading = ref(false)
const eventEvidenceError = ref('')
const skillDetailsVisible = ref(false)
const normalizationVisible = ref(false)
const normalizationLoading = ref(false)
const normalizationSummary = ref<RoleNormalizationSummary | null>(null)
const assignmentCandidates = ref<RoleAssignmentCandidate[]>([])
const unassignedClusters = ref<UnassignedRoleClusterResult | null>(null)
const normalizationTab = ref<'pending' | 'unassigned'>('unassigned')
const clusterKeyword = ref('')
const clusterAction = ref<'all' | UnassignedRoleAction>('all')

const selectedJob = computed(() => jobs.value.find((item) => item.id === selectedJobId.value))
const skillOptions = computed(() => (workspace.value?.skill_options ?? []).map(item => ({ id: item.skill_id, name: item.skill })))
const selectedSkill = computed(() => skillOptions.value.find(item => item.id === selectedSkillId.value))
const shownSkills = computed(() => quarterSkills.value.filter(item => selectedSkillId.value === 'all' || item.skill_id === selectedSkillId.value))
const observationPreview = computed(() => [...shownSkills.value].sort((a, b) =>
  (b.current_rate ?? b.previous_rate ?? -1) - (a.current_rate ?? a.previous_rate ?? -1)).slice(0, 5))
const currentIsLivePair = computed(() => {
  const index = periods.value.findIndex(item => item.id === currentPeriod.value)
  return currentPeriod.value === workspace.value?.calendar_period && index > 0 && previousPeriod.value === periods.value[index - 1].id
})
const previousLabel = computed(() => periods.value.find(item => item.id === previousPeriod.value)?.label ?? '无基期')
const currentLabel = computed(() => periods.value.find(item => item.id === currentPeriod.value)?.label ?? '无观测期')
const skippedPeriods = computed(() => previousPeriod.value
  ? periods.value.filter(item => item.id > previousPeriod.value && item.id < currentPeriod.value).length : 0)
const filteredDiffs = computed(() => diffs.value.filter(item =>
  (selectedChangeKind.value === 'all' || selectedChangeKind.value === item.change_kind)
  && (selectedSkillId.value === 'all' || selectedSkillId.value === item.skill_id)))
const filteredEvents = computed(() => events.value.filter(item =>
  (selectedChangeKind.value === 'all' || item.change_kind === selectedChangeKind.value)
  && (selectedSkillId.value === 'all' || diffForEvent(item)?.skill_id === selectedSkillId.value)))
function diffForEvent(event: EvolutionEvent): EvolutionDiffItem | null {
  return diffs.value.find((item) => item.related_event_id === event.id) ?? null
}

function changeKindLabel(kind: EvolutionEvent['change_kind']): string {
  return kind === 'add' ? '新增' : kind === 'enhance' ? '增强' : kind === 'decrease' ? '减弱' : kind === 'remove' ? '本期未检出' : kind === 'rename' ? '重命名' : '迁移'
}

function segmentObjectiveSummary(segment: EvolutionSegmentComparison): string {
  if (segment.growth_rate == null) return `${segment.industry}行业上一窗口缺少有效样本，无法计算样本变化率。当前覆盖 ${segment.company_count} 家企业、${segment.evidence_count} 条 JD。`
  const changePercent = Math.round(Math.abs(segment.growth_rate) * 100)
  const changeText = segment.growth_rate > 0
    ? `增加 ${changePercent}%`
    : segment.growth_rate < 0
      ? `减少 ${changePercent}%`
      : '基本持平'
  return `${segment.industry}行业当前窗口有效 JD 样本较上一窗口${changeText}，当前覆盖 ${segment.company_count} 家企业、${segment.evidence_count} 条 JD。`
}
const filteredUnassignedClusters = computed(() => {
  const keyword = clusterKeyword.value.trim().toLocaleLowerCase()
  return (unassignedClusters.value?.items ?? []).filter((item) => {
    const matchesKeyword = !keyword || [
      item.representative_title,
      ...item.title_variants,
      ...item.top_skills,
      item.closest_role_name ?? '',
    ].some((value) => value.toLocaleLowerCase().includes(keyword))
    return matchesKeyword && (clusterAction.value === 'all' || item.recommended_action === clusterAction.value)
  })
})

const clusterActionMeta: Record<UnassignedRoleAction, { label: string; type: 'success' | 'primary' | 'warning' | 'danger' }> = {
  create_candidate: { label: '建议新建岗位', type: 'success' },
  map_existing: { label: '建议映射已有岗位', type: 'primary' },
  collect_more: { label: '继续观察', type: 'warning' },
  exclude: { label: '建议排除', type: 'danger' },
}

const comparisonUnavailable = computed(() => comparison.value?.sample_assessment?.sufficient === false)

const trendSeries = computed(() => skillTrend.value?.series?.length
  ? skillTrend.value.series
  : skillTrend.value?.points.length ? [{ skill_id: skillTrend.value.skill_id, skill: skillTrend.value.skill, points: skillTrend.value.points }] : [])
const displayedTrendSeries = computed(() => selectedSkillId.value === 'all'
  ? trendSeries.value.slice(0, 5)
  : trendSeries.value)

const trendPalette = ['#7357ff', '#006cff', '#00b9ef', '#16b364', '#f79009', '#f04438', '#8b5cf6', '#475467']

function escapeTooltipText(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;')
}

const trendOption = computed<EChartsOption>(() => ({
  tooltip: {
    trigger: 'axis',
    formatter: (parameters: unknown) => {
      const rows = Array.isArray(parameters)
        ? parameters as Array<{ axisValue?: string; dataIndex?: number; marker?: string; seriesName?: string }>
        : []
      const label = escapeTooltipText(String(rows[0]?.axisValue ?? ''))
      const lines = rows.map((row) => {
        const series = displayedTrendSeries.value.find((item) => item.skill === row.seriesName)
        const point = series?.points[row.dataIndex ?? -1]
        const value = point?.weight == null ? '无可用技能观测' : percent(point.weight)
        return `${row.marker ?? ''}${escapeTooltipText(row.seriesName ?? '')}　${value}`
      })
      const sample = displayedTrendSeries.value[0]?.points[rows[0]?.dataIndex ?? -1]
      if (sample?.jd_count != null) lines.push(`本时段样本　${sample.jd_count} 条 JD`)
      return [label, ...lines].join('<br/>')
    },
  },
  legend: { show: displayedTrendSeries.value.length > 1, type: 'scroll', top: 0, textStyle: { color: '#667085' } },
  grid: { left: 24, right: 18, top: displayedTrendSeries.value.length > 1 ? 48 : 20, bottom: 24, containLabel: true },
  xAxis: {
    type: 'category',
    data: displayedTrendSeries.value[0]?.points.map((item) => item.period) ?? [],
    axisLabel: { color: '#667085' },
    axisLine: { lineStyle: { color: '#d8e0eb' } },
  },
  yAxis: {
    type: 'value',
    min: 0,
    max: 1,
    axisLabel: {
      color: '#667085',
      formatter: (value: number) => `${Math.round(value * 100)}%`,
    },
    splitLine: { lineStyle: { color: 'rgba(16,24,40,.08)' } },
  },
  series: displayedTrendSeries.value.map((series, index) => ({
      name: series.skill,
      type: 'line',
      smooth: false,
      smoothMonotone: 'x',
      connectNulls: false,
      data: series.points.map((item) => item.weight),
      lineStyle: { color: trendPalette[index % trendPalette.length], width: displayedTrendSeries.value.length > 1 ? 2 : 3 },
      itemStyle: { color: trendPalette[index % trendPalette.length] },
      areaStyle: displayedTrendSeries.value.length === 1 ? { color: 'rgba(171, 102, 255, 0.12)' } : undefined,
    })),
}))

function buildScope(jobId: string): EvolutionScopeQuery {
  return { job_id: jobId, scope_mode: 'quarter', previous_period: previousPeriod.value || undefined,
    current_period: currentPeriod.value || undefined }
}

function percent(value: number | null | undefined): string {
  return value == null ? '—' : `${Number((value * 100).toFixed(1))}%`
}

function percentagePoints(value: number | null): string {
  return value == null ? '—' : `${value > 0 ? '+' : ''}${Number((value * 100).toFixed(1))} 个百分点`
}

let contextId = 0
async function loadWorkspace(query: EvolutionScopeQuery, skill = 'all', granularity: TimelineGranularity = 'quarter') {
  const requestId = ++contextId
  loadingContext.value = true
  eventDrawerVisible.value = false
  evidenceSkill.value = null
  aiAnalysis.value = null
  aiErrorText.value = ''
  reports.value = []
  try {
    const next = await getQuarterWorkspace({ ...query, skill_id: skill })
    if (requestId !== contextId) return
    workspace.value = next
    selectedJobId.value = query.job_id
    selectedSkillId.value = skill
    selectedTimelineGranularity.value = !next.trend.series?.length && next.year_only_jd_count > 0 ? 'year' : granularity
    selectedChangeKind.value = 'all'
    return true
  } finally {
    if (requestId === contextId) loadingContext.value = false
  }
}

async function loadContext() {
  jobs.value = await listJobs()
  if (!jobs.value.length) return null
  return loadWorkspace({ job_id: selectedJobId.value || jobs.value[0].id })
}

async function changeScope(query: EvolutionScopeQuery, skill = 'all', granularity: TimelineGranularity = 'quarter') {
  try {
    await loadWorkspace(query, skill, granularity)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '所选范围加载失败，请重试')
  }
}

function changeCurrent(id: string) {
  void changeScope({ job_id: selectedJobId.value, current_period: id,
    previous_period: previousPeriod.value && previousPeriod.value < id ? previousPeriod.value : undefined })
}

function changePrevious(id: string) {
  void changeScope({ job_id: selectedJobId.value, current_period: currentPeriod.value, previous_period: id })
}

function changeSkill(id: string) {
  void changeScope(buildScope(selectedJobId.value), id, selectedTimelineGranularity.value)
}

function changeGranularity(granularity: TimelineGranularity) {
  selectedTimelineGranularity.value = granularity
}

async function recomputeFromGovernedJds() {
  if (!currentIsLivePair.value || !selectedJobId.value) return
  recomputing.value = true
  try {
    const result = await recomputeEvolution(selectedJobId.value)
    await changeScope(buildScope(selectedJobId.value), selectedSkillId.value, selectedTimelineGranularity.value)
    ElMessage.success(result.status === 'candidate'
      ? '已自动更新 ' + (result.auto_updated_count ?? 0) + ' 条市场观测，' + (result.review_pending_count ?? 0) + ' 条待人工处理'
      : '当前窗口信号不足，已保留原岗位版本')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '演化重算失败')
  } finally {
    recomputing.value = false
  }
}

async function openNormalizationReview() {
  normalizationVisible.value = true
  normalizationLoading.value = true
  try {
    const [summary, candidates, clusters] = await Promise.all([
      getRoleNormalizationSummary(),
      getRoleAssignmentCandidates(),
      getUnassignedRoleClusters(),
    ])
    normalizationSummary.value = summary
    assignmentCandidates.value = candidates
    unassignedClusters.value = clusters
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '岗位归一化数据加载失败')
  } finally {
    normalizationLoading.value = false
  }
}

async function reviewAssignment(item: RoleAssignmentCandidate, decision: 'approved' | 'rejected') {
  try {
    await reviewRoleAssignment(item.assignment_id, decision, decision === 'approved')
    await openNormalizationReview()
    ElMessage.success(decision === 'approved' ? '已通过并沉淀为岗位别名' : '已驳回岗位归属')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '岗位归属审核失败')
  }
}

async function generateReport() {
  if (!selectedJobId.value) return
  const requestId = contextId
  reportGenerating.value = true
  try {
    const report = await createEvolutionReport({
      ...buildScope(selectedJobId.value),
      focus_skill_id: selectedSkill.value?.id,
    })
    if (requestId !== contextId) return
    reports.value = [report, ...reports.value.filter((item) => item.id !== report.id)]
    ElMessage.success('演化报告已生成')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '报告生成失败')
  } finally {
    reportGenerating.value = false
  }
}

async function generateAiAnalysis() {
  if (!selectedJobId.value) return
  const requestId = contextId
  aiAnalyzing.value = true
  aiErrorText.value = ''
  try {
    const analysis = await createEvolutionAiAnalysis({
      ...buildScope(selectedJobId.value),
      focus_skill_id: selectedSkill.value?.id,
      diff_ids: filteredDiffs.value.map((item) => item.id),
      event_ids: filteredEvents.value.map((item) => item.id),
      evidence_ids: [],
      user_question: '请根据岗位能力变化、证据状态和版本对比，给出完整岗位演化分析、风险和后续建议。',
    })
    if (requestId !== contextId) return
    aiAnalysis.value = analysis
    ElMessage.success('AI 分析已生成')
  } catch (error) {
    if (requestId !== contextId) return
    aiErrorText.value = error instanceof Error ? error.message : 'AI 分析失败'
    ElMessage.error(aiErrorText.value)
  } finally {
    aiAnalyzing.value = false
  }
}

function aiSeverityType(severity: EvolutionAiAnalysis['insights'][number]['severity']) {
  if (severity === 'critical') return 'danger'
  if (severity === 'warning') return 'warning'
  return 'primary'
}

function openEventDetail(event: EvolutionEvent) {
  const skill = quarterSkills.value.find(item => item.skill_id === diffForEvent(event)?.skill_id)
  if (skill) void openSkillEvidence(skill, event)
}

let evidenceRequestId = 0
async function openSkillEvidence(skill: QuarterSkillObservation, event: EvolutionEvent | null = null) {
  const requestId = ++evidenceRequestId
  const scope = contextId
  evidenceSkill.value = skill
  selectedEvent.value = event
  selectedEvidences.value = []
  eventEvidenceError.value = ''
  eventEvidenceLoading.value = true
  eventDrawerVisible.value = true
  try {
    const items = await getQuarterSkillEvidences({ ...buildScope(selectedJobId.value), skill_id: skill.skill_id })
    if (requestId === evidenceRequestId && scope === contextId) selectedEvidences.value = items
  } catch (error) {
    if (requestId === evidenceRequestId && scope === contextId) eventEvidenceError.value = error instanceof Error ? error.message : '证据加载失败'
  } finally {
    if (requestId === evidenceRequestId) eventEvidenceLoading.value = false
  }
}

function exportReport(report: EvolutionReport) {
  const markdown = buildEvolutionReportMarkdown(report)
  const fileName = downloadMarkdownReport(`evolution-report-${report.id}`, markdown)
  ElMessage.success(`演化报告已导出：${fileName}`)
}

onMounted(async () => {
  await run(loadContext)
})
</script>

<template>
  <DataState
    :status="status"
    :error-text="errorText"
    empty-text="暂无可演化岗位"
    retryable
    @retry="run(loadContext)"
  >
    <div class="evolution-page">
      <section class="panel toolbar evolution-toolbar">
        <div class="toolbar-overview">
          <span class="eyebrow">CURRENT SCOPE</span>
          <h2>{{ selectedJob?.name ?? '选择岗位能力演化对象' }}</h2>
          <div class="scope-chip-row">
            <span class="scope-chip">{{ previousLabel }} → {{ currentLabel }}</span>
            <span class="scope-chip">技能 {{ selectedSkillId === 'all' ? '全部技能（Top 5）' : selectedSkill?.name ?? selectedSkillId }}</span>
            <span v-if="scopeIndustry" class="scope-chip">行业 {{ scopeIndustry }}</span>
          </div>
        </div>
        <div class="toolbar-actions">
          <el-popover
            trigger="click"
            placement="bottom-end"
            :width="520"
            popper-class="evolution-filter-popper"
          >
            <template #reference>
              <el-button
                plain
                class="filter-trigger"
                data-testid="evolution-filter-trigger"
              >
                <span>筛选条件</span>
                <el-icon><ArrowDown /></el-icon>
              </el-button>
            </template>
            <div class="filter-dropdown-panel">
              <div class="filter-panel-heading">
                <strong>演化范围</strong>
                <span>每个季度附该岗位的有效 JD 数。</span>
              </div>
              <div class="filter-field is-full">
                <label>岗位（共 {{ jobs.length }} 个）</label>
                <el-select
                  :model-value="selectedJobId"
                  @change="(id: string) => changeScope({ job_id: id })"
                  class="filter-select"
                  filterable
                  placeholder="搜索或选择标准岗位"
                  :disabled="loadingContext"
                  data-testid="evolution-job-select"
                >
                  <el-option
                    v-for="job in jobs"
                    :key="job.id"
                    :label="job.name"
                    :value="job.id"
                  />
                </el-select>
              </div>
              <div class="filter-field">
                <label>基准季度</label>
                <el-select
                  :model-value="previousPeriod || undefined"
                  placeholder="无更早季度"
                  @change="changePrevious"
                  class="filter-select"
                  :disabled="loadingContext"
                  data-testid="evolution-previous-version-select"
                >
                  <el-option
                    v-for="version in periods"
                    :key="version.id"
                    :label="`${version.label} · ${version.jd_count} 条 JD`"
                    :disabled="version.id >= currentPeriod"
                    :value="version.id"
                  />
                </el-select>
              </div>
              <div class="filter-field">
                <label>对比季度</label>
                <el-select
                  :model-value="currentPeriod || undefined"
                  @change="changeCurrent"
                  class="filter-select"
                  :disabled="loadingContext"
                  data-testid="evolution-current-version-select"
                >
                  <el-option
                    v-for="version in periods"
                    :key="version.id"
                    :label="`${version.label} · ${version.jd_count} 条 JD`"
                    :value="version.id"
                  />
                </el-select>
              </div>
              <div class="filter-field">
                <label>重点技能</label>
                <el-select
                  :model-value="selectedSkillId" @change="changeSkill"
                  class="filter-select"
                  filterable
                  :disabled="loadingContext"
                  data-testid="evolution-skill-select"
                >
                  <el-option label="全部技能（Top 5）" value="all" />
                  <el-option
                    v-for="skill in skillOptions"
                    :key="skill.id"
                    :label="skill.name"
                    :value="skill.id"
                  />
                </el-select>
              </div>
            </div>
          </el-popover>
          <el-tag
            :type="loadingContext ? 'warning' : 'success'"
            effect="dark"
          >
            {{ loadingContext ? '同步中' : '已就绪' }}
          </el-tag>
          <el-button
            plain
            :loading="recomputing"
            :disabled="!currentIsLivePair || loadingContext"
            title="选择当前自然季度及紧邻的上一季度，可按治理综合权重重算本季候选。季度观测图表展示技能提及率。"
            data-testid="evolution-recompute"
            @click="recomputeFromGovernedJds"
          >
            <el-icon><Refresh /></el-icon>
            <span>重算本季治理候选</span>
          </el-button>
          <el-button
            plain
            data-testid="role-normalization-review"
            @click="openNormalizationReview"
          >
            <el-icon><Connection /></el-icon>
            <span>岗位归一化</span>
          </el-button>
          <el-button
            type="primary"
            :loading="reportGenerating" :disabled="loadingContext || !currentPeriod"
            data-testid="evolution-generate-report"
            @click="generateReport"
          >
            <el-icon><DocumentAdd /></el-icon>
            <span>生成报告</span>
          </el-button>
          <el-button
            type="success"
            :loading="aiAnalyzing" :disabled="loadingContext || !currentPeriod"
            data-testid="evolution-generate-ai-analysis"
            @click="generateAiAnalysis"
          >
            <el-icon><MagicStick /></el-icon>
            <span>大模型 深度分析</span>
          </el-button>
        </div>
      </section>

      <section class="panel evolution-overview-panel" data-testid="evolution-period-overview">
        <div class="panel-header">
          <div>
            <span class="eyebrow">CURRENT PERIOD</span>
            <h2 class="panel-title">岗位季度对比</h2>
          </div>
          <div v-if="comparison" class="overview-status">
            <el-tag :type="comparison.sample_assessment?.sufficient ? 'success' : 'warning'">
              {{ comparisonUnavailable ? '样本观察' : '可判断变化' }}
            </el-tag>
            <el-tag type="primary" effect="plain">
              {{ previousLabel }} → {{ currentLabel }}
            </el-tag>
          </div>
        </div>
        <template v-if="comparison">
          <p v-if="workspace && (workspace.recommended_comparison || workspace.shared_evidence || workspace.current_period !== workspace.calendar_period || workspace.year_only_jd_count || skippedPeriods)" class="coverage-note" data-testid="evolution-history-coverage">
            <span v-if="workspace.recommended_comparison">已选最近可比季度，基准期至少 10 条、分析期至少 20 条含技能的 JD。</span>
            <span v-if="workspace.shared_evidence">两个「AI产品经理」历史条目共用已去重的 JD。</span>
            <span v-if="workspace.current_period !== workspace.calendar_period">当前自然季度 {{ workspace.calendar_period }} · {{ periods.find(p => p.id === workspace?.calendar_period)?.jd_count ?? 0 }} 条 JD。</span>
            <span v-if="skippedPeriods">两次观测之间相隔 {{ skippedPeriods }} 个季度。</span>
            <span v-if="workspace.year_only_jd_count">另有 {{ workspace.year_only_jd_count }} 条 JD 仅记录年份，可在年度趋势中查看。</span>
          </p>
          <el-alert
            :title="comparison.summary ?? comparison.sample_assessment?.message ?? '等待样本评估'"
            :type="comparison.sample_assessment?.sufficient ? 'success' : 'warning'"
            :closable="false"
            show-icon
            class="overview-alert"
          />
          <div class="overview-content-grid">
            <div class="sample-comparison-grid">
              <article class="sample-card">
                <label class="quarter-card-heading">
                  <span>基准季度</span>
                  <select :value="previousPeriod" :disabled="loadingContext" aria-label="基准季度"
                    data-testid="evolution-previous-quarter" @change="changePrevious(($event.target as HTMLSelectElement).value)">
                    <option v-if="!previousPeriod" value="" disabled>暂无季度</option>
                    <option v-for="p in periods" :key="p.id" :value="p.id" :disabled="p.id >= currentPeriod">{{ p.label }} · {{ p.jd_count }} 条</option>
                  </select>
                </label>
                <strong>{{ comparison.previous_sample?.jd_count ?? 0 }} 条 JD</strong>
                <small>{{ comparison.previous_sample?.company_count ?? 0 }} 家企业 · {{ comparison.previous_sample?.source_count ?? 0 }} 个来源</small>
                <small v-if="comparison.previous_sample?.observable_jd_count != null">含技能观测 {{ comparison.previous_sample.observable_jd_count }} 条</small>
                <small v-if="comparison.previous_sample?.observation_only_count" class="observed-date-note">其中 {{ comparison.previous_sample.observation_only_count }} 条按采集日归期</small>
                <small>{{ previousPeriod ? comparison.previous_sample?.period : '—' }}</small>
              </article>
              <article class="sample-card current">
                <label class="quarter-card-heading">
                  <span>对比季度</span>
                  <select :value="currentPeriod" :disabled="loadingContext" aria-label="对比季度"
                    data-testid="evolution-current-quarter" @change="changeCurrent(($event.target as HTMLSelectElement).value)">
                    <option v-if="!currentPeriod" value="" disabled>暂无季度</option>
                    <option v-for="p in periods" :key="p.id" :value="p.id">{{ p.label }} · {{ p.jd_count }} 条</option>
                  </select>
                </label>
                <strong>{{ comparison.current_sample?.jd_count ?? 0 }} 条 JD</strong>
                <small>{{ comparison.current_sample?.company_count ?? 0 }} 家企业 · {{ comparison.current_sample?.source_count ?? 0 }} 个来源</small>
                <small v-if="comparison.current_sample?.observable_jd_count != null">含技能观测 {{ comparison.current_sample.observable_jd_count }} 条</small>
                <small v-if="comparison.current_sample?.observation_only_count" class="observed-date-note">其中 {{ comparison.current_sample.observation_only_count }} 条按采集日归期</small>
                <small>{{ comparison.current_sample?.period ?? '—' }}</small>
              </article>
            </div>
            <div class="change-count-grid" data-testid="evolution-change-counts">
              <article class="change-count-card is-add">
                <span class="change-count-label">新增</span>
                <strong>{{ comparisonUnavailable ? '—' : comparison.change_counts?.add ?? 0 }}</strong>
              </article>
              <article class="change-count-card is-enhance">
                <span class="change-count-label">增强</span>
                <strong>{{ comparisonUnavailable ? '—' : comparison.change_counts?.enhance ?? 0 }}</strong>
              </article>
              <article class="change-count-card is-decrease">
                <span class="change-count-label">减弱</span>
                <strong>{{ comparisonUnavailable ? '—' : comparison.change_counts?.decrease ?? 0 }}</strong>
              </article>
              <article class="change-count-card is-remove">
                <span class="change-count-label">本期未检出</span>
                <strong>{{ comparisonUnavailable ? '—' : comparison.change_counts?.remove ?? 0 }}</strong>
              </article>
            </div>
          </div>
        </template>
        <el-empty v-else description="暂无可比较季度" />
      </section>

      <div class="page-grid grid-2">
        <ChartPanel
          :title="selectedTimelineGranularity === 'quarter' ? '季度技能提及率' : '年度技能提及率'"
          :option="trendOption"
          :height="320"
        >
          <template #action>
            <div class="trend-actions">
              <el-select :model-value="selectedTimelineGranularity" :disabled="loadingContext" @change="changeGranularity" size="small" class="timeline-granularity-select" data-testid="evolution-timeline-granularity">
                <el-option label="按季度" value="quarter" />
                <el-option label="全年历史" value="year" />
              </el-select>
              <el-select :model-value="selectedSkillId" @change="changeSkill" class="trend-skill-select" size="small" :disabled="loadingContext" data-testid="evolution-skill-segment">
                <el-option label="全部技能（Top 5）" value="all" />
                <el-option v-for="skill in skillOptions" :key="skill.id" :label="skill.name" :value="skill.id" />
              </el-select>
            </div>
          </template>
        </ChartPanel>
        <section class="panel event-panel">
          <div class="panel-header">
            <h2 class="panel-title">
              {{ comparisonUnavailable ? '季度技能观测' : '季度技能提及变化' }}
            </h2>
            <el-select
              v-if="!comparisonUnavailable"
              v-model="selectedChangeKind"
              class="change-filter-select"
              size="small"
              data-testid="evolution-change-filter"
            >
              <el-option
                v-for="item in changeKindOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </div>
          <div class="event-list compact-event-list">
            <button
              v-for="event in filteredEvents"
              :key="event.id"
              type="button"
              class="event-card compact-event-card"
              :data-testid="`evolution-event-${event.id}`"
              @click="openEventDetail(event)"
            >
              <span class="event-card-heading">
                <strong>{{ diffForEvent(event)?.skill ?? event.title }}</strong>
                <el-tag size="small" :type="event.change_kind === 'add' ? 'success' : event.change_kind === 'enhance' ? 'primary' : 'warning'">
                  {{ changeKindLabel(event.change_kind) }}
                </el-tag>
              </span>
              <span v-if="diffForEvent(event)" class="event-weight-change">
                {{ Math.round((diffForEvent(event)?.weight_before ?? 0) * 100) }}%
                <span>→</span>
                {{ Math.round((diffForEvent(event)?.weight_after ?? 0) * 100) }}%
                <b :class="(diffForEvent(event)?.weight_after ?? 0) >= (diffForEvent(event)?.weight_before ?? 0) ? 'success' : 'danger'">
                  {{ (diffForEvent(event)?.weight_after ?? 0) >= (diffForEvent(event)?.weight_before ?? 0) ? '+' : '' }}{{ Math.round(((diffForEvent(event)?.weight_after ?? 0) - (diffForEvent(event)?.weight_before ?? 0)) * 100) }} 个百分点
                </b>
              </span>
              <span class="event-card-meta">
                {{ comparison?.current_sample?.jd_count ?? 0 }} JD · {{ comparison?.current_sample?.company_count ?? 0 }} 企业 · {{ event.evidence_count }} Evidence
              </span>
            </button>
            <template v-if="comparisonUnavailable && observationPreview.length">
              <div class="observation-row observation-head"><span>技能</span><span>{{ previousLabel }}</span><span>{{ currentLabel }}</span></div>
              <button v-for="row in observationPreview" :key="row.skill_id" class="observation-row" type="button"
                :data-testid="`evolution-observation-${row.skill_id}`" @click="openSkillEvidence(row)">
                <strong>{{ row.skill }}</strong><span>{{ percent(row.previous_rate) }}</span><b>{{ percent(row.current_rate) }}</b>
              </button>
            </template>
            <el-empty v-else-if="!filteredEvents.length" :description="comparisonUnavailable ? '所选季度暂无可用技能观测' : '当前筛选下没有达到判定门槛的变化'" />
          </div>
          <el-button class="detail-toggle" text type="primary" data-testid="evolution-toggle-skill-details" @click="skillDetailsVisible = !skillDetailsVisible">
            {{ skillDetailsVisible ? '收起技能明细' : '查看全部技能明细' }}
          </el-button>
        </section>
      </div>

      <section v-if="skillDetailsVisible" class="panel skill-detail-panel" data-testid="evolution-skill-details">
        <div class="panel-header">
          <h2 class="panel-title">技能提及率明细</h2>
          <el-tag type="primary">{{ shownSkills.length }} 项技能</el-tag>
        </div>
        <p class="coverage-note">提及率按 JD 权重计算；条数为提及该技能的独立 JD 数。横线表示该期缺少可用观测。</p>
        <el-table :data="shownSkills" empty-text="所选季度暂无技能记录" data-testid="evolution-diff-table" max-height="560">
          <el-table-column prop="skill" label="技能" min-width="150" />
          <el-table-column :label="previousLabel" min-width="135"><template #default="{ row }: { row: QuarterSkillObservation }">{{ percent(row.previous_rate) }} <small v-if="row.previous_rate != null">· {{ row.previous_mentions }} 条</small></template></el-table-column>
          <el-table-column :label="currentLabel" min-width="135"><template #default="{ row }: { row: QuarterSkillObservation }">{{ percent(row.current_rate) }} <small v-if="row.current_rate != null">· {{ row.current_mentions }} 条</small></template></el-table-column>
          <el-table-column label="提及率差" min-width="130"><template #default="{ row }: { row: QuarterSkillObservation }">{{ percentagePoints(row.delta) }}</template></el-table-column>
          <el-table-column label="变化判断" min-width="120"><template #default="{ row }: { row: QuarterSkillObservation }">{{ row.change_kind ? changeKindLabel(row.change_kind) : comparisonUnavailable ? '观察中' : '未达变化门槛' }}</template></el-table-column>
          <el-table-column label="证据" width="90"><template #default="{ row }: { row: QuarterSkillObservation }"><el-button text type="primary" :data-testid="`evolution-skill-evidence-${row.skill_id}`" @click="openSkillEvidence(row)">查看 JD</el-button></template></el-table-column>
        </el-table>
      </section>

      <section class="panel detail-switcher">
        <div>
          <span class="eyebrow">DEEP DIVE</span>
          <h2 class="panel-title">
            扩展分析
          </h2>
        </div>
        <el-select
          v-model="selectedDetailView"
          class="detail-view-select"
          data-testid="evolution-detail-view-select"
        >
          <el-option
            v-for="item in detailViewOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </section>

      <div
        v-show="selectedDetailView === 'segments'"
        class="detail-single-grid"
      >
        <section class="panel">
          <div class="panel-header">
            <h2 class="panel-title">
              {{ segmentComparisons.length > 1 ? '行业切片对比' : '当前行业样本概况' }}
            </h2>
            <el-tag type="primary">
              {{ segmentComparisons.length > 1 ? `${segmentComparisons.length} 个切片` : segmentComparisons[0]?.industry ?? '暂无行业' }}
            </el-tag>
          </div>
          <div
            v-if="segmentComparisons.length === 1 && segmentComparisons[0]"
            class="segment-objective-summary"
            data-testid="evolution-segment-objective-summary"
          >
            <span>客观数据摘要</span>
            <p>{{ segmentObjectiveSummary(segmentComparisons[0]) }}</p>
          </div>
          <el-table
            v-if="segmentComparisons.length"
            :data="segmentComparisons"
            data-testid="evolution-segment-table"
          >
            <el-table-column
              prop="industry"
              label="行业"
              min-width="130"
            />
            <el-table-column
              prop="previous_period"
              label="上一窗口"
              min-width="190"
            />
            <el-table-column
              prop="current_period"
              label="当前窗口"
              min-width="190"
            />
            <el-table-column
              label="有效样本变化"
              min-width="130"
            >
              <template #default="{ row }: { row: EvolutionSegmentComparison }">
                <span v-if="row.growth_rate != null" :class="row.growth_rate >= 0 ? 'success' : 'danger'">
                  {{ row.growth_rate >= 0 ? '+' : '' }}{{ Math.round(row.growth_rate * 100) }}%
                </span>
                <span v-else>—</span>
              </template>
            </el-table-column>
            <el-table-column
              prop="company_count"
              label="当前企业"
              min-width="100"
            />
            <el-table-column
              prop="evidence_count"
              label="当前窗口 JD"
              min-width="120"
            />
          </el-table>
          <details
            v-if="segmentComparisons[0]?.highlight"
            class="metric-note"
            data-testid="evolution-segment-metric-note"
          >
            <summary>
              <span>统计口径说明</span>
              <small>了解时间窗口、有效样本与技能提及率的计算口径</small>
            </summary>
            <p>{{ segmentComparisons[0]?.highlight }}</p>
          </details>
          <el-empty
            v-if="!segmentComparisons.length"
            description="当前行业暂无可对比的时间窗口样本"
          />
        </section>
      </div>

      <div
        v-show="selectedDetailView === 'reports'"
        class="detail-single-grid"
      >
        <section class="panel">
          <div class="panel-header">
            <h2 class="panel-title">
              演化报告
            </h2>
            <div class="report-actions">
              <el-button
                text
                type="success"
                :loading="aiAnalyzing" :disabled="loadingContext || !currentPeriod"
                data-testid="evolution-report-ai-action"
                @click="generateAiAnalysis"
              >
                <el-icon><MagicStick /></el-icon>
                <span>大模型 分析</span>
              </el-button>
              <el-button
                text
                type="primary"
                :loading="reportGenerating" :disabled="loadingContext || !currentPeriod"
                @click="generateReport"
              >
                <el-icon><DocumentAdd /></el-icon>
                <span>生成报告</span>
              </el-button>
            </div>
          </div>
          <section
            class="ai-panel"
            data-testid="evolution-ai-analysis-panel"
          >
            <div class="ai-panel-header">
              <div>
                <h3>大模型 完整意见</h3>
                <p class="muted">
                  岗位版本发布须经证据审计和专家审核。
                </p>
              </div>
              <el-tag
                v-if="aiAnalysis"
                type="success"
                effect="dark"
              >
                {{ aiAnalysis.provider === 'mock' ? '规则预览' : '模型分析' }} · 置信度 {{ Math.round(aiAnalysis.confidence * 100) }}%
              </el-tag>
            </div>
            <div
              v-if="aiAnalyzing"
              class="ai-state"
            >
              <el-skeleton
                :rows="4"
                animated
              />
              <p class="muted">正在等待 大模型 生成结构化岗位演化意见，复杂分析可能需要数分钟。</p>
            </div>
            <el-alert
              v-else-if="aiErrorText"
              :title="aiErrorText"
              type="error"
              :closable="false"
              show-icon
            />
            <template v-else-if="aiAnalysis">
              <p class="ai-opinion">
                {{ aiAnalysis.executive_opinion }}
              </p>
              <div class="ai-meta">
                <span>生成 {{ aiAnalysis.generated_at }}</span>
                <span>证据 {{ aiAnalysis.evidence_count }}</span>
                <span>{{ aiAnalysis.review_required ? '需要专家复核' : '可进入后续流程' }}</span>
              </div>
              <div class="ai-insight-list">
                <article
                  v-for="insight in aiAnalysis.insights"
                  :key="insight.id"
                  class="ai-insight"
                >
                  <div class="panel-header">
                    <strong>{{ insight.title }}</strong>
                    <el-tag
                      size="small"
                      :type="aiSeverityType(insight.severity)"
                    >
                      {{ insight.severity }}
                    </el-tag>
                  </div>
                  <p>{{ insight.content }}</p>
                  <div class="report-meta">
                    <span>关联证据 {{ insight.evidence_ids.join('、') || '待补证' }}</span>
                  </div>
                </article>
              </div>
              <div class="report-block ai-warning-block">
                <h3>风险提醒</h3>
                <ul>
                  <li
                    v-for="risk in aiAnalysis.risks"
                    :key="risk"
                  >
                    {{ risk }}
                  </li>
                </ul>
              </div>
              <div class="ai-recommendations">
                <article
                  v-for="item in aiAnalysis.recommendations"
                  :key="item.id"
                  class="ai-recommendation"
                >
                  <el-tag
                    size="small"
                    :type="item.priority === 'P0' ? 'danger' : item.priority === 'P1' ? 'warning' : 'info'"
                  >
                    {{ item.priority }}
                  </el-tag>
                  <div>
                    <strong>{{ item.title }}</strong>
                    <p>{{ item.action }}</p>
                    <span class="muted">负责人：{{ item.owner }}</span>
                  </div>
                </article>
              </div>
              <details data-testid="evolution-generation-info">
                <summary>生成信息</summary>
                <p v-if="aiAnalysis.provider !== 'mock'">服务方 · {{ providerName(aiAnalysis.provider) }}</p>
                <p>{{ aiAnalysis.provider === 'mock' ? '规则版本' : '模型' }} · {{ aiAnalysis.model }}</p>
                <p class="ai-disclaimer">{{ aiAnalysis.disclaimer }}</p>
              </details>
            </template>
            <el-empty
              v-else
              description="点击 大模型 分析生成完整意见"
            />
          </section>
          <div
            v-if="reports.length"
            class="report-list"
          >
            <article
              v-for="report in reports"
              :key="report.id"
              class="report-card"
              :data-testid="`evolution-report-${report.id}`"
            >
              <div class="panel-header">
                <div>
                  <strong>{{ report.title }}</strong>
                  <p class="muted">
                    生成时间 {{ report.generated_at }} · 证据 {{ report.evidence_count }} 条 · {{ report.sections.length }} 个分析章节
                  </p>
                </div>
                <el-tag :type="report.status === 'ready' ? 'success' : report.status === 'failed' ? 'danger' : 'warning'">
                  {{ report.status }}
                </el-tag>
              </div>
              <div class="report-block">
                <h3>关键判断</h3>
                <ul>
                  <li
                    v-for="item in report.key_findings"
                    :key="item"
                  >
                    {{ item }}
                  </li>
                </ul>
              </div>
              <el-collapse
                class="report-sections"
                data-testid="evolution-report-sections"
              >
                <el-collapse-item
                  v-for="section in report.sections"
                  :key="section.id"
                  :title="section.title"
                  :name="section.id"
                >
                  <p>{{ section.content }}</p>
                  <ul>
                    <li
                      v-for="item in section.bullets"
                      :key="item"
                    >
                      {{ item }}
                    </li>
                  </ul>
                </el-collapse-item>
              </el-collapse>
              <div class="report-block">
                <h3>证据说明</h3>
                <ul>
                  <li
                    v-for="item in report.evidence_notes"
                    :key="item"
                  >
                    {{ item }}
                  </li>
                </ul>
              </div>
              <div class="report-block">
                <h3>后续动作</h3>
                <el-timeline>
                  <el-timeline-item
                    v-for="item in report.action_items"
                    :key="item"
                  >
                    {{ item }}
                  </el-timeline-item>
                </el-timeline>
              </div>
              <div class="report-meta">
                <span>导出状态 {{ report.export_status }}</span>
                <span>报告正文 {{ report.sections.length }} 节</span>
                <span>关键判断 {{ report.key_findings.length }} 条</span>
              </div>
              <el-button
                text
                type="primary"
                :data-testid="`evolution-report-export-${report.id}`"
                @click="exportReport(report)"
              >
                <el-icon><Download /></el-icon>
                <span>导出</span>
              </el-button>
            </article>
          </div>
          <el-empty
            v-else
            description="尚未生成报告"
          />
        </section>
      </div>
    </div>

    <el-drawer
      v-model="eventDrawerVisible"
      title="季度技能证据"
      size="560px"
      data-testid="evolution-event-evidence-drawer"
    >
      <template v-if="evidenceSkill">
        <div class="drawer-event-heading">
          <h3>{{ evidenceSkill.skill }}</h3>
          <el-tag v-if="selectedEvent">{{ changeKindLabel(selectedEvent.change_kind) }}</el-tag>
        </div>
        <el-descriptions :column="2" border class="drawer-event-metrics">
          <el-descriptions-item :label="previousLabel">{{ percent(evidenceSkill.previous_rate) }}</el-descriptions-item>
          <el-descriptions-item :label="currentLabel">{{ percent(evidenceSkill.current_rate) }}</el-descriptions-item>
        </el-descriptions>
        <p v-if="selectedEvent" class="drawer-event-summary">{{ selectedEvent.summary }}</p>
        <el-divider content-position="left">提及该技能的 JD</el-divider>
        <el-alert
          v-if="eventEvidenceError"
          :title="eventEvidenceError"
          type="error"
          :closable="false"
          show-icon
          class="drawer-evidence-error"
        />
        <div v-loading="eventEvidenceLoading" class="drawer-evidence-list">
          <article v-for="item in selectedEvidences" :key="item.id" class="drawer-evidence-card" :data-testid="`evidence-${item.id}`">
            <div class="panel-header">
              <strong>{{ item.title }}</strong>
              <el-tag size="small" :type="item.stance === 'support' ? 'success' : item.stance === 'conflict' ? 'warning' : 'danger'">{{ item.evidence_type_label || 'JD Evidence' }}</el-tag>
            </div>
            <p class="evidence-excerpt">{{ item.excerpt }}</p>
            <div class="drawer-evidence-meta">
              <span v-if="item.period_id">{{ item.period_id }}</span>
              <span>{{ item.company || '企业未标注' }}</span>
              <span>{{ item.source || '来源未标注' }}</span>
              <span>{{ item.date || '发布时间未知' }}</span>
            </div>
            <a v-if="item.source_url" :href="item.source_url" target="_blank" rel="noreferrer" class="source-link">
              <el-icon><View /></el-icon>
              <span>查看原始 JD</span>
            </a>
          </article>
          <el-empty v-if="!eventEvidenceLoading && !eventEvidenceError && !selectedEvidences.length" description="当前事件暂无可展示 Evidence" />
        </div>
      </template>
    </el-drawer>
    <el-dialog
      v-model="normalizationVisible"
      title="岗位归一化与未归属治理"
      width="min(1180px, 94vw)"
      data-testid="role-normalization-dialog"
    >
      <div
        v-loading="normalizationLoading"
        class="normalization-review"
      >
        <div
          v-if="normalizationSummary"
          class="normalization-metrics"
        >
          <span>有效 JD {{ normalizationSummary.total }}</span>
          <span>已归属 {{ normalizationSummary.approved }}</span>
          <span>待审核 {{ normalizationSummary.pending }}</span>
          <span>未归属 JD {{ normalizationSummary.unassigned }}</span>
        </div>
        <el-tabs v-model="normalizationTab" class="normalization-tabs">
          <el-tab-pane name="unassigned">
            <template #label>
              未归属岗位簇（{{ unassignedClusters?.total ?? 0 }}）
            </template>
            <div class="cluster-intro">
              <div>
                <strong>先按岗位簇治理，不逐条处理 JD</strong>
                <p>系统根据标题形成初步聚类，并结合企业、来源、技能和现有岗位相似度给出建议。所有结论仍需人工确认。</p>
              </div>
              <el-tag type="info" effect="plain">当前展示 {{ unassignedClusters?.items.length ?? 0 }} / {{ unassignedClusters?.total ?? 0 }} 个岗位簇</el-tag>
            </div>
            <div class="cluster-toolbar">
              <el-input
                v-model="clusterKeyword"
                clearable
                placeholder="搜索岗位名称、技能或相似岗位"
                data-testid="unassigned-cluster-search"
              />
              <el-select v-model="clusterAction" data-testid="unassigned-cluster-filter">
                <el-option label="全部建议" value="all" />
                <el-option label="建议新建岗位" value="create_candidate" />
                <el-option label="建议映射已有岗位" value="map_existing" />
                <el-option label="继续观察" value="collect_more" />
                <el-option label="建议排除" value="exclude" />
              </el-select>
            </div>
            <div class="cluster-summary-row">
              <span>新岗位候选 {{ unassignedClusters?.action_counts.create_candidate ?? 0 }}</span>
              <span>建议映射 {{ unassignedClusters?.action_counts.map_existing ?? 0 }}</span>
              <span>继续观察 {{ unassignedClusters?.action_counts.collect_more ?? 0 }}</span>
              <span>建议排除 {{ unassignedClusters?.action_counts.exclude ?? 0 }}</span>
            </div>
            <div v-if="filteredUnassignedClusters.length" class="unassigned-cluster-list" data-testid="unassigned-cluster-list">
              <article v-for="cluster in filteredUnassignedClusters" :key="cluster.cluster_id" class="unassigned-cluster-card">
                <header>
                  <div>
                    <h4>{{ cluster.representative_title }}</h4>
                    <p v-if="cluster.title_variants.length > 1">包含：{{ cluster.title_variants.join('、') }}</p>
                  </div>
                  <el-tag :type="clusterActionMeta[cluster.recommended_action].type" effect="light">
                    {{ clusterActionMeta[cluster.recommended_action].label }}
                  </el-tag>
                </header>
                <div class="cluster-stat-grid">
                  <div><strong>{{ cluster.jd_count }}</strong><span>有效 JD</span></div>
                  <div><strong>{{ cluster.company_count }}</strong><span>独立企业</span></div>
                  <div><strong>{{ cluster.source_count }}</strong><span>数据来源</span></div>
                  <div><strong>{{ Math.round(cluster.similarity * 100) }}%</strong><span>最高相似度</span></div>
                </div>
                <div class="cluster-recommendation">
                  <span>{{ cluster.recommendation }}</span>
                  <span v-if="cluster.closest_role_name" class="closest-role">最相似：{{ cluster.closest_role_name }}</span>
                </div>
                <div class="cluster-skills">
                  <el-tag v-for="skill in cluster.top_skills" :key="skill" size="small" effect="plain">{{ skill }}</el-tag>
                  <span v-if="!cluster.top_skills.length">暂无稳定技能标签</span>
                </div>
                <details class="cluster-samples">
                  <summary>查看代表 JD（{{ cluster.sample_jds.length }}）</summary>
                  <div v-for="sample in cluster.sample_jds" :key="sample.record_id" class="cluster-sample-row">
                    <strong>{{ sample.title }}</strong>
                    <span>{{ sample.company }} · {{ sample.source }} · {{ sample.published_at ?? '日期未知' }}</span>
                  </div>
                  <el-empty v-if="!cluster.sample_jds.length" description="暂无代表 JD" :image-size="48" />
                </details>
              </article>
            </div>
            <el-empty v-else description="没有符合筛选条件的未归属岗位簇" />
          </el-tab-pane>
          <el-tab-pane name="pending">
            <template #label>
              待审核映射（{{ normalizationSummary?.pending ?? 0 }}）
            </template>
            <el-table
              :data="assignmentCandidates"
              max-height="520"
              empty-text="暂无待审核岗位归属"
              data-testid="role-assignment-table"
            >
              <el-table-column prop="raw_title" label="原始岗位名称" min-width="210" />
              <el-table-column prop="role_name" label="候选标准岗位" min-width="180" />
              <el-table-column label="置信度" width="100">
                <template #default="{ row }">{{ Math.round(row.confidence * 100) }}%</template>
              </el-table-column>
              <el-table-column label="操作" width="170" fixed="right">
                <template #default="{ row }">
                  <el-button size="small" type="primary" @click="reviewAssignment(row, 'approved')">通过并沉淀别名</el-button>
                  <el-button size="small" text type="danger" @click="reviewAssignment(row, 'rejected')">驳回</el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </div>
    </el-dialog>
  </DataState>
</template>

<style scoped>
.quarter-card-heading { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 6px; }
.quarter-card-heading select { max-width: 100%; color: #244978; background: white; border: 1px solid #d7e2f0; border-radius: 5px; padding: 3px 6px; font: inherit; font-size: 12px; cursor: pointer; }
.sample-card .observed-date-note { color: #955008; }
.coverage-note { margin: 0 0 10px; font-size: 13px; color: #667085; }
.observation-row { width: 100%; display: grid; grid-template-columns: minmax(100px, 1fr) repeat(2, minmax(80px, 24%)); align-items: center; gap: 8px; background: #f8faff; border: 1px solid #e6eaf2; border-radius: 6px; padding: 10px 12px; text-align: right; color: #344563; font: inherit; }
button.observation-row { cursor: pointer; }
button.observation-row:hover { border-color: #88b6ff; }
.observation-row :first-child { text-align: left; overflow-wrap: anywhere; }
.observation-row b { color: #006cff; }
.observation-head { background: transparent; border-color: transparent; color: #667085; font-size: 12px; padding-block: 2px; }

.evolution-page {
  display: grid;
  gap: 16px;
}

.normalization-review {
  min-height: 220px;
}

.normalization-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 22px;
  margin-bottom: 16px;
  padding: 12px 16px;
  color: var(--color-text-secondary);
  background: #f4f7fb;
  border: 1px solid #e6eaf2;
  border-radius: 8px;
}

.normalization-tabs {
  margin-top: 4px;
}

.cluster-intro,
.cluster-toolbar,
.cluster-summary-row,
.unassigned-cluster-card header,
.cluster-recommendation {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.cluster-intro {
  margin-bottom: 14px;
  padding: 14px 16px;
  border: 1px solid #d8e7ff;
  border-radius: 8px;
  background: linear-gradient(110deg, rgba(0, 108, 255, 0.07), rgba(0, 185, 239, 0.03));
}

.cluster-intro p,
.unassigned-cluster-card p {
  margin: 4px 0 0;
  color: var(--color-text-secondary);
  font-size: 13px;
}

.cluster-toolbar {
  margin-bottom: 12px;
}

.cluster-toolbar .el-input {
  max-width: 520px;
}

.cluster-toolbar .el-select {
  width: 210px;
}

.cluster-summary-row {
  justify-content: flex-start;
  flex-wrap: wrap;
  margin-bottom: 14px;
  color: var(--color-text-secondary);
  font-size: 13px;
}

.unassigned-cluster-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  max-height: 540px;
  overflow: auto;
  padding: 1px 4px 8px 1px;
}

.unassigned-cluster-card {
  padding: 16px;
  border: 1px solid #e2e8f2;
  border-radius: 9px;
  background: #fff;
}

.unassigned-cluster-card h4 {
  margin: 0;
  color: #172b4d;
  font-size: 16px;
}

.cluster-stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin: 14px 0;
}

.cluster-stat-grid div {
  display: grid;
  gap: 2px;
  padding: 9px;
  border-radius: 7px;
  background: #f7f9fc;
}

.cluster-stat-grid strong {
  color: #172b4d;
  font-size: 17px;
}

.cluster-stat-grid span,
.cluster-skills > span,
.closest-role,
.cluster-sample-row span {
  color: var(--color-text-secondary);
  font-size: 12px;
}

.cluster-recommendation {
  align-items: flex-start;
  padding: 10px 12px;
  border-left: 3px solid #006cff;
  background: rgba(0, 108, 255, 0.04);
  font-size: 13px;
}

.cluster-skills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 12px;
}

.cluster-samples {
  margin-top: 12px;
  border-top: 1px solid #edf0f5;
  padding-top: 10px;
}

.cluster-samples summary {
  cursor: pointer;
  color: #006cff;
  font-size: 13px;
}

.cluster-sample-row {
  display: grid;
  gap: 3px;
  padding: 9px 0;
  border-bottom: 1px dashed #edf0f5;
  font-size: 13px;
}

@media (max-width: 900px) {
  .unassigned-cluster-list {
    grid-template-columns: 1fr;
  }

  .cluster-toolbar,
  .cluster-intro {
    align-items: stretch;
    flex-direction: column;
  }

  .cluster-toolbar .el-input,
  .cluster-toolbar .el-select {
    width: 100%;
    max-width: none;
  }
}

.evolution-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
}

.toolbar-overview {
  display: grid;
  gap: 8px;
  min-width: 0;
}

.toolbar-overview h2 {
  margin: 0;
  font-size: 26px;
  line-height: 1.15;
}

.scope-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.scope-chip {
  border: 1px solid rgba(0, 108, 255, 0.12);
  border-radius: 999px;
  padding: 5px 12px;
  color: #4b5b76;
  background: rgba(0, 108, 255, 0.04);
  font-size: 12px;
}

.toolbar-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.temporal-basis-panel {
  display: grid;
  gap: 14px;
}

.temporal-basis-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.basis-stat {
  display: grid;
  gap: 5px;
  padding: 14px;
  border: 1px solid #e6eaf2;
  border-radius: 8px;
  background: linear-gradient(145deg, #fff, #f7faff);
}

.basis-stat span,
.basis-stat small {
  color: #667085;
}

.basis-stat strong {
  color: #172b4d;
  font-size: 22px;
}

.filter-trigger {
  height: 40px;
  padding: 0 16px;
  border-radius: 12px;
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.06);
}

.filter-trigger :deep(.el-icon) {
  margin-left: 8px;
}

.filter-dropdown-panel {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.filter-panel-heading {
  grid-column: 1 / -1;
  display: grid;
  gap: 4px;
  padding-bottom: 4px;
}

.filter-panel-heading strong {
  color: var(--color-text-primary);
  font-size: 15px;
}

.filter-panel-heading span {
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}

.filter-field {
  display: grid;
  gap: 6px;
}

.filter-field.is-full {
  grid-column: 1 / -1;
}

.filter-field label {
  color: #667085;
  font-size: 12px;
  font-weight: 600;
}

.filter-select {
  width: 100%;
}

.evolution-page :deep(.el-select__wrapper) {
  min-height: 34px;
  background: #f4f8ff;
  box-shadow: 0 0 0 1px #e6eaf2 inset;
}

.evolution-page :deep(.el-select__wrapper:hover),
.evolution-page :deep(.el-select__wrapper.is-focused) {
  box-shadow: 0 0 0 1px rgba(0, 108, 255, 0.46) inset;
}

.evolution-page :deep(.el-select__selected-item),
.evolution-page :deep(.el-select__placeholder),
.evolution-page :deep(.el-select .el-input__inner) {
  color: var(--color-text-primary);
}

.evolution-page :deep(.el-select__caret) {
  color: var(--color-text-secondary);
}

.evolution-page :deep(.el-table) {
  --el-table-bg-color: transparent;
  --el-table-tr-bg-color: transparent;
  --el-table-header-bg-color: #f8fafc;
  --el-table-row-hover-bg-color: #f4f8ff;
  --el-table-border-color: rgba(16, 24, 40, 0.08);
  --el-table-text-color: var(--color-text-primary);
  --el-table-header-text-color: #667085;
  background: transparent;
  color: var(--color-text-primary);
}

.evolution-page :deep(.el-table th.el-table__cell),
.evolution-page :deep(.el-table td.el-table__cell) {
  border-bottom-color: rgba(16, 24, 40, 0.08);
  background: transparent;
}

.evolution-page :deep(.el-table th.el-table__cell) {
  background: #f8fafc;
}

.evolution-page :deep(.el-table__inner-wrapper::before) {
  background: rgba(16, 24, 40, 0.08);
}

:global(.evolution-filter-popper) {
  padding: 16px;
  border: 1px solid rgba(0, 108, 255, 0.12);
  border-radius: 16px;
  box-shadow: 0 18px 44px rgba(15, 23, 42, 0.12);
}

.evolution-page :deep(.el-descriptions__body) {
  background: transparent;
}

.evolution-page :deep(.el-descriptions__cell) {
  border-color: rgba(16, 24, 40, 0.08);
  color: var(--color-text-primary);
  background: #f8fafc;
}

.evolution-page :deep(.el-descriptions__label.el-descriptions__cell) {
  color: #667085;
  background: #f8fafc;
}

.evolution-page :deep(.el-empty__description p) {
  color: var(--color-text-secondary);
}

.trend-skill-select {
  width: 168px;
}

.timeline-granularity-select {
  width: 184px;
}

.change-filter-select {
  width: 112px;
}

.detail-switcher {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 18px;
  background: #f8fbff;
}

.detail-switcher .eyebrow {
  display: block;
  margin-bottom: 5px;
}

.detail-view-select {
  width: 280px;
}

.detail-single-grid {
  display: grid;
  gap: 16px;
}

.event-collapse {
  border-top: 1px solid #e5ebf3;
}

.event-collapse :deep(.el-collapse-item__header) {
  min-height: 68px;
  height: auto;
  padding: 8px 2px;
  border-bottom: 1px solid #e5ebf3;
  color: var(--color-text-primary);
  background: transparent;
  line-height: 1.35;
}

.event-collapse :deep(.el-collapse-item__header:hover) {
  color: var(--color-primary);
}

.event-collapse :deep(.el-collapse-item__wrap) {
  border-bottom: 1px solid #e5ebf3;
  background: #f8fbff;
}

.event-collapse :deep(.el-collapse-item__content) {
  padding: 14px 10px 16px 2px;
}

.event-summary {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-right: 8px;
}

.event-summary-main {
  min-width: 0;
  display: block;
}

.event-summary-main strong,
.event-summary-main small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-summary-main strong {
  color: var(--color-text-primary);
  font-size: 14px;
}

.event-summary-main small {
  margin-top: 5px;
  color: var(--color-text-secondary);
  font-size: 12px;
}

.event-summary-meta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.event-detail-summary {
  margin: 12px 0 0;
  color: var(--color-text-secondary);
  line-height: 1.7;
}

.overview-alert {
  margin-bottom: 14px;
}

.overview-status,
.trend-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.overview-content-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(380px, 0.9fr);
  gap: 16px;
  align-items: stretch;
}

.overview-content-grid .change-count-grid {
  margin-top: 0;
}

.sample-comparison-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.sample-card {
  display: grid;
  gap: 6px;
  padding: 14px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #f8fafc;
}

.sample-card.current {
  border-color: rgba(0, 108, 255, 0.24);
  background: rgba(0, 108, 255, 0.04);
}

.sample-card span,
.sample-card small {
  color: var(--color-text-secondary);
}

.sample-card strong {
  color: var(--color-text-primary);
  font-size: 22px;
}

.change-count-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 12px;
}

.change-count-card {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 68px;
  overflow: hidden;
  padding: 12px 16px 12px 18px;
  border: 1px solid rgba(23, 43, 77, 0.07);
  border-radius: 8px;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.96), var(--change-soft));
  box-shadow: 0 4px 14px rgba(23, 43, 77, 0.04);
}

.change-count-card::before {
  position: absolute;
  top: 12px;
  bottom: 12px;
  left: 0;
  width: 3px;
  border-radius: 0 4px 4px 0;
  background: var(--change-color);
  content: '';
}

.change-count-card.is-add {
  --change-color: #16b364;
  --change-soft: rgba(22, 179, 100, 0.08);
}

.change-count-card.is-enhance {
  --change-color: #006cff;
  --change-soft: rgba(0, 108, 255, 0.08);
}

.change-count-card.is-decrease {
  --change-color: #f79009;
  --change-soft: rgba(247, 144, 9, 0.08);
}

.change-count-card.is-remove {
  --change-color: #f04438;
  --change-soft: rgba(240, 68, 56, 0.07);
}

.change-count-label {
  color: var(--color-text-secondary);
  font-size: 13px;
  font-weight: 600;
}

.change-count-card strong {
  color: var(--change-color);
  font-size: 26px;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.comparison-collapse {
  margin-top: 12px;
  border-top: 1px solid rgba(16, 24, 40, 0.08);
  border-bottom: 0;
}

.comparison-collapse :deep(.el-collapse-item__header) {
  height: 44px;
  border-bottom: 1px solid rgba(16, 24, 40, 0.08);
  color: var(--color-text-primary);
  background: transparent;
  font-size: 13px;
  font-weight: 650;
}

.comparison-collapse :deep(.el-collapse-item__header:hover) {
  color: var(--color-primary);
}

.comparison-collapse :deep(.el-collapse-item__wrap) {
  border-bottom: 1px solid rgba(16, 24, 40, 0.08);
  background: #f8fafc;
}

.comparison-collapse :deep(.el-collapse-item__content) {
  padding: 14px 4px;
}

.detail-grid :deep(.el-table) {
  min-height: 280px;
}

.segment-objective-summary {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid rgba(22, 179, 100, 0.16);
  border-radius: 8px;
  background: rgba(22, 179, 100, 0.055);
}

.segment-objective-summary span {
  flex-shrink: 0;
  padding: 4px 8px;
  border-radius: 6px;
  color: #087a44;
  background: rgba(22, 179, 100, 0.12);
  font-size: 12px;
  font-weight: 700;
}

.segment-objective-summary p {
  margin: 0;
  color: var(--color-text-primary);
  font-size: 13px;
  line-height: 1.6;
}

.metric-note {
  margin-top: 14px;
  border: 1px solid rgba(0, 108, 255, 0.12);
  border-radius: 8px;
  background: rgba(0, 108, 255, 0.035);
}

.metric-note summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 14px;
  color: var(--color-text-primary);
  cursor: pointer;
  list-style: none;
}

.metric-note summary::-webkit-details-marker {
  display: none;
}

.metric-note summary::after {
  flex-shrink: 0;
  color: var(--color-primary);
  content: '展开';
  font-size: 12px;
}

.metric-note[open] summary::after {
  content: '收起';
}

.metric-note summary span {
  font-size: 13px;
  font-weight: 650;
}

.metric-note summary small {
  flex: 1;
  color: var(--color-text-secondary);
  font-size: 12px;
  text-align: right;
}

.metric-note p {
  margin: 0;
  padding: 0 14px 14px;
  color: var(--color-text-secondary);
  font-size: 13px;
  line-height: 1.75;
}

.tag-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.mb-8 {
  margin-bottom: 8px;
}

.event-list,
.report-list,
.cause-list {
  display: grid;
  gap: 12px;
}

.compact-event-list {
  max-height: 320px;
  overflow: auto;
  padding-right: 4px;
}

.compact-event-card {
  display: grid;
  width: 100%;
  gap: 8px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 12px 14px;
  color: inherit;
  background: #f8fafc;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.18s ease, background 0.18s ease;
}

.compact-event-card:hover,
.compact-event-card:focus-visible {
  border-color: rgba(0, 108, 255, 0.42);
  background: rgba(0, 108, 255, 0.04);
  outline: none;
}

.event-card-heading,
.event-weight-change,
.event-card-meta {
  display: flex;
  align-items: center;
  gap: 8px;
}

.event-card-heading {
  justify-content: space-between;
}

.event-weight-change {
  color: var(--color-text-primary);
  font-size: 14px;
}

.event-weight-change span,
.event-card-meta {
  color: var(--color-text-secondary);
}

.event-card-meta {
  font-size: 12px;
}

.detail-toggle {
  width: 100%;
  margin-top: 12px;
}

.drawer-event-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.drawer-event-heading h3 {
  margin: 4px 0 0;
  color: var(--color-text-primary);
  font-size: 20px;
}

.drawer-event-summary,
.evidence-excerpt {
  color: var(--color-text-secondary);
  line-height: 1.7;
}

.drawer-evidence-list {
  display: grid;
  gap: 12px;
}

.drawer-evidence-card {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 14px;
  background: #f8fafc;
}

.drawer-evidence-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  color: var(--color-text-secondary);
  font-size: 12px;
}

.source-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  color: var(--color-primary);
  font-size: 13px;
  text-decoration: none;
}

.event-card,
.report-card,
.cause-card {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 14px;
  background: #f8fafc;
}

.event-actions {
  display: flex;
  gap: 12px;
  margin-top: 12px;
}

.lineage-node {
  display: flex;
  align-items: center;
  gap: 8px;
}

.lineage-node > div {
  display: grid;
  gap: 4px;
}

.lineage-node small {
  color: var(--color-text-secondary);
  line-height: 1.5;
}

.lineage-edges {
  display: grid;
  gap: 8px;
}

.lineage-edge {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 12px;
  border: 1px dashed var(--color-border);
  border-radius: 8px;
  background: #fafcff;
}

.report-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 10px;
  color: var(--color-text-secondary);
  font-size: 12px;
}

.report-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.ai-panel {
  margin-bottom: 14px;
  border: 1px solid rgba(26, 209, 255, 0.2);
  border-radius: 8px;
  padding: 14px;
  background:
    linear-gradient(135deg, rgba(0, 108, 255, 0.07), rgba(115, 87, 255, 0.05)),
    #f6f8fc;
}

.ai-panel-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.ai-panel h3 {
  margin: 0 0 6px;
  font-size: 15px;
}

.ai-state {
  padding: 4px 0;
}

.ai-opinion {
  margin: 0;
  color: var(--color-text-primary);
  line-height: 1.75;
}

.ai-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 12px 0;
}

.ai-meta span {
  border: 1px solid #edf0f5;
  border-radius: 999px;
  padding: 4px 10px;
  color: #667085;
  background: #f6f8fc;
  font-size: 12px;
}

.ai-insight-list {
  display: grid;
  gap: 10px;
}

.ai-insight {
  border: 1px solid #edf0f5;
  border-radius: 8px;
  padding: 12px;
  background: #f8fafc;
}

.ai-insight p,
.ai-recommendation p {
  margin: 0;
  color: var(--color-text-secondary);
  line-height: 1.65;
}

.ai-warning-block {
  border-color: rgba(255, 159, 67, 0.22);
  background: rgba(255, 159, 67, 0.06);
}

.ai-recommendations {
  display: grid;
  gap: 8px;
  margin-top: 12px;
}

.ai-recommendation {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 10px;
  align-items: flex-start;
  border: 1px solid #edf0f5;
  border-radius: 8px;
  padding: 10px;
  background: #fafcff;
}

.ai-disclaimer {
  margin: 12px 0 0;
  color: var(--color-warning);
  font-size: 12px;
  line-height: 1.6;
}

.report-block {
  margin-top: 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 12px 14px;
  background: #fafcff;
}

.report-block h3 {
  margin: 0 0 8px;
  font-size: 14px;
}

.report-block ul,
.report-sections ul {
  margin: 8px 0 0;
  padding-left: 18px;
  color: var(--color-text-secondary);
  line-height: 1.7;
}

.report-sections {
  margin-top: 12px;
  border-color: #edf0f5;
  overflow: hidden;
  background: #fafcff;
}

.report-sections :deep(.el-collapse-item) {
  background: transparent;
}

.report-sections :deep(.el-collapse-item__wrap) {
  border-bottom: 1px solid rgba(16, 24, 40, 0.08);
  background: #ffffff;
}

.report-sections :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 54px;
  border-bottom: 1px solid rgba(16, 24, 40, 0.08);
  padding: 0 14px;
  color: var(--color-text-primary);
  background: #f8fafc;
  font-weight: 700;
  line-height: 1.4;
}

.report-sections :deep(.el-collapse-item__header:hover) {
  color: var(--color-primary);
  background: #f4f8ff;
}

.report-sections :deep(.el-collapse-item__arrow) {
  color: var(--color-primary);
}

.report-sections :deep(.el-collapse-item__content) {
  padding: 14px;
  color: var(--color-text-primary);
  line-height: 1.7;
  background: transparent;
}

.report-sections :deep(.el-collapse-item__content p) {
  margin: 0;
  color: #475467;
}

@media (max-width: 900px) {
  .temporal-basis-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .evolution-toolbar,
  .detail-switcher {
    align-items: stretch;
    flex-direction: column;
  }

  .toolbar-overview h2 {
    font-size: 22px;
  }

  .toolbar-actions {
    justify-content: flex-start;
    width: 100%;
  }

  .detail-view-select {
    width: 100%;
  }

  .filter-trigger {
    width: 100%;
    justify-content: center;
  }

  .filter-dropdown-panel {
    grid-template-columns: 1fr;
  }

  .trend-skill-select {
    width: min(100%, 220px);
  }

  .overview-content-grid {
    grid-template-columns: 1fr;
  }

  .trend-actions {
    justify-content: flex-start;
  }
}

@media (max-width: 560px) {
  .segment-objective-summary {
    align-items: flex-start;
    flex-direction: column;
    gap: 8px;
  }

  .temporal-basis-grid {
    grid-template-columns: 1fr;
  }
  .event-summary {
    align-items: flex-start;
    flex-direction: column;
    gap: 8px;
    padding: 8px 4px 8px 0;
  }

  .event-summary-main {
    width: 100%;
  }

  .event-summary-meta {
    width: 100%;
  }

  .event-collapse :deep(.el-collapse-item__header) {
    min-height: 92px;
  }

  .event-actions {
    align-items: flex-start;
    flex-direction: column;
    gap: 2px;
  }
}
</style>
