import { apiDelete, apiGet, apiPost, apiPut, mockOrRequest, wait } from './client'
import type { RoleApplication } from '@/types/domain'

export type RoleApplicationPayload = Pick<
  RoleApplication,
  | 'role_name'
  | 'applicant_company'
  | 'applicant_name'
  | 'industry'
  | 'scenario'
  | 'reason'
  | 'responsibilities'
  | 'tech_stacks'
  | 'skill_points'
  | 'evidence_summary'
> & { evidence_count?: number; source_candidate_id?: string | null }

let roleApplications: RoleApplication[] = [
  {
    id: 'app_001',
    role_name: '具身智能数据工程师',
    applicant_company: '星河智能制造',
    applicant_name: '企业管理员',
    industry: '智能制造',
    scenario: '机器人产线数据闭环和仿真评测',
    reason: '企业内部 JD 中已经连续出现数据采集、VLA 评测和 ROS2 数据链路职责，传统数据工程岗位无法覆盖。',
    responsibilities: ['机器人数据采集与清洗', 'VLA 评测集维护', '仿真数据质量分析'],
    tech_stacks: ['机器人中间件', '具身智能模型', '机器人数据工程'],
    skill_points: ['ROS2 通信机制', 'VLA 数据闭环', '仿真数据清洗'],
    evidence_summary: '来自 6 份企业内部 JD、2 个公开招聘样本和 1 份岗位访谈纪要。',
    evidence_count: 9,
    status: 'submitted',
    submitted_at: '2026-07-15 09:20',
  },
]

export async function listRoleApplications(): Promise<RoleApplication[]> {
  return mockOrRequest(async () => {
    await wait()
    return roleApplications
  }, async () => apiGet<RoleApplication[]>('/role-applications'))
}

export async function getRoleApplication(id: string): Promise<RoleApplication> {
  return mockOrRequest(async () => {
    await wait()
    const application = roleApplications.find((item) => item.id === id)
    if (!application) throw new Error('岗位申请不存在')
    return application
  }, async () => apiGet<RoleApplication>(`/role-applications/${id}`))
}

export async function createRoleApplication(payload: RoleApplicationPayload): Promise<RoleApplication> {
  return mockOrRequest(async () => {
    await wait(260)
    const application: RoleApplication = {
      ...payload,
      id: `app_${String(roleApplications.length + 1).padStart(3, '0')}`,
      evidence_count: payload.evidence_count ?? 0,
      status: 'submitted',
      submitted_at: new Date().toLocaleString('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      }),
    }
    roleApplications = [application, ...roleApplications]
    return application
  }, async () => apiPost<RoleApplication>('/role-applications', payload))
}

export async function updateRoleApplication(id: string, payload: RoleApplicationPayload): Promise<RoleApplication> {
  return mockOrRequest(async () => {
    await wait(220)
    const existing = roleApplications.find((item) => item.id === id)
    if (!existing) throw new Error('岗位申请不存在')
    if (existing.status === 'approved') throw new Error('已通过的申请不能重新编辑')
    const updated: RoleApplication = {
      ...existing,
      ...payload,
      evidence_count: payload.evidence_count ?? 0,
      status: 'submitted',
      reviewer: undefined,
      review_note: undefined,
      graph_id: null,
      submitted_at: new Date().toLocaleString('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      }),
    }
    roleApplications = [updated, ...roleApplications.filter((item) => item.id !== id)]
    return updated
  }, async () => apiPut<RoleApplication>(`/role-applications/${id}`, payload))
}

export async function deleteRoleApplication(id: string): Promise<{ id: string; deleted: boolean }> {
  return mockOrRequest(async () => {
    await wait(160)
    const existing = roleApplications.find((item) => item.id === id)
    if (!existing) throw new Error('岗位申请不存在')
    if (existing.status === 'approved') throw new Error('已通过的申请不能删除')
    roleApplications = roleApplications.filter((item) => item.id !== id)
    return { id, deleted: true }
  }, async () => apiDelete<{ id: string; deleted: boolean }>(`/role-applications/${id}`))
}

export async function updateRoleApplicationStatus(id: string, status: RoleApplication['status'], reviewNote?: string): Promise<RoleApplication> {
  return mockOrRequest(async () => {
    await wait(180)
    roleApplications = roleApplications.map((item) => item.id === id ? { ...item, status, reviewer: '专家管理员', review_note: reviewNote } : item)
    return roleApplications.find((item) => item.id === id) ?? roleApplications[0]
  }, async () => apiPost<RoleApplication>(`/role-applications/${id}/${status === 'needs_evidence' ? 'request-evidence' : status === 'approved' ? 'approve' : status === 'rejected' ? 'reject' : 'submit'}`, reviewNote ? { review_note: reviewNote } : undefined))
}

export interface RoleApplicationEvent {
  id: string
  action: string
  prior_status: string | null
  next_status: string
  actor_name: string
  actor_role: string
  note: string | null
  created_at: string
  submission_snapshot: RoleApplication | null
}

export async function listRoleApplicationHistory(id: string): Promise<RoleApplicationEvent[]> {
  return mockOrRequest(async () => [], async () => apiGet<RoleApplicationEvent[]>(`/role-applications/${id}/history`))
}
