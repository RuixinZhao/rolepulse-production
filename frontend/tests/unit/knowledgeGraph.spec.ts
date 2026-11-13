import { describe, expect, it } from 'vitest'
import {
  knowledgeGraphData,
  knowledgeGraphExampleData,
} from '@/mocks/knowledgeGraph'
import type { JobKnowledgeGraph, KnowledgeGraphSummary } from '@/types/knowledgeGraph'
import {
  isKnowledgeGraphEdgeEnabled,
  projectKnowledgeGraph,
  type EvidenceSupportVisualEdge,
  type KnowledgeGraphVisualEdge,
} from '@/views/graph/knowledgeGraphProjection'
import {
  aggregateKnowledgeGraphs,
  filterUnifiedKnowledgeGraph,
  focusUnifiedKnowledgeGraph,
  getUnifiedHighlightScope,
  omitResponsibilitiesFromGraph,
  projectIndexedKnowledgeGraph,
  projectKnowledgeGraphCatalog,
  projectClassicOverviewGraph,
} from '@/views/graph/unifiedKnowledgeGraph'
import {
  getGraphLayout,
  graphTopologyKey,
  setGraphLayout,
} from '@/components/graph/g6LayoutCache'

function byKind<T extends KnowledgeGraphVisualEdge['kind']>(
  edges: KnowledgeGraphVisualEdge[],
  kind: T,
) {
  return edges.filter(
    (edge): edge is Extract<KnowledgeGraphVisualEdge, { kind: T }> => edge.kind === kind,
  )
}

function expectOnlyKeys(
  value: object,
  keys: string[],
) {
  expect(Object.keys(value).sort()).toEqual([...keys].sort())
}

function expectEvidenceReferences(
  evidenceIds: string[],
  knownEvidenceIds: ReadonlySet<string>,
) {
  evidenceIds.forEach((evidenceId) => {
    expect(knownEvidenceIds.has(evidenceId), `missing evidence ${evidenceId}`).toBe(true)
  })
}

describe('knowledge graph v2.0 projection', () => {
  it('keeps every required top-level field in the complete example', () => {
    expect(Object.keys(knowledgeGraphExampleData)).toEqual([
      'schema_version',
      'graph_id',
      'version_meta',
      'role',
      'responsibilities',
      'skills',
      'requirements',
      'prerequisites',
      'responsibility_skills',
      'related_roles',
      'evidences',
      'emerging_metrics',
    ])
    expect(knowledgeGraphExampleData.schema_version).toBe('2.0')
    expect(knowledgeGraphExampleData.role.type).toBe('role')
    expect(knowledgeGraphExampleData.emerging_metrics).toBeNull()
  })

  it('uses the validated governed JD graph as the live mock', () => {
    expect(knowledgeGraphData.graph_id).toBe('data_annotator_v1')
    expect(knowledgeGraphData.role.name).not.toBe('')
    expect(knowledgeGraphData.responsibilities).toHaveLength(4)
    expect(knowledgeGraphData.skills).toHaveLength(9)
    expect(knowledgeGraphData.requirements).toHaveLength(9)
    expect(knowledgeGraphData.responsibility_skills).toHaveLength(12)
    expect(knowledgeGraphData.evidences).toHaveLength(8)
  })

  it('keeps the governed JD graph within v2.0 fields and reference invariants', () => {
    const graph = knowledgeGraphData
    const skillIds = new Set(graph.skills.map((skill) => skill.id))
    const responsibilityIds = new Set(
      graph.responsibilities.map((responsibility) => responsibility.id),
    )
    const evidenceIds = new Set(graph.evidences.map((evidence) => evidence.id))

    expectOnlyKeys(graph, [
      'schema_version',
      'graph_id',
      'version_meta',
      'role',
      'responsibilities',
      'skills',
      'requirements',
      'prerequisites',
      'responsibility_skills',
      'related_roles',
      'evidences',
      'emerging_metrics',
    ])
    expectOnlyKeys(graph.role, [
      'id',
      'type',
      'name',
      'definition',
      'experience_years_min',
      'experience_years_max',
      'education_min',
      'industries',
    ])
    expectOnlyKeys(graph.version_meta, [
      'content_version',
      'based_on',
      'status',
      'created_at',
      'effective_from',
      'change_summary',
    ])
    expect(graph.schema_version).toBe('2.0')
    expect(graph.role.id).toMatch(/^role_[a-z0-9_]+$/)
    expect(graph.role.type).toBe('role')
    graph.version_meta.change_summary.forEach((change) => {
      expectOnlyKeys(change, [
        'change_type',
        'target_skill_id',
        'note',
        'evidence_ids',
      ])
      expectEvidenceReferences(change.evidence_ids, evidenceIds)
    })
    graph.responsibilities.forEach((responsibility) => {
      expectOnlyKeys(responsibility, [
        'id',
        'type',
        'name',
        'description',
        'evidence_ids',
      ])
      expect(responsibility.id).toMatch(/^resp_[a-z0-9_]+$/)
      expect(responsibility.type).toBe('responsibility')
      expectEvidenceReferences(responsibility.evidence_ids, evidenceIds)
      expect(
        graph.responsibility_skills.some(
          (relation) => relation.responsibility_id === responsibility.id,
        ),
        `responsibility ${responsibility.id} has no skill`,
      ).toBe(true)
    })
    graph.skills.forEach((skill) => {
      expectOnlyKeys(skill, ['id', 'type', 'name', 'aliases', 'category'])
      expect(skill.id).toMatch(/^skill_[a-z0-9_]+$/)
      expect(skill.type).toBe('skill')
      expect([
        'programming_language',
        'framework',
        'tool',
        'foundation',
        'domain',
        'soft_skill',
      ]).toContain(skill.category)
    })
    graph.requirements.forEach((requirement) => {
      expectOnlyKeys(requirement, [
        'id',
        'role_id',
        'skill_id',
        'required_level',
        'requirement_type',
        'weight',
        'evidence_ids',
      ])
      expect(requirement.id).toMatch(/^req_[a-z0-9_]+$/)
      expect(requirement.role_id).toBe(graph.role.id)
      expect(skillIds.has(requirement.skill_id)).toBe(true)
      expect(['required', 'optional']).toContain(requirement.requirement_type)
      expect(requirement.required_level).toBeGreaterThanOrEqual(1)
      expect(requirement.required_level).toBeLessThanOrEqual(4)
      expect(requirement.weight).toBeGreaterThanOrEqual(0)
      expect(requirement.weight).toBeLessThanOrEqual(1)
      expectEvidenceReferences(requirement.evidence_ids, evidenceIds)
    })
    graph.prerequisites.forEach((prerequisite) => {
      expectOnlyKeys(prerequisite, [
        'id',
        'from_skill_id',
        'to_skill_id',
        'evidence_ids',
      ])
      expect(prerequisite.id).toMatch(/^pre_[a-z0-9_]+$/)
      expect(skillIds.has(prerequisite.from_skill_id)).toBe(true)
      expect(skillIds.has(prerequisite.to_skill_id)).toBe(true)
      expect(prerequisite.from_skill_id).not.toBe(prerequisite.to_skill_id)
      expectEvidenceReferences(prerequisite.evidence_ids, evidenceIds)
    })
    graph.responsibility_skills.forEach((relation) => {
      expectOnlyKeys(relation, ['id', 'responsibility_id', 'skill_id'])
      expect(relation.id).toMatch(/^rs_[a-z0-9_]+$/)
      expect(responsibilityIds.has(relation.responsibility_id)).toBe(true)
      expect(skillIds.has(relation.skill_id)).toBe(true)
    })
    graph.related_roles.forEach((relation) => {
      expectOnlyKeys(relation, [
        'id',
        'from_role_id',
        'to_role_id',
        'relation_type',
        'similarity',
        'note',
        'evidence_ids',
      ])
      expect(relation.id).toMatch(/^rel_[a-z0-9_]+$/)
      expect(relation.from_role_id).toBe(graph.role.id)
      expect(relation.to_role_id).toMatch(/^role_[a-z0-9_]+$/)
      expect(['similar_to', 'transition_to', 'evolved_from']).toContain(
        relation.relation_type,
      )
      if (relation.similarity !== null) {
        expect(relation.similarity).toBeGreaterThanOrEqual(0)
        expect(relation.similarity).toBeLessThanOrEqual(1)
      }
      expectEvidenceReferences(relation.evidence_ids, evidenceIds)
    })
    graph.evidences.forEach((evidence) => {
      expectOnlyKeys(evidence, [
        'id',
        'source_type',
        'source_ref',
        'company',
        'observed_at',
        'stance',
        'excerpt',
        'confidence',
      ])
      expect(evidence.id).toMatch(/^ev_[0-9]+$/)
      expect(['jd', 'report', 'interview', 'other']).toContain(
        evidence.source_type,
      )
      expect(['support', 'oppose']).toContain(evidence.stance)
      expect(evidence.excerpt.length).toBeLessThanOrEqual(200)
      expect(evidence.confidence).toBeGreaterThanOrEqual(0)
      expect(evidence.confidence).toBeLessThanOrEqual(1)
    })
    if (graph.emerging_metrics) {
      expectOnlyKeys(graph.emerging_metrics, [
        'first_seen_at',
        'growth_rate',
        'independent_company_count',
        'independent_source_count',
        'valid_jd_count',
        'novelty',
        'stage',
        'confidence',
      ])
    }

    expect(skillIds.size).toBe(graph.skills.length)
    expect(responsibilityIds.size).toBe(graph.responsibilities.length)
    expect(evidenceIds.size).toBe(graph.evidences.length)
    for (const relations of [
      graph.requirements,
      graph.prerequisites,
      graph.responsibility_skills,
      graph.related_roles,
    ]) {
      expect(new Set(relations.map((relation) => relation.id)).size).toBe(
        relations.length,
      )
    }
  })

  it('projects only the four v2.0 business node kinds and one external role placeholder', () => {
    const projection = projectKnowledgeGraph(knowledgeGraphExampleData)

    expect(new Set(projection.nodes.map((node) => node.kind))).toEqual(
      new Set(['role', 'responsibility', 'skill', 'evidence']),
    )
    expect(projection.nodes.filter((node) => node.kind === 'role')).toHaveLength(2)
    expect(projection.nodes.filter((node) => node.kind === 'responsibility')).toHaveLength(2)
    expect(projection.nodes.filter((node) => node.kind === 'skill')).toHaveLength(3)
    expect(projection.nodes.filter((node) => node.kind === 'evidence')).toHaveLength(2)

    const externalRole = projection.nodes.find((node) => node.id === 'role_platform_engineer')
    expect(externalRole).toMatchObject({
      label: 'role_platform_engineer',
      kind: 'role',
      external: true,
    })

    const framework = projection.nodes.find((node) => node.id === 'skill_fastapi')
    expect(framework?.kind).toBe('skill')
    expect(framework?.record).toMatchObject({ type: 'skill', category: 'framework' })
  })

  it('preserves all four schema relation arrays as directed edges with their attributes', () => {
    const projection = projectKnowledgeGraph(knowledgeGraphExampleData)

    expect(byKind(projection.edges, 'requirement')).toHaveLength(3)
    expect(byKind(projection.edges, 'prerequisite')).toHaveLength(2)
    expect(byKind(projection.edges, 'responsibility_skill')).toHaveLength(3)
    expect(byKind(projection.edges, 'related_role')).toHaveLength(1)

    const pythonRequirement = byKind(projection.edges, 'requirement').find(
      (edge) => edge.id === 'req_backend_engineer_python',
    )
    expect(pythonRequirement).toMatchObject({
      source: 'role_backend_engineer',
      target: 'skill_python',
      record: {
        required_level: 3,
        requirement_type: 'required',
        weight: 1,
        evidence_ids: ['ev_000001'],
      },
    })

    const pythonToFastApi = byKind(projection.edges, 'prerequisite').find(
      (edge) => edge.id === 'pre_python_fastapi',
    )
    expect(pythonToFastApi).toMatchObject({
      source: 'skill_python',
      target: 'skill_fastapi',
    })

    expect(byKind(projection.edges, 'related_role')[0]).toMatchObject({
      source: 'role_backend_engineer',
      target: 'role_platform_engineer',
      record: {
        relation_type: 'similar_to',
        similarity: 0.72,
        note: '技能栈高度重叠，可作为职业迁移方向。',
      },
    })
  })

  it('creates evidence support lines for every v2.0 evidence-bearing object', () => {
    const graph: JobKnowledgeGraph = structuredClone(knowledgeGraphExampleData)
    graph.version_meta.change_summary = [
      {
        change_type: 'added',
        target_skill_id: 'skill_fastapi',
        note: 'FastAPI 出现频率上升',
        evidence_ids: ['ev_000001'],
      },
    ]
    graph.prerequisites[0].evidence_ids = ['ev_000002']
    graph.related_roles[0].evidence_ids = ['ev_000001']

    const supportEdges = byKind(
      projectKnowledgeGraph(graph).edges,
      'evidence_support',
    ) as EvidenceSupportVisualEdge[]

    expect(new Set(supportEdges.map((edge) => edge.record.supported_kind))).toEqual(
      new Set([
        'responsibility',
        'requirement',
        'prerequisite',
        'related_role',
        'change_record',
      ]),
    )
    expect(supportEdges).toContainEqual(
      expect.objectContaining({
        source: 'skill_fastapi',
        target: 'ev_000001',
        record: expect.objectContaining({
          supported_kind: 'change_record',
          evidence_id: 'ev_000001',
        }),
      }),
    )
  })

  it('filters evidence support lines with the relation that owns their conclusion', () => {
    const projection = projectKnowledgeGraph(knowledgeGraphExampleData)
    const supportEdges = byKind(projection.edges, 'evidence_support')
    const activeKinds = new Set<KnowledgeGraphVisualEdge['kind']>([
      'role_responsibility',
    ])

    expect(
      supportEdges.filter(
        (edge) => edge.record.supported_kind === 'responsibility',
      ).every(
        (edge) => isKnowledgeGraphEdgeEnabled(edge, activeKinds, true),
      ),
    ).toBe(true)
    expect(
      supportEdges.filter(
        (edge) => edge.record.supported_kind === 'requirement',
      ).every(
        (edge) => !isKnowledgeGraphEdgeEnabled(edge, activeKinds, true),
      ),
    ).toBe(true)
    expect(
      supportEdges.every(
        (edge) => !isKnowledgeGraphEdgeEnabled(edge, activeKinds, false),
      ),
    ).toBe(true)
  })

  it('does not mutate the source graph and never creates dangling evidence support lines', () => {
    const graph: JobKnowledgeGraph = structuredClone(knowledgeGraphExampleData)
    graph.requirements[0].evidence_ids = ['ev_missing']
    graph.version_meta.change_summary = [
      {
        change_type: 'removed',
        target_skill_id: 'skill_removed_from_current_version',
        note: '该技能已从当前版本移除',
        evidence_ids: ['ev_000001'],
      },
    ]
    const before = structuredClone(graph)

    const projection = projectKnowledgeGraph(graph)

    expect(graph).toEqual(before)
    expect(
      byKind(projection.edges, 'evidence_support').some(
        (edge) => edge.target === 'ev_missing',
      ),
    ).toBe(false)
    expect(
      byKind(projection.edges, 'evidence_support').some(
        (edge) => edge.source === 'skill_removed_from_current_version',
      ),
    ).toBe(false)
    const nodeIds = new Set(projection.nodes.map((node) => node.id))
    expect(projection.edges.every((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target))).toBe(true)
  })
})

describe('unified AntV G6 presentation projection', () => {
  it('projects catalog summaries without loading or mutating graph details', () => {
    const summaries: KnowledgeGraphSummary[] = [
      {
        graph_id: 'backend_engineer_v1',
        role_id: 'role_backend_engineer',
        role_name: '后端工程师',
        status: 'published',
        content_version: 1,
        created_at: '2026-07-24',
        responsibility_count: 4,
        skill_count: 9,
        evidence_count: 8,
      },
      {
        graph_id: 'data_annotator_v1',
        role_id: 'role_data_annotator',
        role_name: '数据标注员',
        status: 'draft',
        content_version: 2,
        created_at: '2026-08-01',
        responsibility_count: 3,
        skill_count: 7,
        evidence_count: 5,
      },
    ]
    const before = structuredClone(summaries)

    const projection = projectKnowledgeGraphCatalog(summaries)

    expect(projection.nodes).toHaveLength(2)
    expect(projection.nodes.every((node) => node.kind === 'role')).toBe(true)
    expect(projection.nodes.every((node) => node.records.length === 0)).toBe(true)
    expect(projection.edges).toEqual([])
    expect(projection.roleNodeIdByGraphId.backend_engineer_v1).toBeDefined()
    expect(summaries).toEqual(before)
  })

  function twoRolesWithSharedSkills() {
    const first: JobKnowledgeGraph = structuredClone(knowledgeGraphExampleData)
    const second: JobKnowledgeGraph = structuredClone(knowledgeGraphExampleData)
    second.graph_id = 'platform_engineer_v1'
    second.role.id = 'role_platform_engineer'
    second.role.name = '平台工程师'
    second.requirements.forEach((item) => {
      item.role_id = second.role.id
    })
    second.related_roles.forEach((item) => {
      item.from_role_id = second.role.id
      item.to_role_id = first.role.id
    })
    return [first, second] as const
  }

  it('combines every role into one view and reuses same-name skill nodes', () => {
    const graphs = twoRolesWithSharedSkills()
    const before = structuredClone(graphs)
    const unified = aggregateKnowledgeGraphs(graphs)

    expect(unified.nodes.filter((node) => node.kind === 'role' && !node.external)).toHaveLength(2)
    expect(unified.nodes.filter((node) => node.kind === 'skill')).toHaveLength(3)
    expect(unified.nodes.filter((node) => node.kind === 'responsibility')).toHaveLength(4)
    expect(unified.nodes.filter((node) => node.kind === 'evidence')).toHaveLength(4)

    const python = unified.nodes.find((node) => node.label === 'Python')
    expect(python?.graphIds).toEqual([
      knowledgeGraphExampleData.graph_id,
      'platform_engineer_v1',
    ])
    expect(
      unified.edges.filter(
        (edge) => edge.kind === 'requirement' && edge.target === python?.id,
      ),
    ).toHaveLength(2)
    expect(unified.roleNodeIdByGraphId.platform_engineer_v1).toBeDefined()
    expect(graphs).toEqual(before)
  })

  it('builds a bounded classic overview from connected roles and skills', () => {
    const unified = aggregateKnowledgeGraphs(twoRolesWithSharedSkills())
    const before = structuredClone(unified)
    const overview = projectClassicOverviewGraph(unified)
    const nodeIds = new Set(overview.nodes.map((node) => node.id))

    expect(overview.nodes.filter((node) => node.kind === 'role')).toHaveLength(2)
    expect(overview.nodes.filter((node) => node.kind === 'skill')).toHaveLength(3)
    expect(overview.nodes.every((node) => !node.external)).toBe(true)
    expect(overview.edges.every((edge) => (
      nodeIds.has(edge.source)
      && nodeIds.has(edge.target)
    ))).toBe(true)
    expect(overview.nodes.every((node) => overview.edges.some((edge) => (
      edge.source === node.id || edge.target === node.id
    )))).toBe(true)
    expect(Object.keys(overview.roleNodeIdByGraphId)).toHaveLength(2)
    expect(unified).toEqual(before)
  })

  it('namespaces graph-local evidence IDs and hides evidence as a presentation filter', () => {
    const unified = aggregateKnowledgeGraphs(twoRolesWithSharedSkills())
    const evidenceNodes = unified.nodes.filter((node) => node.kind === 'evidence')

    expect(new Set(evidenceNodes.map((node) => node.id)).size).toBe(4)
    expect(evidenceNodes.filter((node) => node.sourceIds.includes('ev_000001'))).toHaveLength(2)

    const withoutEvidence = filterUnifiedKnowledgeGraph(
      unified,
      new Set(['requirement', 'role_responsibility']),
      false,
    )
    expect(withoutEvidence.nodes.some((node) => node.kind === 'evidence')).toBe(false)
    expect(withoutEvidence.edges.some((edge) => edge.kind === 'evidence_support')).toBe(false)

    const withEvidence = filterUnifiedKnowledgeGraph(
      unified,
      new Set(['requirement']),
      true,
    )
    expect(withEvidence.nodes.some((node) => node.kind === 'evidence')).toBe(true)
    expect(withEvidence.edges.every((edge) => (
      edge.kind === 'requirement' || edge.kind === 'evidence_support'
    ))).toBe(true)
  })

  it('highlights a searched skill through its real responsibilities to every matching role', () => {
    const unified = aggregateKnowledgeGraphs(twoRolesWithSharedSkills())
    const python = unified.nodes.find((node) => node.label === 'Python')
    const http = unified.nodes.find((node) => node.label === 'HTTP 基础')
    const scope = getUnifiedHighlightScope(unified, python?.id ?? '')

    expect(scope).not.toBeNull()
    const highlightedNodes = unified.nodes.filter((node) => scope?.nodeIds.has(node.id))
    const highlightedEdges = unified.edges.filter((edge) => scope?.edgeIds.has(edge.id))

    expect(highlightedNodes.filter((node) => node.kind === 'role' && !node.external)).toHaveLength(2)
    expect(highlightedNodes.filter((node) => node.kind === 'responsibility')).toHaveLength(2)
    expect(scope?.nodeIds.has(http?.id ?? '')).toBe(false)
    expect(new Set(highlightedEdges.map((edge) => edge.kind))).toEqual(new Set([
      'requirement',
      'responsibility_skill',
      'role_responsibility',
    ]))
  })

  it('highlights a searched responsibility with its owning role and linked skills', () => {
    const unified = aggregateKnowledgeGraphs(twoRolesWithSharedSkills())
    const responsibility = unified.nodes.find((node) => (
      node.kind === 'responsibility'
      && node.label === '设计与实现后端 API'
      && node.graphIds.includes(knowledgeGraphExampleData.graph_id)
    ))
    const scope = getUnifiedHighlightScope(unified, responsibility?.id ?? '')
    const highlightedNodes = unified.nodes.filter((node) => scope?.nodeIds.has(node.id))

    expect(highlightedNodes.filter((node) => node.kind === 'role' && !node.external)).toHaveLength(1)
    expect(
      highlightedNodes.filter((node) => node.kind === 'skill').map((node) => node.label),
    ).toEqual(expect.arrayContaining(['Python', 'FastAPI']))
    expect(highlightedNodes.some((node) => node.label === 'HTTP 基础')).toBe(false)
  })

  it('keeps a complete two-hop search subgraph instead of a one-hop star', () => {
    const unified = aggregateKnowledgeGraphs(twoRolesWithSharedSkills())
    const python = unified.nodes.find((node) => node.label === 'Python')
    const focused = focusUnifiedKnowledgeGraph(unified, python?.id ?? '', 2)
    const focusedNodeIds = new Set(focused.nodes.map((node) => node.id))

    expect(focused.nodes.some((node) => node.label === 'Python')).toBe(true)
    expect(focused.nodes.filter((node) => node.kind === 'role' && !node.external)).toHaveLength(2)
    expect(focused.nodes.some((node) => node.kind === 'responsibility')).toBe(true)
    expect(focused.edges.some((edge) => (
      edge.source !== python?.id && edge.target !== python?.id
    ))).toBe(true)
    expect(focused.edges.every((edge) => (
      focusedNodeIds.has(edge.source) && focusedNodeIds.has(edge.target)
    ))).toBe(true)
  })

  it('hides responsibilities from the canvas without changing two-hop data', () => {
    const twoHop = aggregateKnowledgeGraphs(twoRolesWithSharedSkills())
    const before = structuredClone(twoHop)
    const canvas = omitResponsibilitiesFromGraph(twoHop)
    const canvasNodeIds = new Set(canvas.nodes.map((node) => node.id))

    expect(canvas.nodes.some((node) => node.kind === 'responsibility')).toBe(false)
    expect(canvas.nodes.some((node) => node.kind === 'role')).toBe(true)
    expect(canvas.nodes.some((node) => node.kind === 'skill')).toBe(true)
    expect(canvas.edges.every((edge) => (
      canvasNodeIds.has(edge.source) && canvasNodeIds.has(edge.target)
    ))).toBe(true)
    expect(canvas.edges.some((edge) => edge.kind === 'role_responsibility')).toBe(false)
    expect(canvas.edges.some((edge) => edge.kind === 'responsibility_skill')).toBe(false)
    expect(twoHop).toEqual(before)
  })

  it('projects the SQLite read model without changing its real entity identities', () => {
    const projected = projectIndexedKnowledgeGraph({
      nodes: [
        {
          id: 'role:backend',
          label: '后端工程师',
          kind: 'role',
          graph_ids: ['backend_v1'],
          source_ids: ['role_backend'],
          external: false,
          properties: { summary: '构建服务端系统' },
        },
        {
          id: 'skill:python',
          label: 'Python',
          kind: 'skill',
          graph_ids: ['backend_v1'],
          source_ids: ['skill_python'],
          external: false,
          properties: {},
        },
      ],
      edges: [{
        id: 'edge:requires',
        source: 'role:backend',
        target: 'skill:python',
        kind: 'requirement',
        graph_ids: ['backend_v1'],
        evidence_ids: ['ev_1'],
        properties: {},
      }],
      focus_node_id: 'skill:python',
      depth: 2,
      source_graph_count: 1,
      generated_from: 'local_sqlite_v2_index',
    })

    expect(projected.roleNodeIdByGraphId.backend_v1).toBe('role:backend')
    expect(projected.nodes.find((node) => node.id === 'role:backend')?.properties?.summary)
      .toBe('构建服务端系统')
    expect(projected.edges[0]).toMatchObject({
      source: 'role:backend',
      target: 'skill:python',
      kind: 'requirement',
    })
  })
})

describe('G6 topology layout cache', () => {
  it('keeps the same cache key when API order changes', () => {
    const graph = aggregateKnowledgeGraphs([knowledgeGraphData])
    const reordered = {
      ...graph,
      nodes: [...graph.nodes].reverse(),
      edges: [...graph.edges].reverse(),
    }

    expect(graphTopologyKey(reordered)).toBe(graphTopologyKey(graph))
  })

  it('uses separate cache keys for different search focus nodes', () => {
    const graph = aggregateKnowledgeGraphs([knowledgeGraphData])

    expect(graphTopologyKey(graph, 'skill:python'))
      .not.toBe(graphTopologyKey(graph, 'role:backend'))
  })

  it('restores every node position for the same topology', () => {
    const graph = aggregateKnowledgeGraphs([knowledgeGraphData])
    const positions = Object.fromEntries(
      graph.nodes.map((node, index) => [node.id, { x: index * 11, y: index * 7 }]),
    )

    setGraphLayout(graph, positions)

    expect(getGraphLayout(graph)).toEqual(positions)
  })
})
