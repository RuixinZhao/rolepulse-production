export type SchemaVersion = '2.0'

export type SkillCategory =
  | 'programming_language'
  | 'framework'
  | 'tool'
  | 'foundation'
  | 'domain'
  | 'soft_skill'

export type RequirementType = 'required' | 'optional'

/** 岗位要求等级。0 仅用于简历画像，不得出现在 requirements 中。 */
export type SkillLevel = 1 | 2 | 3 | 4

export type EducationLevel = 'none' | 'associate' | 'bachelor' | 'master' | 'phd'

export type GraphStatus = 'draft' | 'published'

export type ChangeType =
  | 'added'
  | 'strengthened'
  | 'weakened'
  | 'removed'
  | 'renamed'
  | 'migrated'

export type RoleRelationType = 'similar_to' | 'transition_to' | 'evolved_from'

export type EvidenceSourceType = 'jd' | 'report' | 'interview' | 'other'

export type EvidenceStance = 'support' | 'oppose'

export type RoleStage = 'emerging' | 'growing' | 'mature' | 'declining'

export interface ChangeRecord {
  change_type: ChangeType
  target_skill_id: string
  note: string
  evidence_ids: string[]
}

export interface VersionMeta {
  content_version: number
  based_on: string | null
  status: GraphStatus
  created_at: string
  effective_from: string | null
  change_summary: ChangeRecord[]
}

export interface RoleNode {
  id: string
  type: 'role'
  name: string
  definition: string
  experience_years_min: number | null
  experience_years_max: number | null
  education_min: EducationLevel | null
  industries: string[]
}

export interface ResponsibilityNode {
  id: string
  type: 'responsibility'
  name: string
  description: string
  evidence_ids: string[]
}

export interface SkillNode {
  id: string
  type: 'skill'
  name: string
  aliases: string[]
  category: SkillCategory
}

export interface RequirementEdge {
  id: string
  role_id: string
  skill_id: string
  required_level: SkillLevel
  requirement_type: RequirementType
  weight: number
  evidence_ids: string[]
}

export interface PrerequisiteEdge {
  id: string
  from_skill_id: string
  to_skill_id: string
  evidence_ids: string[]
}

export interface ResponsibilitySkillEdge {
  id: string
  responsibility_id: string
  skill_id: string
}

export interface RelatedRoleEdge {
  id: string
  from_role_id: string
  to_role_id: string
  relation_type: RoleRelationType
  similarity: number | null
  note: string
  evidence_ids: string[]
}

export interface EvidenceRecord {
  id: string
  source_type: EvidenceSourceType
  source_ref: string
  company: string | null
  observed_at: string
  stance: EvidenceStance
  /** 与结论直接相关的原文短摘录，最长 200 字。 */
  excerpt: string
  confidence: number
}

export interface EmergingMetrics {
  first_seen_at: string
  growth_rate: number
  independent_company_count: number
  independent_source_count: number
  valid_jd_count: number
  novelty: number
  stage: RoleStage
  confidence: number
}

export interface MarketObservation {
  candidate_id: string
  skill_id: string
  change_kind: 'add' | 'enhance' | 'decrease'
  score_before: number
  score_after: number
  confidence: number
  previous_start: string
  previous_end: string
  current_start: string
  current_end: string
  algorithm_version: string
  evidence_ids: string[]
}

export interface JobKnowledgeGraph {
  schema_version: SchemaVersion
  graph_id: string
  version_meta: VersionMeta
  role: RoleNode
  responsibilities: ResponsibilityNode[]
  skills: SkillNode[]
  requirements: RequirementEdge[]
  prerequisites: PrerequisiteEdge[]
  responsibility_skills: ResponsibilitySkillEdge[]
  related_roles: RelatedRoleEdge[]
  evidences: EvidenceRecord[]
  emerging_metrics: EmergingMetrics | null
  market_observations?: MarketObservation[]
}

export interface KnowledgeGraphSummary {
  graph_id: string
  role_id: string
  role_name: string
  status: GraphStatus
  content_version: number
  created_at: string
  responsibility_count: number
  skill_count: number
  evidence_count: number
}

export interface KnowledgeGraphList {
  items: KnowledgeGraphSummary[]
  total: number
}

export interface KnowledgeGraphCatalog extends KnowledgeGraphList {
  version_total: number
  role_total: number
  visible_total: number
}

export type KnowledgeGraphSyncStatus =
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'partial'
  | 'failed'

export interface KnowledgeGraphSyncTask {
  source: 'postgresql' | 'file'
  task_id: string
  status: KnowledgeGraphSyncStatus
  progress: number
  message: string
  current_role: string | null
  input_record_count: number
  candidate_role_count: number
  generated_count: number
  unchanged_count: number
  skipped_count?: number | null
  compared_unchanged_count?: number | null
  force_rebuild?: boolean
  excluded_record_count: number
  graph_ids: string[]
  role_errors: Record<string, string>
  created_at: string
  finished_at: string | null
}

export type KnowledgeGraphProjectionNodeKind = 'role' | 'responsibility' | 'skill'

export type KnowledgeGraphProjectionEdgeKind =
  | 'role_responsibility'
  | 'requirement'
  | 'prerequisite'
  | 'responsibility_skill'
  | 'related_role'

export interface KnowledgeGraphProjectionNode {
  id: string
  label: string
  kind: KnowledgeGraphProjectionNodeKind
  graph_ids: string[]
  source_ids: string[]
  external: boolean
  properties: Record<string, unknown>
}

export interface KnowledgeGraphProjectionEdge {
  id: string
  source: string
  target: string
  kind: KnowledgeGraphProjectionEdgeKind
  graph_ids: string[]
  evidence_ids: string[]
  properties: Record<string, unknown>
}

export interface KnowledgeGraphProjection {
  nodes: KnowledgeGraphProjectionNode[]
  edges: KnowledgeGraphProjectionEdge[]
  focus_node_id: string | null
  depth: 0 | 1 | 2
  source_graph_count: number
  generated_from: 'local_sqlite_v2_index'
}

export interface KnowledgeGraphSearchMatch {
  source_ids_by_graph?: Record<string, string[]>
  node_id: string
  label: string
  kind: KnowledgeGraphProjectionNodeKind
  graph_ids: string[]
  source_ids: string[]
  meta: string
}

export interface KnowledgeGraphSearchResult {
  query: string
  depth: 0 | 1 | 2
  matches: KnowledgeGraphSearchMatch[]
  graph: KnowledgeGraphProjection | null
}

export interface KnowledgeGraphNodeUpdate {
  name?: string
  definition?: string
  description?: string
  aliases?: string[]
  category?: SkillCategory
  experience_years_min?: number | null
  experience_years_max?: number | null
  education_min?: EducationLevel | null
  industries?: string[]
}

export interface KnowledgeGraphMutationResult {
  action: 'updated' | 'deleted'
  previous_graph_id: string
  graph_id: string
  content_version: number
  node_id: string
  node_kind: KnowledgeGraphProjectionNodeKind
  node_name: string
  affected_relation_count: number
  warnings: string[]
  graph: JobKnowledgeGraph
}

export interface KnowledgeGraphRollbackResult {
  action: 'rolled_back'
  previous_graph_id: string
  target_graph_id: string
  graph_id: string
  content_version: number
  warnings: string[]
  graph: JobKnowledgeGraph
}
