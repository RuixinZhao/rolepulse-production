import type {
  EvidenceRecord,
  JobKnowledgeGraph,
  KnowledgeGraphSummary,
  KnowledgeGraphProjection,
  RelatedRoleEdge,
  RequirementEdge,
  ResponsibilityNode,
  ResponsibilitySkillEdge,
  SkillNode,
} from '@/types/knowledgeGraph'

export type UnifiedNodeKind = 'role' | 'responsibility' | 'skill' | 'evidence'

export type UnifiedEdgeKind =
  | 'role_responsibility'
  | 'requirement'
  | 'prerequisite'
  | 'responsibility_skill'
  | 'related_role'
  | 'evidence_support'

export type EvidenceParentKind = Exclude<UnifiedEdgeKind, 'evidence_support'>

export interface UnifiedKnowledgeGraphNode {
  id: string
  label: string
  kind: UnifiedNodeKind
  graphIds: string[]
  sourceIds: string[]
  external?: boolean
  properties?: Record<string, unknown>
  records: Array<
    | JobKnowledgeGraph['role']
    | ResponsibilityNode
    | SkillNode
    | EvidenceRecord
  >
}

export interface UnifiedKnowledgeGraphEdge {
  id: string
  source: string
  target: string
  kind: UnifiedEdgeKind
  graphIds: string[]
  evidenceIds: string[]
  parentKind?: EvidenceParentKind
  records: Array<
    | RequirementEdge
    | JobKnowledgeGraph['prerequisites'][number]
    | ResponsibilitySkillEdge
    | RelatedRoleEdge
    | ResponsibilityNode
  >
}

export interface UnifiedKnowledgeGraph {
  nodes: UnifiedKnowledgeGraphNode[]
  edges: UnifiedKnowledgeGraphEdge[]
  roleNodeIdByGraphId: Record<string, string>
}

export interface UnifiedHighlightScope {
  target: UnifiedKnowledgeGraphNode
  nodeIds: Set<string>
  edgeIds: Set<string>
}

/**
 * 将岗位目录摘要投影为轻量预览。目录节点不补造任何 v2.0 业务字段或关系，
 * 用户选择岗位后再通过详情接口加载完整图谱。
 */
export function projectKnowledgeGraphCatalog(
  items: readonly KnowledgeGraphSummary[],
): UnifiedKnowledgeGraph {
  const roleNodeIdByGraphId = Object.fromEntries(
    items.map((item) => [
      item.graph_id,
      `role:${encodeURIComponent(item.graph_id)}`,
    ]),
  )

  return {
    nodes: items.map((item) => ({
      id: roleNodeIdByGraphId[item.graph_id],
      label: item.role_name,
      kind: 'role' as const,
      graphIds: [item.graph_id],
      sourceIds: [item.role_id],
      records: [],
    })),
    edges: [],
    roleNodeIdByGraphId,
  }
}

/** Convert a read-only SQLite projection without altering canonical v2.0 data. */
export function projectIndexedKnowledgeGraph(
  projection: KnowledgeGraphProjection,
): UnifiedKnowledgeGraph {
  const roleNodeIdByGraphId: Record<string, string> = {}
  projection.nodes.forEach((node) => {
    if (node.kind !== 'role' || node.external) return
    node.graph_ids.forEach((graphId) => {
      roleNodeIdByGraphId[graphId] = node.id
    })
  })
  return {
    nodes: projection.nodes.map((node) => ({
      id: node.id,
      label: node.label,
      kind: node.kind,
      graphIds: [...node.graph_ids],
      sourceIds: [...node.source_ids],
      external: node.external,
      properties: { ...node.properties },
      records: [],
    })),
    edges: projection.edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      kind: edge.kind,
      graphIds: [...edge.graph_ids],
      evidenceIds: [...edge.evidence_ids],
      records: [],
    })),
    roleNodeIdByGraphId,
  }
}

function namespacedId(kind: string, graphId: string, sourceId: string) {
  return `${kind}:${encodeURIComponent(graphId)}:${encodeURIComponent(sourceId)}`
}

function normalizedSkillName(name: string) {
  return name.trim().replace(/\s+/g, ' ').toLocaleLowerCase('zh-CN')
}

function skillNodeId(name: string) {
  return `skill:${encodeURIComponent(normalizedSkillName(name))}`
}

function mergeUnique(target: string[], values: readonly string[]) {
  values.forEach((value) => {
    if (!target.includes(value)) target.push(value)
  })
}

/**
 * 将多份严格 v2.0 岗位图谱投影为一个只读全景视图。
 *
 * 源对象不会被改写；同名技能仅在展示层合并，其他图内 ID 使用 graph_id
 * 命名空间隔离，以免不同岗位中的 resp_* / ev_* 发生碰撞。
 */
export function aggregateKnowledgeGraphs(
  graphs: readonly JobKnowledgeGraph[],
): UnifiedKnowledgeGraph {
  const nodeMap = new Map<string, UnifiedKnowledgeGraphNode>()
  const edgeMap = new Map<string, UnifiedKnowledgeGraphEdge>()
  const roleNodeIdByGraphId: Record<string, string> = {}
  const roleNodeIdBySourceId = new Map<string, string>()

  function addNode(node: UnifiedKnowledgeGraphNode) {
    const existing = nodeMap.get(node.id)
    if (!existing) {
      nodeMap.set(node.id, node)
      return
    }
    mergeUnique(existing.graphIds, node.graphIds)
    mergeUnique(existing.sourceIds, node.sourceIds)
    node.records.forEach((record) => {
      if (!existing.records.includes(record)) existing.records.push(record)
    })
    if (!node.external) existing.external = false
  }

  function addEdge(edge: UnifiedKnowledgeGraphEdge) {
    if (!nodeMap.has(edge.source) || !nodeMap.has(edge.target)) return
    const key = `${edge.kind}:${edge.source}:${edge.target}:${edge.parentKind ?? ''}`
    const existing = edgeMap.get(key)
    if (!existing) {
      edgeMap.set(key, edge)
      return
    }
    mergeUnique(existing.graphIds, edge.graphIds)
    mergeUnique(existing.evidenceIds, edge.evidenceIds)
    edge.records.forEach((record) => {
      if (!existing.records.includes(record)) existing.records.push(record)
    })
  }

  graphs.forEach((graph) => {
    const roleNodeId = `role:${encodeURIComponent(graph.graph_id)}`
    roleNodeIdByGraphId[graph.graph_id] = roleNodeId
    roleNodeIdBySourceId.set(graph.role.id, roleNodeId)
    addNode({
      id: roleNodeId,
      label: graph.role.name,
      kind: 'role',
      graphIds: [graph.graph_id],
      sourceIds: [graph.role.id],
      records: [graph.role],
    })
  })

  graphs.forEach((graph) => {
    const roleNodeId = roleNodeIdByGraphId[graph.graph_id]
    const skillIds = new Map(
      graph.skills.map((skill) => [skill.id, skillNodeId(skill.name)] as const),
    )
    const responsibilityIds = new Map<string, string>()
    const evidenceIds = new Map<string, string>()

    graph.skills.forEach((skill) => {
      addNode({
        id: skillNodeId(skill.name),
        label: skill.name,
        kind: 'skill',
        graphIds: [graph.graph_id],
        sourceIds: [skill.id],
        records: [skill],
      })
    })

    graph.responsibilities.forEach((responsibility) => {
      const id = namespacedId('responsibility', graph.graph_id, responsibility.id)
      responsibilityIds.set(responsibility.id, id)
      addNode({
        id,
        label: responsibility.name,
        kind: 'responsibility',
        graphIds: [graph.graph_id],
        sourceIds: [responsibility.id],
        records: [responsibility],
      })
      addEdge({
        id: namespacedId('role-responsibility', graph.graph_id, responsibility.id),
        source: roleNodeId,
        target: id,
        kind: 'role_responsibility',
        graphIds: [graph.graph_id],
        evidenceIds: [...responsibility.evidence_ids],
        records: [responsibility],
      })
    })

    graph.evidences.forEach((evidence) => {
      const id = namespacedId('evidence', graph.graph_id, evidence.id)
      evidenceIds.set(evidence.id, id)
      addNode({
        id,
        label: evidence.company ?? evidence.source_ref,
        kind: 'evidence',
        graphIds: [graph.graph_id],
        sourceIds: [evidence.id],
        records: [evidence],
      })
    })

    graph.requirements.forEach((requirement) => {
      const target = skillIds.get(requirement.skill_id)
      if (!target) return
      addEdge({
        id: namespacedId('requirement', graph.graph_id, requirement.id),
        source: roleNodeId,
        target,
        kind: 'requirement',
        graphIds: [graph.graph_id],
        evidenceIds: [...requirement.evidence_ids],
        records: [requirement],
      })
    })

    graph.prerequisites.forEach((prerequisite) => {
      const source = skillIds.get(prerequisite.from_skill_id)
      const target = skillIds.get(prerequisite.to_skill_id)
      if (!source || !target) return
      addEdge({
        id: namespacedId('prerequisite', graph.graph_id, prerequisite.id),
        source,
        target,
        kind: 'prerequisite',
        graphIds: [graph.graph_id],
        evidenceIds: [...prerequisite.evidence_ids],
        records: [prerequisite],
      })
    })

    graph.responsibility_skills.forEach((relation) => {
      const source = responsibilityIds.get(relation.responsibility_id)
      const target = skillIds.get(relation.skill_id)
      if (!source || !target) return
      addEdge({
        id: namespacedId('responsibility-skill', graph.graph_id, relation.id),
        source,
        target,
        kind: 'responsibility_skill',
        graphIds: [graph.graph_id],
        evidenceIds: [],
        records: [relation],
      })
    })

    graph.related_roles.forEach((relation) => {
      let target = roleNodeIdBySourceId.get(relation.to_role_id)
      if (!target) {
        target = `external-role:${encodeURIComponent(relation.to_role_id)}`
        addNode({
          id: target,
          label: relation.to_role_id,
          kind: 'role',
          graphIds: [graph.graph_id],
          sourceIds: [relation.to_role_id],
          external: true,
          records: [],
        })
      }
      addEdge({
        id: namespacedId('related-role', graph.graph_id, relation.id),
        source: roleNodeId,
        target,
        kind: 'related_role',
        graphIds: [graph.graph_id],
        evidenceIds: [...relation.evidence_ids],
        records: [relation],
      })
    })

    const evidenceSupport = (
      source: string | undefined,
      ids: readonly string[],
      parentKind: EvidenceParentKind,
      record: UnifiedKnowledgeGraphEdge['records'][number],
    ) => {
      if (!source) return
      ids.forEach((evidenceId) => {
        const target = evidenceIds.get(evidenceId)
        if (!target) return
        addEdge({
          id: namespacedId(
            `evidence-${parentKind}`,
            graph.graph_id,
            `${source}-${evidenceId}`,
          ),
          source,
          target,
          kind: 'evidence_support',
          parentKind,
          graphIds: [graph.graph_id],
          evidenceIds: [evidenceId],
          records: [record],
        })
      })
    }

    graph.responsibilities.forEach((item) => evidenceSupport(
      responsibilityIds.get(item.id),
      item.evidence_ids,
      'role_responsibility',
      item,
    ))
    graph.requirements.forEach((item) => evidenceSupport(
      skillIds.get(item.skill_id),
      item.evidence_ids,
      'requirement',
      item,
    ))
    graph.prerequisites.forEach((item) => evidenceSupport(
      skillIds.get(item.to_skill_id),
      item.evidence_ids,
      'prerequisite',
      item,
    ))
    graph.related_roles.forEach((item) => evidenceSupport(
      roleNodeIdBySourceId.get(item.to_role_id)
        ?? `external-role:${encodeURIComponent(item.to_role_id)}`,
      item.evidence_ids,
      'related_role',
      item,
    ))
  })

  return {
    nodes: [...nodeMap.values()],
    edges: [...edgeMap.values()],
    roleNodeIdByGraphId,
  }
}

export function filterUnifiedKnowledgeGraph(
  graph: UnifiedKnowledgeGraph,
  activeKinds: ReadonlySet<UnifiedEdgeKind>,
  showEvidence: boolean,
): UnifiedKnowledgeGraph {
  const edges = graph.edges.filter((edge) => {
    if (edge.kind !== 'evidence_support') return activeKinds.has(edge.kind)
    return showEvidence
      && edge.parentKind !== undefined
      && activeKinds.has(edge.parentKind)
  })
  const connectedNodeIds = new Set(edges.flatMap((edge) => [edge.source, edge.target]))
  const nodes = graph.nodes.filter((node) => {
    if (node.kind === 'role') return true
    if (node.kind === 'evidence') return showEvidence && connectedNodeIds.has(node.id)
    return connectedNodeIds.has(node.id)
  })
  const nodeIds = new Set(nodes.map((node) => node.id))
  return {
    nodes,
    edges: edges.filter(
      (edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target),
    ),
    roleNodeIdByGraphId: graph.roleNodeIdByGraphId,
  }
}

/**
 * Build a dense but bounded classic landing panorama. The projection favors roles
 * with real requirements and the professional skills shared by those roles. It
 * never infers relationships: it only keeps a presentation subset of stored nodes
 * and edges so the complete selection can fit inside three rings.
 */
export function projectClassicOverviewGraph(
  graph: UnifiedKnowledgeGraph,
): UnifiedKnowledgeGraph {
  const roleLimit = 120
  const skillLimit = 240
  const edgeLimit = 520
  const roles = graph.nodes.filter((node) => node.kind === 'role' && !node.external)
  const skills = graph.nodes.filter((node) => node.kind === 'skill' && !node.external)
  const roleIds = new Set(roles.map((node) => node.id))
  const skillIds = new Set(skills.map((node) => node.id))
  const requirementEdges = graph.edges.filter((edge) => (
    edge.kind === 'requirement'
    && roleIds.has(edge.source)
    && skillIds.has(edge.target)
  ))
  const roleDegree = new Map<string, number>()
  requirementEdges.forEach((edge) => {
    roleDegree.set(edge.source, (roleDegree.get(edge.source) ?? 0) + 1)
  })
  const orderedRoles = roles
    .filter((node) => (roleDegree.get(node.id) ?? 0) > 0)
    .sort((left, right) => (
      (roleDegree.get(right.id) ?? 0) - (roleDegree.get(left.id) ?? 0)
      || left.label.localeCompare(right.label, 'zh-CN')
    ))
  const initialRoleIds = new Set(orderedRoles.slice(0, roleLimit).map((node) => node.id))
  const skillDegree = new Map<string, number>()
  requirementEdges.forEach((edge) => {
    if (!initialRoleIds.has(edge.source)) return
    skillDegree.set(edge.target, (skillDegree.get(edge.target) ?? 0) + 1)
  })
  const selectedSkills = skills
    .filter((node) => (skillDegree.get(node.id) ?? 0) > 0)
    .sort((left, right) => (
      (skillDegree.get(right.id) ?? 0) - (skillDegree.get(left.id) ?? 0)
      || left.label.localeCompare(right.label, 'zh-CN')
    ))
    .slice(0, skillLimit)
  const selectedSkillIds = new Set(selectedSkills.map((node) => node.id))
  const rolesLinkedToSelection = new Set(
    requirementEdges
      .filter((edge) => selectedSkillIds.has(edge.target))
      .map((edge) => edge.source),
  )
  const selectedRoles = orderedRoles
    .filter((node) => rolesLinkedToSelection.has(node.id))
    .slice(0, roleLimit)
  const selectedRoleIds = new Set(selectedRoles.map((node) => node.id))
  const connectedSkillIds = new Set(requirementEdges.filter(edge => selectedRoleIds.has(edge.source)).map(edge => edge.target))
  const connectedSkills = selectedSkills.filter(node => connectedSkillIds.has(node.id))
  const nodes = [...selectedRoles, ...connectedSkills]
  const nodeIds = new Set(nodes.map((node) => node.id))
  const connectedRequirementEdges = requirementEdges
    .filter((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target))
    .sort((left, right) => (
      (roleDegree.get(right.source) ?? 0) + (skillDegree.get(right.target) ?? 0)
      - (roleDegree.get(left.source) ?? 0) - (skillDegree.get(left.target) ?? 0)
      || left.id.localeCompare(right.id)
    ))
  const mandatoryEdgeIds = new Set<string>()
  const covered = new Set<string>()
  for (const edge of connectedRequirementEdges) {
    if (!covered.has(edge.source) || !covered.has(edge.target)) mandatoryEdgeIds.add(edge.id)
    covered.add(edge.source)
    covered.add(edge.target)
  }
  const otherEdges = graph.edges.filter((edge) => (
    edge.kind !== 'requirement'
    && nodeIds.has(edge.source)
    && nodeIds.has(edge.target)
  ))
  const orderedEdges = [
    ...connectedRequirementEdges.filter((edge) => mandatoryEdgeIds.has(edge.id)),
    ...connectedRequirementEdges.filter((edge) => !mandatoryEdgeIds.has(edge.id)),
    ...otherEdges,
  ]
  return {
    nodes,
    edges: orderedEdges.slice(0, edgeLimit),
    roleNodeIdByGraphId: Object.fromEntries(
      Object.entries(graph.roleNodeIdByGraphId).filter(([, nodeId]) => nodeIds.has(nodeId)),
    ),
  }
}

/**
 * Keep responsibilities searchable and available to the detail panel while
 * omitting them from the G6 canvas. No replacement relationship is inferred.
 */
export function omitResponsibilitiesFromGraph(
  graph: UnifiedKnowledgeGraph,
): UnifiedKnowledgeGraph {
  const nodes = graph.nodes.filter((node) => node.kind !== 'responsibility')
  const nodeIds = new Set(nodes.map((node) => node.id))
  return {
    nodes,
    edges: graph.edges.filter((edge) => (
      nodeIds.has(edge.source) && nodeIds.has(edge.target)
    )),
    roleNodeIdByGraphId: Object.fromEntries(
      Object.entries(graph.roleNodeIdByGraphId).filter(([, nodeId]) => nodeIds.has(nodeId)),
    ),
  }
}

/**
 * 搜索后保留目标实体、第一层和第二层实体，并保留这些实体之间的全部真实关系。该函数只裁剪展示投影，
 * 不修改或推断任何 schema-v2 业务关系。
 */
export function focusUnifiedKnowledgeGraph(
  graph: UnifiedKnowledgeGraph,
  nodeId: string,
  depth = 2,
): UnifiedKnowledgeGraph {
  if (!nodeId || !graph.nodes.some((node) => node.id === nodeId)) return graph
  const nodeIds = new Set<string>([nodeId])
  let frontier = new Set<string>([nodeId])
  for (let level = 0; level < Math.min(Math.max(depth, 0), 2); level += 1) {
    const next = new Set<string>()
    graph.edges.forEach((edge) => {
      if (frontier.has(edge.source) && !nodeIds.has(edge.target)) next.add(edge.target)
      if (frontier.has(edge.target) && !nodeIds.has(edge.source)) next.add(edge.source)
    })
    next.forEach((id) => nodeIds.add(id))
    frontier = next
    if (frontier.size === 0) break
  }
  const edges = graph.edges.filter(
    (edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target),
  )
  return {
    nodes: graph.nodes.filter((node) => nodeIds.has(node.id)),
    edges,
    roleNodeIdByGraphId: graph.roleNodeIdByGraphId,
  }
}

/**
 * 只沿 v2.0 中已经存在的关系计算展示层高亮范围，不补全或推断新的业务关系。
 */
export function getUnifiedHighlightScope(
  graph: UnifiedKnowledgeGraph,
  nodeId: string,
): UnifiedHighlightScope | null {
  const target = graph.nodes.find((node) => node.id === nodeId)
  if (!target) return null

  const nodeIds = new Set<string>([target.id])
  const edgeIds = new Set<string>()

  const addEdge = (edge: UnifiedKnowledgeGraphEdge) => {
    edgeIds.add(edge.id)
    nodeIds.add(edge.source)
    nodeIds.add(edge.target)
  }

  if (target.kind === 'role' && !target.external) {
    const graphId = target.graphIds[0]
    graph.nodes.forEach((node) => {
      if (node.graphIds.includes(graphId)) nodeIds.add(node.id)
    })
    graph.edges.forEach((edge) => {
      if (edge.graphIds.includes(graphId)) edgeIds.add(edge.id)
    })
  } else if (target.kind === 'skill') {
    graph.edges.forEach((edge) => {
      if (
        (edge.kind === 'requirement' || edge.kind === 'responsibility_skill')
        && (edge.source === target.id || edge.target === target.id)
      ) {
        addEdge(edge)
      }
    })

    const responsibilityIds = new Set(
      graph.nodes
        .filter((node) => node.kind === 'responsibility' && nodeIds.has(node.id))
        .map((node) => node.id),
    )
    graph.edges.forEach((edge) => {
      if (
        edge.kind === 'role_responsibility'
        && (responsibilityIds.has(edge.source) || responsibilityIds.has(edge.target))
      ) {
        addEdge(edge)
      }
    })
  } else if (target.kind === 'responsibility') {
    graph.edges.forEach((edge) => {
      if (
        (edge.kind === 'role_responsibility' || edge.kind === 'responsibility_skill')
        && (edge.source === target.id || edge.target === target.id)
      ) {
        addEdge(edge)
      }
    })
  } else {
    const supportedKinds = target.kind === 'evidence'
      ? new Set<UnifiedEdgeKind>(['evidence_support'])
      : new Set<UnifiedEdgeKind>(['related_role'])
    graph.edges.forEach((edge) => {
      if (
        supportedKinds.has(edge.kind)
        && (edge.source === target.id || edge.target === target.id)
      ) {
        addEdge(edge)
      }
    })
  }

  return { target, nodeIds, edgeIds }
}
