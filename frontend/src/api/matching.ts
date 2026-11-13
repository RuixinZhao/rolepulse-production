import { apiGet, apiPost, mockOrRequest, wait } from './client'
import { jobSummaries, matchResult, versionComparisonResult } from '@/mocks/mockData'
import type { JobSummary, MatchRanking, MatchResult, VersionComparisonResult } from '@/types/domain'

export interface CreateMatchPayload {
  resume_id: string
  job_id: string
  job_version_id?: string
  target_level?: string
  industry?: string
  region?: string
  dataset_scope?: {
    industries: string[]
    regions: string[]
    include_emerging_roles: boolean
    include_knowledge_graph: boolean
    include_historical_benchmarks: boolean
  }
}

export type RankMatchesPayload = Omit<CreateMatchPayload, 'job_id' | 'job_version_id'> & { limit?: number }

export async function listMatchingJobs(): Promise<JobSummary[]> {
  return mockOrRequest(async () => jobSummaries, async () => apiGet<JobSummary[]>('/matches/jobs'))
}

const mockRankingNames = [
  '大模型应用工程师',
  'AI Agent 编排工程师',
  '模型评测工程师',
  '具身智能数据工程师',
  '知识图谱工程师',
  '机器人数据工程师',
]

export async function rankMatches(payload: RankMatchesPayload): Promise<MatchRanking> {
  return mockOrRequest(async () => {
    await wait(320)
    const scores = [86.8, 82.4, 78.9, 68.4, 65.7, 61.3]
    return {
      resume_id: payload.resume_id,
      algorithm_version: 'hybrid-match-2.0',
      evaluated_job_count: 36,
      items: mockRankingNames.slice(0, payload.limit ?? 6).map((job_name, index) => ({
        rank: index + 1,
        job_id: index === 3 ? 'role_001' : `role_rank_${index + 1}`,
        job_name,
        job_version_id: index === 3 ? 'role_001_v202607' : `role_rank_${index + 1}_latest`,
        score: scores[index],
        hard_gate_passed: index < 3,
        matched_skill_count: Math.max(2, 8 - index),
        critical_gap_count: index < 3 ? 0 : index - 2,
        top_strength: index % 2 === 0 ? 'project_evidence' : 'development_potential',
      })),
    }
  }, async () => apiPost<MatchRanking>('/matches/rankings', payload))
}

export interface CreateVersionComparisonPayload {
  role_id: string
  previous_version_id: string
  current_version_id: string
  industry?: string
  region?: string
}

export async function createMatch(payload?: CreateMatchPayload): Promise<MatchResult> {
  return mockOrRequest(async () => {
    await wait(280)
    const selectedJob = payload ? jobSummaries.find((job) => job.id === payload.job_id) : undefined
    return {
      ...matchResult,
      match_id: `match_${payload?.job_id ?? '001'}`,
      job_id: payload?.job_id,
      job_version_id: payload?.job_version_id,
      job_name: selectedJob?.name ?? matchResult.job_name,
    }
  }, async () => apiPost<MatchResult>('/matches', payload))
}

export async function getMatch(matchId: string): Promise<MatchResult> {
  return mockOrRequest(async () => {
    await wait(140)
    return matchResult
  }, async () => apiGet<MatchResult>(`/matches/${matchId}`))
}

export interface MatchExplanation {
  match_id: string
  algorithm_version: string
  formula: string
  raw_score: number
  score: number
  hard_gate_passed: boolean
  dimensions: Array<{ key: string; score: number; weight: number; contribution: number }>
  penalties: string[]
  recommendations: string[]
}

export async function getMatchExplanation(matchId: string): Promise<MatchExplanation> {
  return mockOrRequest(async () => ({
    match_id: matchId,
    algorithm_version: 'hybrid-match-2.0',
    formula: '七维加权评分；硬性必备技能缺失时总分上限为 59',
    raw_score: matchResult.score,
    score: matchResult.score,
    hard_gate_passed: true,
    dimensions: Object.entries(matchResult.dimensions).map(([key, score]) => ({ key, score, weight: 0, contribution: 0 })),
    penalties: matchResult.critical_gaps,
    recommendations: matchResult.recommendations,
  }), async () => apiGet<MatchExplanation>(`/matches/${matchId}/explanation`))
}

export async function getMatchGraphOverlay(matchId: string): Promise<{ nodes: unknown[]; edges: unknown[] }> {
  return mockOrRequest(async () => ({ nodes: [], edges: [] }), async () => apiGet<{ nodes: unknown[]; edges: unknown[] }>(`/matches/${matchId}/graph-overlay`))
}

export async function createVersionComparison(payload: CreateVersionComparisonPayload): Promise<VersionComparisonResult> {
  return mockOrRequest(async () => {
    await wait(220)
    return {
      ...versionComparisonResult,
      role_id: payload.role_id,
      previous_version: payload.previous_version_id,
      current_version: payload.current_version_id,
    }
  }, async () => apiPost<VersionComparisonResult>('/matches/version-comparison', payload))
}
