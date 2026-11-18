import { getRoleWeights, type WeightedSkill } from './skillWeights'
import { apiDelete, apiGet, apiPatch, apiPost, mockOrRequest, wait } from './client'
import {
  knowledgeGraphData,
  knowledgeGraphMockItems,
} from '@/mocks/knowledgeGraph'
import type {
  EvidenceRecord,
  JobKnowledgeGraph,
  KnowledgeGraphCatalog,
  KnowledgeGraphList,
  KnowledgeGraphMutationResult,
  KnowledgeGraphNodeUpdate,
  KnowledgeGraphProjection,
  KnowledgeGraphProjectionNode,
  KnowledgeGraphRollbackResult,
  KnowledgeGraphSearchResult,
  KnowledgeGraphSyncTask,
  PrerequisiteEdge,
  RelatedRoleEdge,
  RequirementEdge,
  ResponsibilityNode,
  ResponsibilitySkillEdge,
  SkillNode,
  SkillCategory,
} from '@/types/knowledgeGraph'
import {
  aggregateKnowledgeGraphs,
  filterUnifiedKnowledgeGraph,
  focusUnifiedKnowledgeGraph,
  type UnifiedKnowledgeGraph,
  type UnifiedKnowledgeGraphNode,
} from '@/views/graph/unifiedKnowledgeGraph'

export const DEFAULT_KNOWLEDGE_GRAPH_ID = knowledgeGraphData.graph_id

export interface GraphAgentPlan {
  kind: 'query' | 'mutation'
  description: string
  details: string[]
  source: string
  token: string | null
  graph_id?: string
  weight_breakdown?: {
    role_id: string
    graph_id: string
    version: number
    total_weight: number
    requirement_count: number
    skills: WeightedSkill[]
  }
  targets?: Array<{ graph_id: string; node_id: string; label: string; skill: string; status: string; version: number; requirement_type: string; weight: number; evidence_count: number }>
}

export interface GraphAgentResult {
  node_id?: string | null
  graph_id: string
  previous_graph_id: string
  status: 'draft'
  warnings: string[]
}

export async function planGraphAgent(text: string, weightRoleId?: string): Promise<GraphAgentPlan> {
  return mockOrRequest<GraphAgentPlan>(
    async () => {
      if (!weightRoleId || text !== '查看当前岗位的技能权重占比') {
        throw new Error('自然语言操作需要连接真实后端，请切换到真实服务模式。')
      }
      const role = await getRoleWeights(weightRoleId)
      return {
        kind: 'query', token: null, graph_id: role.graph_id, details: [], source: '示例岗位图谱',
        description: role.role_name + ' · 已发布技能权重（v' + role.version + '）',
        weight_breakdown: { ...role, requirement_count: role.skills.length },
      }
    },
    () => apiPost<GraphAgentPlan>('/graph/agent/plan', { text, weight_role_id: weightRoleId }),
  )
}

export function planSelectedSkill(input: { graph_id: string } & (
  { action: 'add_skill'; name: string; category: SkillCategory } |
  { action: 'update_weight'; node_id: string; weight: number }
)): Promise<GraphAgentPlan> {
  return mockOrRequest(
    () => { throw new Error('操作预览需要连接真实后端。') },
    () => apiPost<GraphAgentPlan>('/graph/agent/selected-plan', input),
  )
}

export async function executeGraphAgent(token: string): Promise<GraphAgentResult> {
  return mockOrRequest(
    () => { throw new Error('自然语言操作需要连接真实后端。') },
    () => apiPost<GraphAgentResult>('/graph/agent/execute', { token }),
  )
}

let mockSyncTask: KnowledgeGraphSyncTask | null = null
const mockKnowledgeGraphs = new Map(
  knowledgeGraphMockItems.map((item) => [item.graph_id, structuredClone(item)]),
)

export interface SkillTimelineEvidence {
  id: string
  observed_at: string
  source_type: string
  source_ref: string
  company: string | null
  excerpt: string
  is_future: boolean
}

export interface SkillTimelineVersion {
  role_id: string
  role_name: string
  graph_id: string
  status: 'draft' | 'published'
  content_version: number
  version_created_at: string
  skill_ids: string[]
  evidence_dates: string[]
  evidences: SkillTimelineEvidence[]
  market_observations: NonNullable<JobKnowledgeGraph['market_observations']>
}

export interface SkillTimeline {
  node_id: string
  first_evidence_date: string | null
  last_evidence_date: string | null
  evidence_date_count: number
  future_evidence_date_count: number
  date_note: string
  versions: SkillTimelineVersion[]
}

export async function getSkillTimeline(nodeId: string): Promise<SkillTimeline> {
  return mockOrRequest(async () => {
    const graphs = visibleMockGraphs()
    const node = aggregateKnowledgeGraphs(graphs).nodes.find((item) => item.id === nodeId && item.kind === 'skill')
    if (!node) throw new Error('技能节点不存在')
    const normalize = (value: string) => value.normalize('NFKC').trim().replace(/\\s+/g, ' ').toLowerCase()
    const versions: SkillTimelineVersion[] = graphs.flatMap((graph) => {
      const skillIds = graph.skills.filter((skill) => normalize(skill.name) === normalize(node.label)).map((skill) => skill.id)
      if (!skillIds.length) return []
      const observations = (graph.market_observations ?? []).filter((item) => skillIds.includes(item.skill_id))
      const evidenceIds = new Set([
        ...graph.requirements.filter((item) => skillIds.includes(item.skill_id)).flatMap((item) => item.evidence_ids),
        ...observations.flatMap((item) => item.evidence_ids),
      ])
      const now = new Date()
      const today = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('-')
      const evidences = graph.evidences.filter((item) => evidenceIds.has(item.id)).map((item) => ({ ...item, is_future: item.observed_at > today }))
      return [{
        role_id: graph.role.id, role_name: graph.role.name, graph_id: graph.graph_id,
        status: graph.version_meta.status, content_version: graph.version_meta.content_version,
        version_created_at: graph.version_meta.created_at, skill_ids: skillIds,
        evidence_dates: [...new Set(evidences.map((item) => item.observed_at))].sort(),
        evidences, market_observations: observations,
      }]
    })
    const dates = [...new Set(versions.flatMap((item) => item.evidence_dates))].sort()
    return {
      node_id: nodeId, first_evidence_date: dates[0] ?? null,
      last_evidence_date: dates.at(-1) ?? null, evidence_date_count: dates.length,
      future_evidence_date_count: new Set(versions.flatMap((item) => item.evidences.filter((evidence) => evidence.is_future).map((evidence) => evidence.observed_at))).size,
      date_note: '证据日期可能是招聘发布日期或采集日期；图谱版本创建日期单独展示。', versions,
    }
  }, () => apiGet<SkillTimeline>('/graph/skill-timeline', { params: { node_id: nodeId } }))
}

export type KnowledgeGraphCollection =
  | 'responsibilities'
  | 'skills'
  | 'requirements'
  | 'prerequisites'
  | 'responsibility-skills'
  | 'related-roles'
  | 'evidences'

export type KnowledgeGraphItem =
  | ResponsibilityNode
  | SkillNode
  | RequirementEdge
  | PrerequisiteEdge
  | ResponsibilitySkillEdge
  | RelatedRoleEdge
  | EvidenceRecord

export interface KnowledgeGraphPublishResult {
  graph: JobKnowledgeGraph
  warnings: string[]
  catalog: {
    job_id: string
    job_version_id: string
    capability_model_id: string
    skill_count: number
    required_skill_count: number
    optional_skill_count: number
  }
}

function latestMockGraphs() {
  const latest = new Map<string, JobKnowledgeGraph>()
  mockKnowledgeGraphs.forEach((graph) => {
    const current = latest.get(graph.role.id)
    if (!current || graph.version_meta.content_version > current.version_meta.content_version) {
      latest.set(graph.role.id, graph)
    }
  })
  return [...latest.values()]
}

function visibleMockGraphs() {
  return latestMockGraphs().filter((graph) => graph.skills.length && graph.requirements.length)
}

function mockCatalog(): KnowledgeGraphCatalog {
  const latest = latestMockGraphs()
  const visible = latest.filter((graph) => graph.skills.length && graph.requirements.length)
  const items = visible.map((graph) => ({
    graph_id: graph.graph_id,
    role_id: graph.role.id,
    role_name: graph.role.name,
    status: graph.version_meta.status,
    content_version: graph.version_meta.content_version,
    created_at: graph.version_meta.created_at,
    responsibility_count: graph.responsibilities.length,
    skill_count: graph.skills.length,
    evidence_count: graph.evidences.length,
  }))
  return {
    items,
    total: items.length,
    version_total: mockKnowledgeGraphs.size,
    role_total: latest.length,
    visible_total: items.length,
  }
}

function mockCollectionField(collection: KnowledgeGraphCollection) {
  return collection === 'responsibility-skills'
    ? 'responsibility_skills'
    : collection === 'related-roles'
      ? 'related_roles'
      : collection
}

export function saveMockGraph(graph: JobKnowledgeGraph) {
  mockKnowledgeGraphs.set(graph.graph_id, structuredClone(graph))
  return structuredClone(graph)
}

function nextMockGraph(graphId: string) {
  const previous = mockKnowledgeGraphs.get(graphId)
  if (!previous) throw new Error(`知识图谱 ${graphId} 不存在`)
  const latest = latestMockGraphs().find((graph) => graph.role.id === previous.role.id)
  if (latest?.graph_id !== graphId) throw new Error(`只能修改最新版本 ${latest?.graph_id ?? ''}`)
  const version = previous.version_meta.content_version + 1
  const base = previous.graph_id.replace(/_v\d+$/, '')
  const graph = structuredClone(previous)
  graph.graph_id = `${base}_v${version}`
  graph.version_meta = {
    content_version: version,
    based_on: previous.graph_id,
    status: 'draft',
    created_at: new Date().toISOString().slice(0, 10),
    effective_from: null,
    change_summary: [],
  }
  return { previous, graph }
}

function mockMutationResult(
  previous: JobKnowledgeGraph,
  graph: JobKnowledgeGraph,
  action: 'updated' | 'deleted',
  nodeId: string,
  nodeKind: KnowledgeGraphMutationResult['node_kind'],
  nodeName: string,
  affectedRelationCount = 0,
): KnowledgeGraphMutationResult {
  saveMockGraph(graph)
  return {
    action,
    previous_graph_id: previous.graph_id,
    graph_id: graph.graph_id,
    content_version: graph.version_meta.content_version,
    node_id: nodeId,
    node_kind: nodeKind,
    node_name: nodeName,
    affected_relation_count: affectedRelationCount,
    warnings: [],
    graph,
  }
}

function mockNodeProperties(node: UnifiedKnowledgeGraphNode) {
  const record = node.records[0]
  if (!record) return {}
  if ('definition' in record) {
    return { definition: record.definition, industries: record.industries }
  }
  if ('description' in record) return { description: record.description }
  if ('aliases' in record) return { aliases: record.aliases, category: record.category }
  return {}
}

function mockProjection(
  graph: UnifiedKnowledgeGraph,
  focusNodeId: string | null,
  depth: 0 | 1 | 2,
): KnowledgeGraphProjection {
  return {
    nodes: graph.nodes.flatMap((node): KnowledgeGraphProjectionNode[] => (
      node.kind === 'evidence' ? [] : [{
        id: node.id,
        label: node.label,
        kind: node.kind,
        graph_ids: [...node.graphIds],
        source_ids: [...node.sourceIds],
        external: Boolean(node.external),
        properties: mockNodeProperties(node),
      }]
    )),
    edges: graph.edges.flatMap((edge) => (
      edge.kind === 'evidence_support' ? [] : [{
        id: edge.id,
        source: edge.source,
        target: edge.target,
        kind: edge.kind,
        graph_ids: [...edge.graphIds],
        evidence_ids: [...edge.evidenceIds],
        properties: {},
      }]
    )),
    focus_node_id: focusNodeId,
    depth,
    source_graph_count: new Set(graph.nodes.flatMap((node) => node.graphIds)).size,
    generated_from: 'local_sqlite_v2_index',
  }
}

export async function listKnowledgeGraphs(): Promise<KnowledgeGraphCatalog> {
  return mockOrRequest(async () => {
    await wait()
    return mockCatalog()
  }, async () => apiGet<KnowledgeGraphCatalog>('/graph/knowledge-graphs'))
}

/**
 * 读取一份符合 KNOWLEDGE_GRAPH_SCHEMA.md v2.0 的完整岗位知识图谱。
 *
 * 数据保持规范原始结构；页面需要的 ECharts nodes/edges 只在展示层投影，
 * 避免丢失版本信息、关系属性和 evidence_ids。
 */
export async function getKnowledgeGraph(
  graphId = DEFAULT_KNOWLEDGE_GRAPH_ID,
): Promise<JobKnowledgeGraph> {
  return mockOrRequest(async () => {
    await wait()
    return structuredClone(mockKnowledgeGraphs.get(graphId) ?? knowledgeGraphData)
  }, async () => apiGet<JobKnowledgeGraph>(
    `/graph/knowledge-graphs/${encodeURIComponent(graphId)}`,
  ))
}

export async function getKnowledgeGraphPanorama(
  scope: 'featured' | 'all' = 'featured',
): Promise<KnowledgeGraphProjection> {
  return mockOrRequest(async () => {
    await wait()
    const unified = aggregateKnowledgeGraphs(visibleMockGraphs())
    const visual = filterUnifiedKnowledgeGraph(
      unified,
      new Set(['requirement', 'prerequisite', 'related_role']),
      false,
    )
    return mockProjection(visual, null, 0)
  }, async () => apiGet<KnowledgeGraphProjection>('/graph/panorama', {
    params: { scope },
  }))
}

export async function searchKnowledgeGraph(
  query: string,
  nodeId?: string,
  depth: 0 | 1 | 2 = 2,
): Promise<KnowledgeGraphSearchResult> {
  return mockOrRequest(async () => {
    await wait(90)
    const unified = aggregateKnowledgeGraphs(visibleMockGraphs())
    const normalized = query.trim().toLocaleLowerCase('zh-CN')
    const matches = unified.nodes.flatMap((node) => {
      if (node.kind === 'evidence' || node.external) return []
      const properties = mockNodeProperties(node)
      const aliases = Array.isArray(properties.aliases)
        ? properties.aliases.filter((item): item is string => typeof item === 'string')
        : []
      const description = typeof properties.description === 'string'
        ? properties.description
        : ''
      const searchable = [node.label, ...aliases, description]
        .join(' ')
        .toLocaleLowerCase('zh-CN')
      if (normalized && !searchable.includes(normalized)) return []
      return [{
        node_id: node.id,
        label: node.label,
        kind: node.kind,
        graph_ids: [...node.graphIds],
        source_ids: [...node.sourceIds],
        meta: node.kind === 'role'
          ? '岗位 · 完整 v2.0 图谱'
          : node.kind === 'responsibility'
            ? '职责 · 关联岗位与技能'
            : `技能 · 关联 ${node.graphIds.length} 个岗位`,
      }]
    }).slice(0, 24)
    const focused = nodeId ? focusUnifiedKnowledgeGraph(unified, nodeId, depth) : null
    return {
      query,
      depth,
      matches,
      graph: focused ? mockProjection(focused, nodeId ?? null, depth) : null,
    }
  }, async () => apiGet<KnowledgeGraphSearchResult>('/graph/search', {
    params: { q: query, node_id: nodeId, depth },
  }))
}

export async function updateKnowledgeGraphNode(
  graphId: string,
  nodeId: string,
  payload: KnowledgeGraphNodeUpdate,
): Promise<KnowledgeGraphMutationResult> {
  return mockOrRequest(async () => {
    await wait(160)
    const { previous, graph } = nextMockGraph(graphId)
    if (graph.role.id === nodeId) {
      const allowed = {
        name: payload.name,
        definition: payload.definition,
        experience_years_min: payload.experience_years_min,
        experience_years_max: payload.experience_years_max,
        education_min: payload.education_min,
        industries: payload.industries,
      }
      Object.entries(allowed).forEach(([key, value]) => {
        if (value !== undefined) Object.assign(graph.role, { [key]: value })
      })
      return mockMutationResult(previous, graph, 'updated', nodeId, 'role', graph.role.name)
    }
    const responsibility = graph.responsibilities.find((item) => item.id === nodeId)
    if (responsibility) {
      if (payload.name !== undefined) responsibility.name = payload.name
      if (payload.description !== undefined) responsibility.description = payload.description
      return mockMutationResult(
        previous, graph, 'updated', nodeId, 'responsibility', responsibility.name,
      )
    }
    const skill = graph.skills.find((item) => item.id === nodeId)
    if (!skill) throw new Error(`节点 ${nodeId} 不存在`)
    const oldName = skill.name
    if (payload.name !== undefined) skill.name = payload.name
    if (payload.aliases !== undefined) skill.aliases = payload.aliases
    if (payload.category !== undefined) skill.category = payload.category
    if (skill.name !== oldName) {
      graph.version_meta.change_summary = [{
        change_type: 'renamed',
        target_skill_id: skill.id,
        note: `技能名称由“${oldName}”修改为“${skill.name}”`,
        evidence_ids: graph.requirements
          .filter((item) => item.skill_id === skill.id)
          .flatMap((item) => item.evidence_ids),
      }]
    }
    return mockMutationResult(previous, graph, 'updated', nodeId, 'skill', skill.name)
  }, async () => apiPatch<KnowledgeGraphMutationResult>(
    `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/nodes/${encodeURIComponent(nodeId)}`,
    payload,
  ))
}

export async function deleteKnowledgeGraphNode(
  graphId: string,
  nodeId: string,
): Promise<KnowledgeGraphMutationResult> {
  return mockOrRequest(async () => {
    await wait(160)
    const { previous, graph } = nextMockGraph(graphId)
    if (graph.role.id === nodeId) {
      const affected = graph.responsibilities.length + graph.requirements.length
        + graph.prerequisites.length + graph.responsibility_skills.length
        + graph.related_roles.length
      graph.version_meta.change_summary = graph.skills.map((skill) => ({
        change_type: 'removed',
        target_skill_id: skill.id,
        note: `岗位从可视图谱退役时移除技能“${skill.name}”`,
        evidence_ids: [],
      }))
      graph.responsibilities = []
      graph.skills = []
      graph.requirements = []
      graph.prerequisites = []
      graph.responsibility_skills = []
      graph.related_roles = []
      graph.emerging_metrics = null
      return mockMutationResult(previous, graph, 'deleted', nodeId, 'role', graph.role.name, affected)
    }
    const responsibility = graph.responsibilities.find((item) => item.id === nodeId)
    if (responsibility) {
      const removed = graph.responsibility_skills.filter(
        (item) => item.responsibility_id === nodeId,
      ).length + 1
      graph.responsibilities = graph.responsibilities.filter((item) => item.id !== nodeId)
      graph.responsibility_skills = graph.responsibility_skills.filter(
        (item) => item.responsibility_id !== nodeId,
      )
      return mockMutationResult(
        previous, graph, 'deleted', nodeId, 'responsibility', responsibility.name, removed,
      )
    }
    const skill = graph.skills.find((item) => item.id === nodeId)
    if (!skill) throw new Error(`节点 ${nodeId} 不存在`)
    const requirements = graph.requirements.filter((item) => item.skill_id === nodeId)
    const prerequisites = graph.prerequisites.filter(
      (item) => item.from_skill_id === nodeId || item.to_skill_id === nodeId,
    )
    const responsibilitySkills = graph.responsibility_skills.filter(
      (item) => item.skill_id === nodeId,
    )
    graph.version_meta.change_summary = [{
      change_type: 'removed',
      target_skill_id: skill.id,
      note: `从岗位图谱移除技能“${skill.name}”及其关联关系`,
      evidence_ids: [...requirements, ...prerequisites].flatMap((item) => item.evidence_ids),
    }]
    graph.skills = graph.skills.filter((item) => item.id !== nodeId)
    graph.requirements = graph.requirements.filter((item) => item.skill_id !== nodeId)
    graph.prerequisites = graph.prerequisites.filter(
      (item) => item.from_skill_id !== nodeId && item.to_skill_id !== nodeId,
    )
    graph.responsibility_skills = graph.responsibility_skills.filter(
      (item) => item.skill_id !== nodeId,
    )
    return mockMutationResult(
      previous,
      graph,
      'deleted',
      nodeId,
      'skill',
      skill.name,
      requirements.length + prerequisites.length + responsibilitySkills.length,
    )
  }, async () => apiDelete<KnowledgeGraphMutationResult>(
    `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/nodes/${encodeURIComponent(nodeId)}`,
  ))
}

export async function listKnowledgeGraphVersions(
  graphId: string,
): Promise<KnowledgeGraphList> {
  return mockOrRequest(async () => {
    await wait(100)
    const graph = mockKnowledgeGraphs.get(graphId)
    if (!graph) throw new Error(`知识图谱 ${graphId} 不存在`)
    const items = [...mockKnowledgeGraphs.values()]
      .filter((item) => item.role.id === graph.role.id)
      .sort((left, right) => (
        right.version_meta.content_version - left.version_meta.content_version
      ))
      .map((item) => ({
        graph_id: item.graph_id,
        role_id: item.role.id,
        role_name: item.role.name,
        status: item.version_meta.status,
        content_version: item.version_meta.content_version,
        created_at: item.version_meta.created_at,
        responsibility_count: item.responsibilities.length,
        skill_count: item.skills.length,
        evidence_count: item.evidences.length,
      }))
    return { items, total: items.length }
  }, async () => apiGet<KnowledgeGraphList>(
    `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/versions`,
  ))
}

export async function rollbackKnowledgeGraph(
  graphId: string,
  targetGraphId: string,
): Promise<KnowledgeGraphRollbackResult> {
  return mockOrRequest(async () => {
    await wait(180)
    const target = mockKnowledgeGraphs.get(targetGraphId)
    if (!target) throw new Error(`回退目标版本 ${targetGraphId} 不存在`)
    const { previous, graph: identity } = nextMockGraph(graphId)
    if (target.role.id !== previous.role.id) throw new Error('只能回退到同一岗位的历史版本')
    const graph = structuredClone(target)
    graph.graph_id = identity.graph_id
    graph.version_meta = identity.version_meta
    saveMockGraph(graph)
    return {
      action: 'rolled_back',
      previous_graph_id: previous.graph_id,
      target_graph_id: target.graph_id,
      graph_id: graph.graph_id,
      content_version: graph.version_meta.content_version,
      warnings: [],
      graph,
    }
  }, async () => apiPost<KnowledgeGraphRollbackResult>(
    `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/rollback`,
    { target_graph_id: targetGraphId },
  ))
}

export async function listKnowledgeGraphSyncTasks(): Promise<{ items: KnowledgeGraphSyncTask[] }> {
  return mockOrRequest(async () => ({ items: mockSyncTask ? [mockSyncTask] : [] }),
    () => apiGet<{ items: KnowledgeGraphSyncTask[] }>('/graph/knowledge-graphs/sync-tasks'))
}

export async function createKnowledgeGraphSyncTask(forceRebuild = false): Promise<KnowledgeGraphSyncTask> {
  return mockOrRequest(async () => {
    await wait(240)
    const createdAt = new Date().toISOString()
    const catalog = mockCatalog().items
    mockSyncTask = {
      task_id: `kg_sync_mock_${Date.now()}`,
      source: 'file',
      status: 'queued',
      progress: 0,
      message: '同步任务已创建',
      force_rebuild: forceRebuild,
      skipped_count: 0,
      compared_unchanged_count: 0,
      current_role: null,
      input_record_count: 5,
      candidate_role_count: catalog.length,
      generated_count: 0,
      unchanged_count: 0,
      excluded_record_count: 2,
      graph_ids: [],
      role_errors: {},
      created_at: createdAt,
      finished_at: null,
    }
    return mockSyncTask
  }, async () => apiPost<KnowledgeGraphSyncTask>(
    '/graph/knowledge-graphs/sync-tasks', undefined,
    forceRebuild ? { params: { force_rebuild: true } } : undefined,
  ))
}

export async function getKnowledgeGraphSyncTask(
  taskId: string,
): Promise<KnowledgeGraphSyncTask> {
  return mockOrRequest(async () => {
    await wait(300)
    const finishedAt = new Date().toISOString()
    const catalog = mockCatalog().items
    mockSyncTask = {
      ...(mockSyncTask ?? {
        task_id: taskId,
        created_at: finishedAt,
      }),
      task_id: taskId,
      source: 'file',
      status: 'succeeded',
      progress: 100,
      message: `同步完成：生成 0 个，未变化 ${catalog.length} 个`,
      current_role: null,
      input_record_count: 5,
      candidate_role_count: catalog.length,
      generated_count: 0,
      unchanged_count: catalog.length,
      skipped_count: mockSyncTask?.force_rebuild ? 0 : catalog.length,
      compared_unchanged_count: mockSyncTask?.force_rebuild ? catalog.length : 0,
      excluded_record_count: 2,
      graph_ids: catalog.map((item) => item.graph_id),
      role_errors: {},
      finished_at: finishedAt,
    }
    return mockSyncTask
  }, async () => apiGet<KnowledgeGraphSyncTask>(
    `/graph/knowledge-graphs/sync-tasks/${encodeURIComponent(taskId)}`,
  ))
}

export async function createKnowledgeGraphDraft(
  graphId: string,
): Promise<JobKnowledgeGraph> {
  return mockOrRequest(
    async () => {
      const source = await getKnowledgeGraph(graphId)
      const base = latestMockGraphs().find((graph) => graph.role.id === source.role.id) ?? source
      if (base.version_meta.status === 'draft') return structuredClone(base)
      const nextVersion = base.version_meta.content_version + 1
      const draft = structuredClone(base)
      const graphBase = base.graph_id.replace(/_v\d+$/, '')
      draft.graph_id = `${graphBase}_v${nextVersion}`
      draft.version_meta = {
        content_version: nextVersion,
        based_on: base.graph_id,
        status: 'draft',
        created_at: new Date().toISOString().slice(0, 10),
        effective_from: null,
        change_summary: [],
      }
      return saveMockGraph(draft)
    },
    () => apiPost<JobKnowledgeGraph>(
      `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/drafts`,
    ),
  )
}

export async function updateKnowledgeGraphRole(
  graphId: string,
  changes: Partial<JobKnowledgeGraph['role']>,
): Promise<JobKnowledgeGraph> {
  return mockOrRequest(async () => {
    const graph = await getKnowledgeGraph(graphId)
    return saveMockGraph({ ...graph, role: { ...graph.role, ...changes } })
  }, () => apiPatch<JobKnowledgeGraph>(
    `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/role`,
    changes,
  ))
}

export async function createKnowledgeGraphItem(
  graphId: string,
  collection: KnowledgeGraphCollection,
  item: Record<string, unknown>,
): Promise<JobKnowledgeGraph> {
  return mockOrRequest(
    async () => {
      const graph = await getKnowledgeGraph(graphId)
      const payload = structuredClone(graph) as unknown as Record<string, unknown>
      const field = mockCollectionField(collection)
      const values = payload[field] as Array<Record<string, unknown>>
      const id = String(item.id || `mock_${collection}_${Date.now()}`)
      values.push({ ...item, id })
      return saveMockGraph(payload as unknown as JobKnowledgeGraph)
    },
    () => apiPost<JobKnowledgeGraph>(
      `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/collections/${collection}`,
      item,
    ),
  )
}

export async function updateKnowledgeGraphItem(
  graphId: string,
  collection: KnowledgeGraphCollection,
  itemId: string,
  changes: Record<string, unknown>,
): Promise<JobKnowledgeGraph> {
  return mockOrRequest(
    async () => {
      const graph = await getKnowledgeGraph(graphId)
      const payload = structuredClone(graph) as unknown as Record<string, unknown>
      const field = mockCollectionField(collection)
      const values = payload[field] as Array<Record<string, unknown>>
      payload[field] = values.map((value) => value.id === itemId ? { ...value, ...changes, id: itemId } : value)
      return saveMockGraph(payload as unknown as JobKnowledgeGraph)
    },
    () => apiPatch<JobKnowledgeGraph>(
      `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/collections/${collection}/${encodeURIComponent(itemId)}`,
      changes,
    ),
  )
}

export async function deleteKnowledgeGraphItem(
  graphId: string,
  collection: KnowledgeGraphCollection,
  itemId: string,
): Promise<JobKnowledgeGraph> {
  return mockOrRequest(
    async () => {
      const graph = await getKnowledgeGraph(graphId)
      const payload = structuredClone(graph) as unknown as Record<string, unknown>
      const field = mockCollectionField(collection)
      const values = payload[field] as Array<Record<string, unknown>>
      payload[field] = values.filter((value) => value.id !== itemId)
      return saveMockGraph(payload as unknown as JobKnowledgeGraph)
    },
    () => apiDelete<JobKnowledgeGraph>(
      `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/collections/${collection}/${encodeURIComponent(itemId)}`,
    ),
  )
}

export async function publishKnowledgeGraph(
  graphId: string,
): Promise<KnowledgeGraphPublishResult> {
  return mockOrRequest(async () => {
    const graph = await getKnowledgeGraph(graphId)
    const published = saveMockGraph({
      ...graph,
      version_meta: {
        ...graph.version_meta,
        status: 'published',
        effective_from: new Date().toISOString().slice(0, 10),
      },
    })
    return {
      graph: published,
      warnings: [],
      catalog: {
        job_id: published.role.id,
        job_version_id: published.graph_id,
        capability_model_id: `capability_${published.role.id}`,
        skill_count: published.skills.length,
        required_skill_count: published.requirements.filter((item) => item.requirement_type === 'required').length,
        optional_skill_count: published.requirements.filter((item) => item.requirement_type === 'optional').length,
      },
    }
  }, () => apiPost<KnowledgeGraphPublishResult>(
    `/graph/knowledge-graphs/${encodeURIComponent(graphId)}/publish`,
  ))
}

export async function deleteKnowledgeGraphDraft(graphId: string): Promise<void> {
  return mockOrRequest(
    async () => {
      mockKnowledgeGraphs.delete(graphId)
    },
    () => apiDelete<void>(`/graph/knowledge-graphs/${encodeURIComponent(graphId)}`),
  )
}
