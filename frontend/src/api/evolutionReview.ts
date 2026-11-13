import { apiGet, apiPost, mockOrRequest } from './client'

export interface EvolutionReviewCandidate {
  id: string
  role_id: string
  role_name: string
  skill_name: string
  confidence: number
  status: 'pending' | 'accepted_for_governance' | 'rejected' | 'auto_applied' | 'applying' | 'apply_failed'
  source_run_id: string | null
  graph_id: string | null
  reasons: string[]
  reviewer_name: string | null
  review_note: string | null
  created_at: string
  snapshot: {
    change: { change_label: string; change_kind: string; weight_before: number; weight_after: number; evidence_count: number; company_count: number }
    evidences: Array<{ id: string; title: string; source: string; company: string; date: string; date_status: string; source_url: string | null; excerpt: string }>
    eligible_for_automation: boolean
  }
}

export function listEvolutionReviewCandidates() {
  return mockOrRequest(async () => [], async () => apiGet<EvolutionReviewCandidate[]>('/evolution/review-candidates'))
}

export function decideEvolutionReviewCandidate(id: string, decision: 'accepted_for_governance' | 'rejected', note: string) {
  return mockOrRequest(async () => { throw new Error('演示模式没有可审核的演化候选') }, async () => apiPost<EvolutionReviewCandidate>('/evolution/review-candidates/' + encodeURIComponent(id) + '/decision', { decision, note }))
}

export function retryEvolutionAutoApply(id: string) {
  return mockOrRequest(async () => { throw new Error('演示模式没有可重试的候选') }, async () => apiPost<{ success: boolean; message: string; candidate: EvolutionReviewCandidate }>('/evolution/review-candidates/' + encodeURIComponent(id) + '/retry'))
}
