import type {
  UnifiedKnowledgeGraph,
  UnifiedKnowledgeGraphNode,
  UnifiedNodeKind,
} from '@/views/graph/unifiedKnowledgeGraph'
import type { GraphLayoutPositions } from './g6LayoutCache'

export function twoHopRingLayout(
  graph: UnifiedKnowledgeGraph,
  focusNodeId: string,
): GraphLayoutPositions | null {
  if (!focusNodeId || !graph.nodes.some((node) => node.id === focusNodeId)) return null

  const adjacency = new Map(graph.nodes.map((node) => [node.id, new Set<string>()]))
  graph.edges.forEach((edge) => {
    adjacency.get(edge.source)?.add(edge.target)
    adjacency.get(edge.target)?.add(edge.source)
  })
  const depthByNodeId = new Map<string, number>([[focusNodeId, 0]])
  let frontier = [focusNodeId]
  for (let depth = 1; depth <= 2; depth += 1) {
    const next: string[] = []
    frontier.forEach((nodeId) => {
      adjacency.get(nodeId)?.forEach((neighborId) => {
        if (depthByNodeId.has(neighborId)) return
        depthByNodeId.set(neighborId, depth)
        next.push(neighborId)
      })
    })
    frontier = next
  }

  const kindOrder: Record<UnifiedNodeKind, number> = {
    role: 0,
    responsibility: 1,
    skill: 2,
    evidence: 3,
  }
  const orderedLayer = (depth: number) => graph.nodes
    .filter((node) => (depthByNodeId.get(node.id) ?? 2) === depth)
    .sort((left, right) => (
      kindOrder[left.kind] - kindOrder[right.kind]
      || (adjacency.get(right.id)?.size ?? 0) - (adjacency.get(left.id)?.size ?? 0)
      || (left.graphIds[0] ?? '').localeCompare(right.graphIds[0] ?? '', 'zh-CN')
      || left.label.localeCompare(right.label, 'zh-CN')
    ))

  const positions: GraphLayoutPositions = { [focusNodeId]: { x: 0, y: 0 } }
  let radius = 280
  let ringIndex = 0
  ;[1, 2].forEach((depth) => {
    const remaining = orderedLayer(depth)
    while (remaining.length > 0) {
      const capacity = Math.max(12, Math.floor((2 * Math.PI * radius) / 112))
      const ring = remaining.splice(0, capacity)
      const step = (2 * Math.PI) / ring.length
      const startAngle = -Math.PI / 2 + (ringIndex % 2 === 0 ? 0 : step / 2)
      ring.forEach((node, index) => {
        const angle = startAngle + index * step
        positions[node.id] = {
          x: Math.cos(angle) * radius,
          y: Math.sin(angle) * radius,
        }
      })
      radius += depth === 1 ? 170 : 145
      ringIndex += 1
    }
    radius += 90
  })
  return positions
}

export function classicOverviewSixRingLayout(
  graph: UnifiedKnowledgeGraph,
): GraphLayoutPositions | null {
  if (
    graph.nodes.length < 24
    || graph.nodes.some((node) => node.kind !== 'role' && node.kind !== 'skill')
  ) return null

  const roles = graph.nodes.filter((node) => node.kind === 'role')
  const skills = graph.nodes.filter((node) => node.kind === 'skill')
  if (roles.length === 0 || skills.length === 0) return null
  const splitIntoThreeRings = (nodes: UnifiedKnowledgeGraphNode[]) => {
    const base = Math.floor(nodes.length / 3)
    const remainder = nodes.length % 3
    let offset = 0
    return Array.from({ length: 3 }, (_, index) => {
      const size = base + (index < remainder ? 1 : 0)
      const ring = nodes.slice(offset, offset + size)
      offset += size
      return ring
    })
  }
  const roleRings = splitIntoThreeRings(roles)
  const skillRings = splitIntoThreeRings(skills)
  const rings = [
    { nodes: roleRings[0], radius: 145, phase: -Math.PI / 2 },
    { nodes: roleRings[1], radius: 220, phase: -Math.PI / 2 + 0.04 },
    { nodes: roleRings[2], radius: 295, phase: -Math.PI / 2 + 0.02 },
    { nodes: skillRings[0], radius: 365, phase: -Math.PI / 2 + 0.03 },
    { nodes: skillRings[1], radius: 435, phase: -Math.PI / 2 + 0.01 },
    { nodes: skillRings[2], radius: 505, phase: -Math.PI / 2 + 0.025 },
  ]
  const positions: GraphLayoutPositions = {}
  rings.forEach((ring) => {
    if (ring.nodes.length === 0) return
    const step = (2 * Math.PI) / ring.nodes.length
    ring.nodes.forEach((node, index) => {
      const angle = ring.phase + index * step
      positions[node.id] = {
        x: Math.cos(angle) * ring.radius,
        y: Math.sin(angle) * ring.radius,
      }
    })
  })
  return positions
}
