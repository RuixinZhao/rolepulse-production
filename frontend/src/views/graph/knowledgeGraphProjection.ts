import type {
  ChangeRecord,
  EvidenceRecord,
  JobKnowledgeGraph,
  PrerequisiteEdge,
  RelatedRoleEdge,
  RequirementEdge,
  ResponsibilityNode,
  ResponsibilitySkillEdge,
  RoleNode,
  SkillNode,
} from '@/types/knowledgeGraph'

export type KnowledgeGraphVisualNodeKind = 'role' | 'responsibility' | 'skill' | 'evidence'

export interface ExternalRolePlaceholder {
  id: string
  type: 'role'
  external: true
}

export type KnowledgeGraphVisualNodeRecord =
  | RoleNode
  | ResponsibilityNode
  | SkillNode
  | EvidenceRecord
  | ExternalRolePlaceholder

export interface KnowledgeGraphVisualNode {
  id: string
  label: string
  kind: KnowledgeGraphVisualNodeKind
  external: boolean
  record: KnowledgeGraphVisualNodeRecord
}

interface VisualEdgeBase {
  id: string
  source: string
  target: string
}

export interface RoleResponsibilityVisualEdge extends VisualEdgeBase {
  kind: 'role_responsibility'
  record: {
    role_id: string
    responsibility_id: string
    derived: true
  }
}

export interface RequirementVisualEdge extends VisualEdgeBase {
  kind: 'requirement'
  record: RequirementEdge
}

export interface PrerequisiteVisualEdge extends VisualEdgeBase {
  kind: 'prerequisite'
  record: PrerequisiteEdge
}

export interface ResponsibilitySkillVisualEdge extends VisualEdgeBase {
  kind: 'responsibility_skill'
  record: ResponsibilitySkillEdge
}

export interface RelatedRoleVisualEdge extends VisualEdgeBase {
  kind: 'related_role'
  record: RelatedRoleEdge
}

export type EvidenceSupportKind =
  | 'responsibility'
  | 'requirement'
  | 'prerequisite'
  | 'related_role'
  | 'change_record'

export type EvidenceSupportedRecord =
  | ResponsibilityNode
  | RequirementEdge
  | PrerequisiteEdge
  | RelatedRoleEdge
  | ChangeRecord

export interface EvidenceSupportVisualEdge extends VisualEdgeBase {
  kind: 'evidence_support'
  record: {
    evidence_id: string
    supported_kind: EvidenceSupportKind
    supported_id: string
    supported_record: EvidenceSupportedRecord
  }
}

export type KnowledgeGraphVisualEdge =
  | RoleResponsibilityVisualEdge
  | RequirementVisualEdge
  | PrerequisiteVisualEdge
  | ResponsibilitySkillVisualEdge
  | RelatedRoleVisualEdge
  | EvidenceSupportVisualEdge

export interface KnowledgeGraphVisualization {
  nodes: KnowledgeGraphVisualNode[]
  edges: KnowledgeGraphVisualEdge[]
}

/**
 * 证据支撑线跟随其结论来源的关系筛选；版本变化没有对应的关系筛选项。
 */
export function evidenceSupportSourceKind(
  edge: EvidenceSupportVisualEdge,
): KnowledgeGraphVisualEdge['kind'] | null {
  switch (edge.record.supported_kind) {
    case 'responsibility':
      return 'role_responsibility'
    case 'requirement':
      return 'requirement'
    case 'prerequisite':
      return 'prerequisite'
    case 'related_role':
      return 'related_role'
    case 'change_record':
      return null
  }
}

export function isKnowledgeGraphEdgeEnabled(
  edge: KnowledgeGraphVisualEdge,
  activeKinds: ReadonlySet<KnowledgeGraphVisualEdge['kind']>,
  showEvidence: boolean,
) {
  if (edge.kind !== 'evidence_support') return activeKinds.has(edge.kind)
  if (!showEvidence) return false
  const sourceKind = evidenceSupportSourceKind(edge)
  return sourceKind === null || activeKinds.has(sourceKind)
}

interface EvidenceSupportSource {
  source: string
  supportedKind: EvidenceSupportKind
  supportedId: string
  supportedRecord: EvidenceSupportedRecord
  evidenceIds: string[]
}

function supportEdges(
  source: EvidenceSupportSource,
  knownEvidenceIds: ReadonlySet<string>,
  knownNodeIds: ReadonlySet<string>,
): EvidenceSupportVisualEdge[] {
  if (!knownNodeIds.has(source.source)) return []
  return source.evidenceIds
    .filter((evidenceId) => knownEvidenceIds.has(evidenceId))
    .map((evidenceId) => ({
      id: `evidence_support:${source.supportedKind}:${source.supportedId}:${evidenceId}`,
      source: source.source,
      target: evidenceId,
      kind: 'evidence_support',
      record: {
        evidence_id: evidenceId,
        supported_kind: source.supportedKind,
        supported_id: source.supportedId,
        supported_record: source.supportedRecord,
      },
    }))
}

/**
 * 将 v2.0 规范对象投影为图表数据。
 *
 * 该函数不修改输入。关系本身继续是边；外部相邻岗位仅创建用于展示的占位节点。
 */
export function projectKnowledgeGraph(graph: JobKnowledgeGraph): KnowledgeGraphVisualization {
  const nodes: KnowledgeGraphVisualNode[] = [
    {
      id: graph.role.id,
      label: graph.role.name,
      kind: 'role',
      external: false,
      record: graph.role,
    },
    ...graph.responsibilities.map((responsibility) => ({
      id: responsibility.id,
      label: responsibility.name,
      kind: 'responsibility' as const,
      external: false,
      record: responsibility,
    })),
    ...graph.skills.map((skill) => ({
      id: skill.id,
      label: skill.name,
      kind: 'skill' as const,
      external: false,
      record: skill,
    })),
    ...graph.evidences.map((evidence) => ({
      id: evidence.id,
      label: `${evidence.id} · ${evidence.company ?? evidence.source_type}`,
      kind: 'evidence' as const,
      external: false,
      record: evidence,
    })),
  ]

  const nodeIds = new Set(nodes.map((node) => node.id))
  for (const relation of graph.related_roles) {
    if (nodeIds.has(relation.to_role_id)) continue
    const placeholder: ExternalRolePlaceholder = {
      id: relation.to_role_id,
      type: 'role',
      external: true,
    }
    nodes.push({
      id: placeholder.id,
      label: placeholder.id,
      kind: 'role',
      external: true,
      record: placeholder,
    })
    nodeIds.add(placeholder.id)
  }

  const edges: KnowledgeGraphVisualEdge[] = [
    ...graph.responsibilities.map((responsibility): RoleResponsibilityVisualEdge => ({
      id: `role_responsibility:${graph.role.id}:${responsibility.id}`,
      source: graph.role.id,
      target: responsibility.id,
      kind: 'role_responsibility',
      record: {
        role_id: graph.role.id,
        responsibility_id: responsibility.id,
        derived: true,
      },
    })),
    ...graph.requirements.map((requirement): RequirementVisualEdge => ({
      id: requirement.id,
      source: requirement.role_id,
      target: requirement.skill_id,
      kind: 'requirement',
      record: requirement,
    })),
    ...graph.prerequisites.map((prerequisite): PrerequisiteVisualEdge => ({
      id: prerequisite.id,
      source: prerequisite.from_skill_id,
      target: prerequisite.to_skill_id,
      kind: 'prerequisite',
      record: prerequisite,
    })),
    ...graph.responsibility_skills.map((relation): ResponsibilitySkillVisualEdge => ({
      id: relation.id,
      source: relation.responsibility_id,
      target: relation.skill_id,
      kind: 'responsibility_skill',
      record: relation,
    })),
    ...graph.related_roles.map((relation): RelatedRoleVisualEdge => ({
      id: relation.id,
      source: relation.from_role_id,
      target: relation.to_role_id,
      kind: 'related_role',
      record: relation,
    })),
  ]

  const knownEvidenceIds = new Set(graph.evidences.map((evidence) => evidence.id))
  const evidenceSources: EvidenceSupportSource[] = [
    ...graph.responsibilities.map((responsibility) => ({
      source: responsibility.id,
      supportedKind: 'responsibility' as const,
      supportedId: responsibility.id,
      supportedRecord: responsibility,
      evidenceIds: responsibility.evidence_ids,
    })),
    ...graph.requirements.map((requirement) => ({
      source: requirement.skill_id,
      supportedKind: 'requirement' as const,
      supportedId: requirement.id,
      supportedRecord: requirement,
      evidenceIds: requirement.evidence_ids,
    })),
    ...graph.prerequisites.map((prerequisite) => ({
      source: prerequisite.to_skill_id,
      supportedKind: 'prerequisite' as const,
      supportedId: prerequisite.id,
      supportedRecord: prerequisite,
      evidenceIds: prerequisite.evidence_ids,
    })),
    ...graph.related_roles.map((relation) => ({
      source: relation.to_role_id,
      supportedKind: 'related_role' as const,
      supportedId: relation.id,
      supportedRecord: relation,
      evidenceIds: relation.evidence_ids,
    })),
    ...graph.version_meta.change_summary.map((change, index) => ({
      source: change.target_skill_id,
      supportedKind: 'change_record' as const,
      supportedId: `change_summary:${index}:${change.target_skill_id}`,
      supportedRecord: change,
      evidenceIds: change.evidence_ids,
    })),
  ]

  edges.push(
    ...evidenceSources.flatMap(
      (source) => supportEdges(source, knownEvidenceIds, nodeIds),
    ),
  )

  return { nodes, edges }
}
