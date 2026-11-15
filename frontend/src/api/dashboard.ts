import { apiGet, mockOrRequest, wait } from './client'
import { dashboardMetrics, emergingRoles, evidences, tasks, trends } from '@/mocks/mockData'
import type { PageResult } from '@/types/api'
import type { EmergingRole, Evidence, Metric, TaskItem, TrendPoint } from '@/types/domain'

export type RadarRole = Pick<EmergingRole,
  'id' | 'name' | 'first_seen_at' | 'last_observed_at' | 'company_count' | 'source_count' | 'effective_jd_count'
> & { display_name?: string; tags?: string[] }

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
  emerging_role_count: number | null
  pending_review_count: number
  radar: RadarSnapshot | null
}

function toItems<T>(value: PageResult<T> | T[]): T[] {
  return Array.isArray(value) ? value : value.items
}

function toMetrics(summary: DashboardSummary): Metric[] {
  return [
    { label: 'JD 总数', value: summary.jd_total ?? '—', tone: 'primary' },
    { label: '有效 JD', value: summary.jd_valid ?? '—', tone: 'success' },
    { label: '在用岗位', value: summary.job_count, tone: 'primary' },
    { label: '技能数', value: summary.skill_count, tone: 'success' },
    { label: '候选新岗位', value: summary.emerging_role_count ?? '—', tone: 'warning' },
    { label: '待审核岗位申请', value: summary.pending_review_count, tone: 'danger' },
  ]
}

export interface DashboardViewModel {
  metrics: Metric[]
  governance: Metric[]
  evidenceTotal: number | null
  evidenceVerbatim: number | null
  radar: RadarSnapshot | null
  tasks: TaskItem[] | null
}

export async function getDashboardSummary(): Promise<DashboardViewModel> {
  return mockOrRequest<DashboardViewModel>(
    () => ({
      metrics: dashboardMetrics, governance: [],
      evidenceTotal: null, evidenceVerbatim: null,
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
        governance: [
          { label: '重复 JD', value: summary.jd_duplicate ?? '—' },
          { label: '企业数', value: summary.jd_company_count ?? '—' },
          { label: '招聘来源数', value: summary.jd_source_count ?? '—' },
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
