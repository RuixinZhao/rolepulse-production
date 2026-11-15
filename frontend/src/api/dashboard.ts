import { apiGet, mockOrRequest, wait } from './client'
import { dashboardMetrics, emergingRoles, evidences, tasks, trends } from '@/mocks/mockData'
import type { PageResult } from '@/types/api'
import type { EmergingRole, Evidence, Metric, TaskItem, TrendPoint } from '@/types/domain'

type RadarRole = Pick<EmergingRole,
  'id' | 'name' | 'first_seen_at' | 'last_observed_at' | 'company_count' | 'source_count' | 'effective_jd_count'
>

interface RadarSnapshot {
  roles: RadarRole[]
  trends: TrendPoint[]
  record_count: number
  cutoff: string
}

interface DashboardSummary {
  jd_total: number | null
  jd_valid: number | null
  jd_duplicate: number | null
  jd_company_count: number | null
  jd_source_count: number | null
  job_count: number
  skill_count: number
  evidence_count: number | null
  evidence_verbatim_count: number | null
  evidence_midpoint_count: number | null
  evidence_scored: number | null
  evidence_average: number | null
  emerging_role_count: number | null
  pending_review_count: number
  radar: RadarSnapshot | null
}

function toItems<T>(value: PageResult<T> | T[]): T[] {
  return Array.isArray(value) ? value : value.items
}

function toMetrics(summary: DashboardSummary): Metric[] {
  return [
    { label: 'JD 总数', value: summary.jd_total ?? '—', trend: '治理库全部记录', tone: 'primary' },
    { label: '有效 JD', value: summary.jd_valid ?? '—', trend: '清洗状态为有效', tone: 'success' },
    { label: '在用岗位', value: summary.job_count, trend: '岗位目录中已启用', tone: 'primary' },
    { label: '技能数', value: summary.skill_count, trend: '技能目录条目', tone: 'success' },
    { label: '候选新岗位', value: summary.emerging_role_count ?? '—', trend: '雷达样本内首次观察', tone: 'warning' },
    { label: '待审核岗位申请', value: summary.pending_review_count, trend: '已提交，等待审核', tone: 'danger' },
  ]
}

export interface DashboardViewModel {
  metrics: Metric[]
  governance: Metric[]
  evidenceAverage: number | null
  evidenceTotal: number | null
  evidenceVerbatim: number | null
  evidenceMidpoint: number | null
  evidenceScored: number | null
  radar: RadarSnapshot | null
  tasks: TaskItem[] | null
}

export async function getDashboardSummary(): Promise<DashboardViewModel> {
  return mockOrRequest<DashboardViewModel>(
    () => ({
      metrics: dashboardMetrics, governance: [], evidenceAverage: null, evidenceScored: null,
      evidenceTotal: null, evidenceVerbatim: null, evidenceMidpoint: null,
      radar: { roles: emergingRoles, trends, record_count: emergingRoles.length, cutoff: '' }, tasks,
    }),
    async () => {
      const [summary, taskItems] = await Promise.all([
        apiGet<DashboardSummary>('/dashboard/summary'),
        apiGet<PageResult<TaskItem> | TaskItem[]>('/tasks', { params: { page: 1, page_size: 5 } })
          .then(toItems).catch(() => null),
      ])
      return {
        metrics: toMetrics(summary), radar: summary.radar, tasks: taskItems,
        evidenceTotal: summary.evidence_count, evidenceVerbatim: summary.evidence_verbatim_count,
        evidenceMidpoint: summary.evidence_midpoint_count,
        evidenceAverage: summary.evidence_average, evidenceScored: summary.evidence_scored,
        governance: [
          { label: '重复 JD', value: summary.jd_duplicate ?? '—', trend: '完全重复或近似重复' },
          { label: '企业数', value: summary.jd_company_count ?? '—', trend: '全部 JD 中的非空企业名去重' },
          { label: '招聘来源数', value: summary.jd_source_count ?? '—', trend: '全部 JD 中已知来源名去重' },
        ],
      }
    },
  )
}

/** Load only the evidence preview needed by the public landing page. */
export async function getDashboardEvidencePreview(): Promise<Evidence[]> {
  return mockOrRequest(
    async () => {
      await wait()
      return evidences.slice(0, 3)
    },
    async () => {
      const roles = toItems(await apiGet<PageResult<EmergingRole> | EmergingRole[]>('/emerging-roles', {
        params: { page: 1, page_size: 1 },
      }))
      const firstRole = roles[0]
      if (!firstRole) return []
      return toItems(await apiGet<PageResult<Evidence> | Evidence[]>(`/emerging-roles/${firstRole.id}/evidences`))
    },
  )
}
