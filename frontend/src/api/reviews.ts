import { apiGet, apiPost, mockOrRequest, wait } from './client'
import { listRoleApplications } from './roleApplications'
import type { ReviewItem, ReviewStatus } from '@/types/domain'

export async function listReviews(): Promise<ReviewItem[]> {
  return mockOrRequest(async () => {
    await wait()
    const applications = await listRoleApplications()
    const applicationReviews: ReviewItem[] = applications
      .filter((item) => item.status === 'submitted' || item.status === 'needs_evidence')
      .map((item) => ({
        id: `review_${item.id}`,
        title: `${item.role_name} 新增岗位申请`,
        status: item.status === 'needs_evidence' ? 'deferred' : 'pending',
        priority: item.evidence_count >= 8 ? '高' : '中',
        evidence: item.evidence_count,
        type: 'new_role_application',
        source: item.applicant_company,
        submitted_by: item.applicant_name,
        submitted_at: item.submitted_at,
      }))

    return [
      ...applicationReviews,
      { id: 'review_001', title: '具身智能数据工程师发布审核', status: 'pending', priority: '高', evidence: 68, type: 'emerging_role', source: '系统发现', submitted_by: '岗位发现雷达', submitted_at: '2026-07-14 20:30' },
      { id: 'review_002', title: 'AI Agent 编排工程师技能权重调整', status: 'pending', priority: '中', evidence: 42, type: 'skill_change', source: '岗位演化中心', submitted_by: '系统任务', submitted_at: '2026-07-14 18:10' },
      { id: 'review_003', title: '模型评测运营工程师补证请求', status: 'deferred', priority: '中', evidence: 19, type: 'evidence_request', source: '证据门控', submitted_by: '审核智能体', submitted_at: '2026-07-14 17:40' },
    ]
  }, async () => apiGet<ReviewItem[]>('/reviews'))
}

export async function updateReviewStatus(reviewId: string, status: ReviewStatus, note?: string): Promise<ReviewItem> {
  const action = status === 'approved' ? 'approve' : status === 'rejected' ? 'reject' : status === 'deferred' ? 'defer' : 'request-evidence'
  return mockOrRequest(async () => {
    await wait(160)
    return {
      id: reviewId,
      title: '审核项',
      status,
      priority: '中',
      evidence: 0,
      type: 'evidence_request',
      source: 'Mock',
      submitted_by: '系统',
      submitted_at: new Date().toISOString(),
    } as ReviewItem
  }, async () => apiPost<ReviewItem>(`/reviews/${reviewId}/${action}`, note ? { note } : undefined))
}
