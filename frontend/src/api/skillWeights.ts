import { apiGet, apiPost, mockOrRequest } from './client'
import { getKnowledgeGraph, saveMockGraph } from './graph'
import { knowledgeGraphMockItems } from '@/mocks/knowledgeGraph'
import type { RequirementType } from '@/types/knowledgeGraph'

export interface WeightRole {
  role_id: string
  role_name: string
  graph_id: string
  version: number
}
export interface WeightedSkill {
  skill_id: string
  name: string
  weight: number
  share: number | null
  required_level: number
  requirement_type: RequirementType
  evidence_ids: string[]
}
export interface RoleWeights extends WeightRole {
  warnings?: string[]
  total_weight: number
  effective_from: string | null
  has_pending_draft: boolean
  skills: WeightedSkill[]
}
export interface WeightPoint {
  graph_id: string
  version: number
  effective_from: string | null
  published_at: string | null
  weight: number | null
  share: number | null
  reason: string | null
  evidence_ids: string[]
}
export interface WeightHistory { skill_id: string; points: WeightPoint[] }
export interface MarketPoint {
  period: string
  rate: number | null
  mentions: number | null
  sample_count: number
  company_count: number
  source_count: number
  sufficient: boolean
  observation_only_count: number
  evidence_ids: string[]
  evidences?: { id: string; excerpt: string; source_url?: string | null; company?: string | null }[]
}
export interface SkillMarket {
  role_id: string
  skill_id: string
  status: 'available' | 'unmapped_role' | 'unmapped_skill' | 'no_data'
  points: MarketPoint[]
}
export interface WeightPublish {
  expected_graph_id: string
  reason: string
  changes: {skill_id: string; weight: number; evidence_ids: string[]}[]
}
const base = '/graph/weights/roles'
const roleURL = (roleId: string) => base + '/' + encodeURIComponent(roleId)
const skillURL = (roleId: string, skillId: string) => roleURL(roleId) + '/skills/' + encodeURIComponent(skillId)

const mockRoleWeights = new Map<string, RoleWeights>()
const mockHistories = new Map<string, WeightPoint[]>()
for (const graph of knowledgeGraphMockItems.filter(g => g.version_meta.status === 'published')) {
  const total = graph.requirements.reduce((v, r) => v + r.weight, 0)
  const snap: RoleWeights = {
    role_id: graph.role.id, role_name: graph.role.name, graph_id: graph.graph_id,
    version: graph.version_meta.content_version, effective_from: graph.version_meta.effective_from,
    has_pending_draft: false, total_weight: total,
    skills: graph.requirements.map(r => ({ skill_id: r.skill_id, name: graph.skills.find(s => s.id === r.skill_id)?.name ?? r.skill_id,
      weight: r.weight, share: total ? r.weight / total : null, required_level: r.required_level,
      requirement_type: r.requirement_type, evidence_ids: r.evidence_ids })),
  }
  mockRoleWeights.set(snap.role_id, snap)
  for (const s of snap.skills) mockHistories.set(skillURL(snap.role_id, s.skill_id), [
    { graph_id: snap.graph_id, version: snap.version, effective_from: snap.effective_from, published_at: null,
      weight: s.weight, share: s.share, evidence_ids: s.evidence_ids, reason: null },
  ])
}
function mockSnapshot(roleId: string) {
  const item = mockRoleWeights.get(roleId)
  if (!item) throw new Error('该岗位尚无已发布的技能权重')
  return structuredClone(item)
}
export const listWeightRoles = () => mockOrRequest(
  () => ({ items: Array.from(mockRoleWeights.values(), ({role_id, role_name, graph_id, version}) => ({role_id, role_name, graph_id, version})) }),
  () => apiGet<{items: WeightRole[]}>(base),
)
export const getRoleWeights = (roleId: string) => mockOrRequest(
  () => mockSnapshot(roleId), () => apiGet<RoleWeights>(roleURL(roleId)),
)
export const getWeightHistory = (roleId: string, skillId: string) => mockOrRequest(
  () => ({ skill_id: skillId, points: structuredClone(mockHistories.get(skillURL(roleId, skillId)) ?? []) }),
  () => apiGet<WeightHistory>(skillURL(roleId, skillId) + '/history'),
)
export const getSkillMarket = (roleId: string, skillId: string) => mockOrRequest<SkillMarket>(
  () => ({ role_id: roleId, skill_id: skillId, status: 'no_data', points: [] }),
  () => apiGet<SkillMarket>(skillURL(roleId, skillId) + '/market'),
)
export const publishWeights = (roleId: string, payload: WeightPublish) => mockOrRequest(async () => {
  const snap = mockSnapshot(roleId)
  if (snap.graph_id !== payload.expected_graph_id) throw new Error('版本已变化，请重新加载')
  const graph = await getKnowledgeGraph(snap.graph_id)
  snap.version += 1
  snap.graph_id = graph.graph_id.replace(/_v[0-9]+$/, '') + '_v' + snap.version
  const now = new Date().toISOString()
  snap.effective_from = now.slice(0, 10)
  for (const s of snap.skills) {
    const change = payload.changes.find(c => c.skill_id === s.skill_id)
    if (change) s.weight = change.weight
  }
  snap.total_weight = snap.skills.reduce((v, s) => v + s.weight, 0)
  for (const s of snap.skills) {
    s.share = snap.total_weight ? s.weight / snap.total_weight : null
    const history = mockHistories.get(skillURL(roleId, s.skill_id))
    history?.push({ graph_id: snap.graph_id, version: snap.version, effective_from: snap.effective_from, published_at: now,
      weight: s.weight, share: s.share, reason: payload.reason, evidence_ids: s.evidence_ids })
  }
  graph.version_meta = { ...graph.version_meta, based_on: graph.graph_id, created_at: snap.effective_from, effective_from: snap.effective_from,
    content_version: snap.version, change_summary: payload.changes.map(c => ({change_type: c.weight > graph.requirements.find(r => r.skill_id === c.skill_id)!.weight ? 'strengthened' : 'weakened',
      target_skill_id: c.skill_id, note: payload.reason, evidence_ids: c.evidence_ids})) }
  graph.graph_id = snap.graph_id
  for (const r of graph.requirements) r.weight = snap.skills.find(s => s.skill_id === r.skill_id)?.weight ?? r.weight
  saveMockGraph(graph)
  mockRoleWeights.set(roleId, snap)
  return mockSnapshot(roleId)
}, () => apiPost<RoleWeights>(roleURL(roleId) + '/publish', payload))
