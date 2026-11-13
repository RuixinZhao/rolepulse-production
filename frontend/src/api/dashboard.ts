import { apiGet, mockOrRequest, wait } from './client'
import { dashboardMetrics, emergingRoles, evidences, tasks, trends } from '@/mocks/mockData'
import type { PageResult } from '@/types/api'
import type { EmergingRole, Evidence, Metric, TaskItem, TrendPoint } from '@/types/domain'

interface DashboardSummary {
  jd_total: number | null
  jd_valid: number | null
  job_count: number
  skill_count: number
  evidence_count: number
  emerging_role_count: number
  pending_review_count: number
  jd_parse_accuracy: number
  resume_parse_accuracy: number
  matching_accuracy: number
  unit_test_coverage: number
  last_updated_at: string
}

export interface DashboardViewModel {
  metrics: Metric[]
  evidenceCount: number
  emergingRoles: EmergingRole[]
  evidences: Evidence[]
  tasks: TaskItem[]
  trends: TrendPoint[]
}

function toItems<T>(value: PageResult<T> | T[]): T[] {
  return Array.isArray(value) ? value : value.items
}

function toMetrics(summary: DashboardSummary): Metric[] {
  return [
    { label: 'JD 总数', value: summary.jd_total ?? '未连接', tone: 'primary' },
    { label: '有效 JD', value: summary.jd_valid ?? '未连接', tone: 'success' },
    { label: '岗位数', value: summary.job_count, tone: 'primary' },
    { label: '技能数', value: summary.skill_count, tone: 'success' },
    { label: '新岗位数', value: summary.emerging_role_count, tone: 'warning' },
    { label: '待审核', value: summary.pending_review_count, tone: 'danger' },
  ]
}

async function getRealDashboardSummary(): Promise<DashboardViewModel> {
  const [summaryResult, trendResult, roleResult, taskResult] = await Promise.allSettled([
    apiGet<DashboardSummary>('/dashboard/summary'),
    apiGet<TrendPoint[]>('/dashboard/trends'),
    apiGet<PageResult<EmergingRole> | EmergingRole[]>('/emerging-roles', { params: { page: 1, page_size: 5 } }),
    apiGet<PageResult<TaskItem> | TaskItem[]>('/tasks', { params: { page: 1, page_size: 5 } }),
  ])

  const roleItems = roleResult.status === 'fulfilled' ? toItems(roleResult.value) : []
  const firstRole = roleItems[0]
  const evidenceItems = firstRole
    ? await apiGet<PageResult<Evidence> | Evidence[]>(`/emerging-roles/${firstRole.id}/evidences`)
      .then(toItems)
      .catch(() => [])
    : []

  if (summaryResult.status !== 'fulfilled' && trendResult.status !== 'fulfilled' && roleResult.status !== 'fulfilled') {
    throw new Error('系统总览数据暂不可用')
  }

  return {
    metrics: summaryResult.status === 'fulfilled' ? toMetrics(summaryResult.value) : [],
    evidenceCount: summaryResult.status === 'fulfilled' ? summaryResult.value.evidence_count : 0,
    emergingRoles: roleItems,
    evidences: evidenceItems,
    tasks: taskResult.status === 'fulfilled' ? toItems(taskResult.value) : [],
    trends: trendResult.status === 'fulfilled' ? trendResult.value : [],
  }
}

export async function getDashboardSummary(): Promise<DashboardViewModel> {
  return mockOrRequest(
    async () => {
      await wait()
      return { metrics: dashboardMetrics, evidenceCount: 32045, emergingRoles, evidences, tasks, trends }
    },
    getRealDashboardSummary,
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
