import { apiDelete, apiGet, apiPost, apiPut, mockOrRequest, wait } from './client'
import type { ResumeUploadResult } from './resumes'
import type { ResumeProfile } from '@/types/domain'
import type { CandidateRanking, EnterpriseCapabilityModel, EnterpriseJdAnalysis, TalentReport } from '@/types/domain'

export async function analyzeEnterpriseJd(_rawJd: string): Promise<EnterpriseJdAnalysis> {
  return mockOrRequest(async () => {
    await wait(260)
    return {
    id: 'jd_analysis_001',
    role_name: '具身智能数据工程师',
    normalized_title: '具身智能数据工程师',
    industry: '智能制造',
    required_skills: ['ROS2 通信机制', 'VLA 数据闭环', '仿真数据清洗'],
    optional_skills: ['PyTorch 训练管线', 'Open3D 点云处理'],
    responsibilities: ['机器人数据采集与清洗', '维护 VLA 评测集', '输出数据质量报告'],
    standardization_score: 92,
    duplicate_risk: 18,
    evidence_gate_status: '通过',
    }
  }, async () => apiPost<EnterpriseJdAnalysis>('/enterprise/jd/analyze', { raw_jd: _rawJd }))
}

export async function getCandidateRankings(): Promise<CandidateRanking[]> {
  return mockOrRequest(async () => {
    await wait()
    return [
    { id: 'candidate_001', name: '候选人 A', current_title: '大模型应用工程师', match_score: 82, required_coverage: 76, evidence_strength: 88, critical_gaps: ['ROS2 项目证据不足'], transferable_skills: ['PyTorch', 'RAG 评测'], privacy_status: '已脱敏' },
    { id: 'candidate_002', name: '候选人 B', current_title: '机器人算法工程师', match_score: 78, required_coverage: 84, evidence_strength: 72, critical_gaps: ['VLA 数据闭环经验不足'], transferable_skills: ['Gazebo', 'C++'], privacy_status: '已脱敏' },
    { id: 'candidate_003', name: '候选人 C', current_title: '数据工程师', match_score: 69, required_coverage: 61, evidence_strength: 74, critical_gaps: ['机器人行业经验缺口', '仿真数据清洗缺口'], transferable_skills: ['数据治理', '异常检测'], privacy_status: '企业内部' },
    ]
  }, async () => apiGet<CandidateRanking[]>('/enterprise/candidates/ranking'))
}

export async function getEnterpriseCapabilityModel(): Promise<EnterpriseCapabilityModel> {
  return mockOrRequest(async () => {
    await wait()
    return {
    id: 'model_001',
    role_name: '具身智能数据工程师',
    version: 'enterprise-v0.3',
    industry: '智能制造',
    status: '草稿',
    required_skills: [
      { name: 'ROS2 通信机制', weight: 28, evidence: 29 },
      { name: 'VLA 数据闭环', weight: 26, evidence: 18 },
      { name: '仿真数据清洗', weight: 22, evidence: 16 },
    ],
    optional_skills: [
      { name: 'PyTorch 训练管线', weight: 14, evidence: 36 },
      { name: 'Open3D 点云处理', weight: 10, evidence: 8 },
    ],
    }
  }, async () => apiGet<EnterpriseCapabilityModel>('/enterprise/capability-models/role_001'))
}

export async function saveEnterpriseCapabilityModel(model: EnterpriseCapabilityModel): Promise<EnterpriseCapabilityModel> {
  return mockOrRequest(async () => {
    await wait(220)
    return { ...model, status: '待专家审核' }
  }, async () => apiPut<EnterpriseCapabilityModel>(`/enterprise/capability-models/${model.id}`, model))
}

export async function generateTalentReport(): Promise<TalentReport> {
  return mockOrRequest(async () => {
    await wait(240)
    return {
    id: 'report_001',
    title: '具身智能数据工程师人才分析报告',
    generated_at: '2026-07-15 00:52',
    export_status: '可导出',
    sections: ['岗位能力画像', '候选人排序', '能力差距矩阵', '技术栈覆盖', '招聘建议'],
    }
  }, async () => apiPost<TalentReport>('/enterprise/reports/talent-analysis'))
}


export interface TalentCandidate extends ResumeUploadResult {
  candidate_name: string
  candidate_title: string
  is_demo: boolean
}

export async function listTalentPool(): Promise<TalentCandidate[]> {
  return mockOrRequest(async () => [], () => apiGet<TalentCandidate[]>('/enterprise/talent-pool'))
}
export async function getTalentPoolResume(id: string): Promise<{ resume: TalentCandidate; profile: ResumeProfile | null }> {
  return apiGet(`/enterprise/talent-pool/${encodeURIComponent(id)}`)
}

export function listIntakeResumes() {
  return mockOrRequest(async () => [], () => apiGet<TalentCandidate[]>('/enterprise/intake'))
}

export function uploadIntake(file: File, progress: (percent: number) => void, signal: AbortSignal) {
  const form = new FormData()
  form.append('file', file)
  form.append('authorized', 'true')
  return apiPost<ResumeUploadResult>('/enterprise/intake', form, {
    signal,
    onUploadProgress(event) { if (event.total) progress(Math.round(100 * event.loaded / event.total)) },
  })
}

export function getIntakeDetail(id: string) {
  return apiGet<{ resume: TalentCandidate; profile: ResumeProfile | null }>(`/enterprise/workspace/${encodeURIComponent(id)}`)
}

export function deleteIntake(id: string) {
  return apiDelete(`/enterprise/intake/${encodeURIComponent(id)}`)
}

export interface GapAnalysis {
  job_name: string
  current_score: number
  critical_gaps: string[]
  evidence: Record<string, string>
  projected_score: number
  skill_assessments: { skill_id: string; name: string; category: string }[]
  steps: { id: string; week: string; goal: string; project: string; dependencies: string[]; resource_title: string }[]
}

export function analyzeGaps(id: string, jobId: string, weeks: number, hours: number) {
  return apiGet<GapAnalysis>(`/enterprise/workspace/${encodeURIComponent(id)}/gap-analysis`, {
    params: { job_id: jobId, weeks, hours },
  })
}
