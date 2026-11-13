import { apiGet, apiPost, mockOrRequest, wait } from './client'
import { emergingRoles, evidences } from '@/mocks/mockData'
import { emergingRoleAgentAnalysis } from '@/mocks/emergingRoleAgentAnalysis'
import type { PageResult } from '@/types/api'
import type {
  EmergingRole,
  EmergingRoleAgentAnalysis,
  EmergingRoleRecruitmentEvidence,
  Evidence,
} from '@/types/domain'

function toItems<T>(value: PageResult<T> | T[]): T[] {
  return Array.isArray(value) ? value : value.items
}

export async function listEmergingRoles(): Promise<EmergingRole[]> {
  return mockOrRequest(async () => {
    await wait()
    return emergingRoles
  }, async () => toItems(await apiGet<PageResult<EmergingRole> | EmergingRole[]>('/emerging-roles')))
}

export async function getEmergingRole(id: string): Promise<EmergingRole> {
  return mockOrRequest(async () => {
    await wait()
    return emergingRoles.find((role) => role.id === id) ?? emergingRoles[0]
  }, async () => apiGet<EmergingRole>(`/emerging-roles/${id}`))
}

export async function getEmergingRoleEvidences(id: string): Promise<Evidence[]> {
  return mockOrRequest(async () => {
    await wait()
    return evidences
  }, async () => toItems(await apiGet<PageResult<Evidence> | Evidence[]>(`/emerging-roles/${id}/evidences`)))
}

export async function getEmergingRoleAgentAnalysis(id: string): Promise<EmergingRoleAgentAnalysis> {
  return mockOrRequest(async () => {
    await wait()
    return { ...emergingRoleAgentAnalysis, candidate_id: id }
  }, async () => apiGet<EmergingRoleAgentAnalysis>(`/emerging-roles/${id}/agent-analysis`))
}

export async function getEmergingRoleRecruitmentEvidence(id: string): Promise<EmergingRoleRecruitmentEvidence> {
  return mockOrRequest(async () => {
    await wait()
    return {
      schema_version: 'emerging-role-recruitment-evidence.v2',
      role_id: id,
      role_name: emergingRoles.find((role) => role.id === id)?.name ?? '新岗位',
      company_count: 2,
      undisclosed_company_jd_count: 0,
      jd_count: 2,
      direct_jd_count: 0,
      related_jd_count: 2,
      evidence_gap: '演示数据中暂无同名直接招聘 JD，以下为能力关联记录。',
      statistics: {
        scope: 'related_evidence', scope_label: '能力关联招聘证据', first_observed_at: '2025-12-12', last_observed_at: '2026-04-07',
        company_count: 2, jd_count: 2, source_count: 2, average_match_score: 0.385, future_date_count: 0, missing_date_count: 0,
        recent_180d_count: 1, previous_180d_count: 1, growth_rate: 0,
        metric_note: '以上数字仅统计当前召回的能力关联招聘证据；首次观察日期不是岗位诞生日期，企业数不是全市场总量。',
      },
      companies: [
        { name: '字节跳动', jd_count: 1, first_published_at: '2025-12-12', latest_published_at: '2025-12-12', source_count: 1, average_match_score: 0.41, association_types: ['capability_related'], posting_ids: ['doc_demo_1'] },
        { name: '深圳虾皮信息科技有限公司', jd_count: 1, first_published_at: '2026-04-07', latest_published_at: '2026-04-07', source_count: 1, average_match_score: 0.36, association_types: ['capability_related'], posting_ids: ['doc_demo_2'] },
      ],
      job_postings: [
        {
          id: 'doc_demo_1', title: 'AI训练数据与评测专家', normalized_title: 'AI训练数据与评测专家', company: '字节跳动', source: '企业招聘官网', source_domain: null, source_url: null, published_at: '2025-12-12', date_status: 'valid', city: '北京',
          salary: null, normalized_salary: null, education: null, normalized_education: null, experience: null, experience_label: null, recruitment_type: null, industry: null,
          responsibilities: ['建设大模型训练数据并完成模型评测。'], requirements: ['具备数据生产与评测经验。'], capabilities: ['数据清洗', '模型评测', '评估集建设'], excerpt: '建设训练数据并完成模型评测。',
          raw_text: '岗位：AI训练数据与评测专家', association_type: 'capability_related', match_score: 0.41, match_dimensions: { name: 0.22, responsibility: 0.46, capability: 0.51 }, quality_score: null, compliance_status: null,
        },
        {
          id: 'doc_demo_2', title: 'AI数据运营工程师', normalized_title: 'AI数据运营工程师', company: '深圳虾皮信息科技有限公司', source: '国家大学生就业服务平台', source_domain: null, source_url: null, published_at: '2026-04-07', date_status: 'valid', city: '上海',
          salary: null, normalized_salary: null, education: null, normalized_education: null, experience: null, experience_label: null, recruitment_type: null, industry: null,
          responsibilities: ['建立多模态数据标注与质量闭环。'], requirements: ['可使用 Python 完成数据清洗。'], capabilities: ['Python', '数据清洗'], excerpt: '建立多模态数据标注与质量闭环。',
          raw_text: '岗位：AI数据运营工程师', association_type: 'capability_related', match_score: 0.36, match_dimensions: { name: 0.28, responsibility: 0.42, capability: 0.39 }, quality_score: null, compliance_status: null,
        },
      ],
      matching_policy: '岗位名称、职责描述、岗位能力三维召回。',
    }
  }, async () => apiGet<EmergingRoleRecruitmentEvidence>(`/emerging-roles/${id}/recruitment-evidence`))
}

export async function reviewEmergingRole(id: string, payload: { status: 'approved' | 'rejected'; note?: string }) {
  return mockOrRequest(async () => {
    await wait(180)
    return { id, ...payload }
  }, async () => apiPost(`/emerging-roles/${id}/review`, payload))
}
