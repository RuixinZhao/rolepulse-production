import { apiGet, apiPost, mockOrRequest, wait } from './client'
import { emergingRoles, evidences, evolutionVersions, jobDetail, jobSummaries } from '@/mocks/mockData'
import { getEmergingRole, getEmergingRoleRecruitmentEvidence } from '@/api/emergingRoles'
import type { Evidence, EmergingRole, EmergingRoleRecruitmentEvidence, JobDetail, JobSummary, JobVersionSummary, Skill } from '@/types/domain'

export async function listJobs(): Promise<JobSummary[]> {
  return mockOrRequest(async () => {
    await wait()
    return jobSummaries
  }, async () => apiGet<JobSummary[]>('/jobs'))
}

export interface RoleNormalizationSummary {
  total: number
  approved: number
  pending: number
  rejected: number
  unassigned: number
}

export interface RoleAssignmentCandidate {
  assignment_id: string
  record_id: string
  raw_title: string
  normalized_title: string
  role_id: string
  role_name: string
  confidence: number
  assignment_method: string
  audit_status: 'pending' | 'approved' | 'rejected'
  rationale: string
}

export type UnassignedRoleAction = 'map_existing' | 'create_candidate' | 'collect_more' | 'exclude'

export interface UnassignedRoleCluster {
  cluster_id: string
  representative_title: string
  normalized_key: string
  title_variants: string[]
  jd_count: number
  company_count: number
  source_count: number
  companies: string[]
  sources: string[]
  top_skills: string[]
  closest_role_id: string | null
  closest_role_name: string | null
  similarity: number
  recommended_action: UnassignedRoleAction
  recommendation: string
  sample_jds: Array<{
    record_id: string
    title: string
    company: string
    source: string
    published_at: string | null
  }>
}

export interface UnassignedRoleClusterResult {
  items: UnassignedRoleCluster[]
  total: number
  jd_count: number
  action_counts: Partial<Record<UnassignedRoleAction, number>>
}

export async function getRoleNormalizationSummary(): Promise<RoleNormalizationSummary> {
  return mockOrRequest(
    async () => ({ total: 48, approved: 28, pending: 12, rejected: 2, unassigned: 6 }),
    async () => apiGet<RoleNormalizationSummary>('/jobs/normalization/summary'),
  )
}

export async function getRoleAssignmentCandidates(): Promise<RoleAssignmentCandidate[]> {
  return mockOrRequest(
    async () => [],
    async () => apiGet<RoleAssignmentCandidate[]>('/jobs/normalization/candidates'),
  )
}

export async function getUnassignedRoleClusters(): Promise<UnassignedRoleClusterResult> {
  return mockOrRequest(
    async (): Promise<UnassignedRoleClusterResult> => ({
      total: 2,
      jd_count: 9,
      action_counts: { create_candidate: 1, map_existing: 1 },
      items: [
        {
          cluster_id: 'cluster_001', representative_title: '通信网络工程师', normalized_key: '通信网络工程师',
          title_variants: ['通信网络工程师'], jd_count: 7, company_count: 7, source_count: 2,
          companies: ['企业 A', '企业 B'], sources: ['企业官网', '招聘平台'], top_skills: ['通信网络', '网络优化'],
          closest_role_id: null, closest_role_name: null, similarity: 0.42, recommended_action: 'create_candidate',
          recommendation: '跨企业、跨来源重复出现，建议创建新岗位候选', sample_jds: [],
        },
        {
          cluster_id: 'cluster_002', representative_title: 'Java高级开发工程师', normalized_key: 'java开发工程师',
          title_variants: ['Java高级开发工程师'], jd_count: 2, company_count: 2, source_count: 2,
          companies: ['企业 C'], sources: ['企业官网'], top_skills: ['Java', 'Spring'],
          closest_role_id: 'role_backend', closest_role_name: '后端开发工程师', similarity: 0.78, recommended_action: 'map_existing',
          recommendation: '建议映射到“后端开发工程师”', sample_jds: [],
        },
      ],
    }),
    async () => apiGet<UnassignedRoleClusterResult>('/jobs/normalization/unassigned-clusters?limit=300'),
  )
}

export async function reviewRoleAssignment(
  assignmentId: string,
  decision: 'approved' | 'rejected',
  promoteAlias = false,
): Promise<RoleAssignmentCandidate> {
  return mockOrRequest(
    async () => ({ assignment_id: assignmentId, record_id: '', raw_title: '', normalized_title: '', role_id: '', role_name: '', confidence: 1, assignment_method: 'manual', audit_status: decision, rationale: '' }),
    async () => apiPost<RoleAssignmentCandidate>(`/jobs/normalization/assignments/${assignmentId}/review`, { decision, promote_alias: promoteAlias }),
  )
}

export interface JobSearchParams {
  keyword?: string
  stage?: string
  status?: string
}

function filterJobs(jobs: JobSummary[], params: JobSearchParams): JobSummary[] {
  const keyword = params.keyword?.trim().toLocaleLowerCase()
  return jobs.filter((job) => {
    const matchesKeyword = !keyword || job.name.toLocaleLowerCase().includes(keyword)
    const matchesStage = !params.stage || job.stage === params.stage
    const matchesStatus = !params.status || job.status === params.status
    return matchesKeyword && matchesStage && matchesStatus
  })
}

export async function searchJobs(params: JobSearchParams = {}): Promise<JobSummary[]> {
  return mockOrRequest(async () => {
    await wait()
    return filterJobs(jobSummaries, params)
  }, async () => filterJobs(await apiGet<JobSummary[]>('/jobs'), params))
}

export async function getJobDetail(jobId: string): Promise<JobDetail> {
  return mockOrRequest(async () => {
    await wait()
    if (jobId === jobDetail.id) return jobDetail
    const role = emergingRoleFallback(jobId)
    if (role) return role
    return jobDetail
  }, async () => {
    try {
      return await apiGet<JobDetail>(`/jobs/${jobId}`)
    } catch {
      const role = await buildEmergingRoleJobDetail(jobId)
      if (role) return role
      throw new Error('Job not found')
    }
  })
}

function toSkill(role: EmergingRole, index: number): Skill {
  const skillName = role.core_skills[index] ?? role.name
  return {
    id: `${role.id}_skill_${index}`,
    name: skillName,
    category: '新岗位能力',
    skill_type: 'skill_point',
    tech_stack: role.name,
    parent_skill: role.most_similar_job?.name ?? '新岗位画像',
    prerequisites: index === 0 ? ['岗位证据'] : [role.core_skills[index - 1] ?? '通用能力'],
    related_tools: role.recruitment_summary?.company_names?.slice(0, 3) ?? [],
    importance: Math.max(0.55, 0.92 - index * 0.06),
    is_must: index < Math.max(1, Math.ceil(role.core_skills.length / 2)),
    frequency: Math.max(0.45, 0.8 - index * 0.08),
    growth_rate: Math.max(0.12, 0.5 - index * 0.05),
    confidence: role.confidence ?? 0.82,
    evidence_count: role.recruitment_summary?.jd_count ?? 0,
  }
}

function toEvidence(role: EmergingRole, recruitment?: EmergingRoleRecruitmentEvidence | null): Evidence[] {
  const postings = recruitment?.job_postings ?? []
  return postings.map((posting, index) => ({
    id: `${role.id}_evidence_${index}`,
    title: posting.title,
    source: posting.source,
    company: posting.company,
    date: posting.published_at ?? '2026-01',
    excerpt: posting.excerpt,
    stance: posting.association_type === 'capability_related' ? 'support' : 'support',
    confidence: posting.match_score,
    role_id: role.id,
    source_url: posting.source_url,
    date_status: posting.date_status,
    evidence_type: posting.association_type === 'direct_title' ? 'same_title_direct' : posting.association_type === 'title_and_capability' ? 'responsibility_related' : 'capability_related',
    evidence_type_label: posting.association_type,
    association_type: posting.association_type,
    match_dimensions: posting.match_dimensions,
    responsibilities: posting.responsibilities,
    requirements: posting.requirements,
    capabilities: posting.capabilities,
  }))
}

function toTechStacks(role: EmergingRole, skills: Skill[]): JobDetail['tech_stacks'] {
  const coverage = Math.min(100, Math.round((skills.reduce((sum, skill) => sum + skill.importance, 0) / Math.max(1, skills.length)) * 100))
  return [{
    name: role.name,
    coverage,
    required_count: skills.filter((skill) => skill.is_must).length,
    missing_count: Math.max(0, role.core_skills.length - skills.filter((skill) => skill.is_must).length),
    status: coverage >= 85 ? 'complete' : coverage >= 60 ? 'partial' : 'weak',
  }]
}

async function buildEmergingRoleJobDetail(jobId: string): Promise<JobDetail | null> {
  try {
    const role = await getEmergingRole(jobId)
    const recruitment = await getEmergingRoleRecruitmentEvidence(role.id).catch(() => null)
    const skills = role.core_skills.map((_, index) => toSkill(role, index))
    const evidencesList = toEvidence(role, recruitment)
    return {
      id: role.id,
      name: role.name,
      status: role.audit_status === 'approved' ? 'active' : 'active',
      stage: role.stage ?? 'emerging',
      confidence: role.confidence ?? 0.85,
      first_seen_at: role.first_seen_at ?? recruitment?.statistics.first_observed_at ?? '2026-01',
      updated_at: role.last_observed_at ?? recruitment?.statistics.last_observed_at ?? '2026-07-01',
      company_count: role.company_count ?? recruitment?.company_count ?? 0,
      jd_count: role.effective_jd_count ?? recruitment?.jd_count ?? 0,
      current_version: 'v2026.07',
      audit_status: role.audit_status ?? 'pending',
      definition: role.recruitment_summary?.evidence_gap
        ? `${role.name} 的新岗位证据主要来自招聘关联样本。`
        : `围绕 ${role.name} 的新岗位画像。`,
      responsibilities: [
        ...(role.recruitment_summary?.company_names ?? []).slice(0, 3).map((company) => `对齐 ${company} 的招聘证据与能力要求`),
        ...role.core_skills.slice(0, 3).map((skill) => `沉淀 ${skill} 相关能力证据`),
      ],
      skills,
      tech_stacks: toTechStacks(role, skills),
      evidences: evidencesList,
    }
  } catch {
    return null
  }
}

function emergingRoleFallback(jobId: string): JobDetail | null {
  const role = emergingRoles.find((item) => item.id === jobId || item.name === jobId)
  if (!role) return null
  const skills = role.core_skills.map((_, index) => toSkill(role, index))
  return {
    id: role.id,
    name: role.name,
    status: 'active',
    stage: role.stage ?? 'emerging',
    confidence: role.confidence ?? 0.85,
    first_seen_at: role.first_seen_at ?? '2026-01',
    updated_at: role.last_observed_at ?? '2026-07-01',
    company_count: role.company_count,
    jd_count: role.effective_jd_count,
    current_version: 'v2026.07',
    audit_status: role.audit_status ?? 'pending',
    definition: `围绕 ${role.name} 的新岗位画像，来源于新岗位雷达的招聘证据与能力聚类。`,
    responsibilities: role.core_skills.map((skill) => `沉淀 ${skill} 相关能力证据`),
    skills,
    tech_stacks: toTechStacks(role, skills),
    evidences: [],
  }
}

export async function getJobEvidences(jobId: string): Promise<Evidence[]> {
  return mockOrRequest(async () => {
    await wait()
    return evidences
  }, async () => apiGet<Evidence[]>(`/jobs/${jobId}/evidences`))
}

export async function getJobVersions(jobId: string): Promise<JobVersionSummary[]> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionVersions
  }, async () => apiGet<JobVersionSummary[]>(`/jobs/${jobId}/versions`))
}

export async function getJobVersion(jobId: string, versionId: string): Promise<JobVersionSummary> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionVersions.find((item) => item.id === versionId) ?? evolutionVersions[0]
  }, async () => apiGet<JobVersionSummary>(`/jobs/${jobId}/versions/${versionId}`))
}
