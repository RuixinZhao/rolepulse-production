import type {
  UnifiedKnowledgeGraph,
  UnifiedKnowledgeGraphNode,
  UnifiedNodeKind,
} from '@/views/graph/unifiedKnowledgeGraph'

export interface NebulaPosition {
  x: number
  y: number
  z: number
}

export type NebulaLayoutPositions = Record<string, NebulaPosition>
export type NebulaTheme = 'dark' | 'light'

interface Vector3Like {
  x: number
  y: number
  z: number
}

const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5))

function stableHash(value: string) {
  let hash = 2166136261
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index)
    hash = Math.imul(hash, 16777619)
  }
  return hash >>> 0
}

function sortNodes(nodes: readonly UnifiedKnowledgeGraphNode[]) {
  const kindOrder: Record<UnifiedNodeKind, number> = {
    role: 0,
    responsibility: 1,
    skill: 2,
    evidence: 3,
  }
  return [...nodes].sort((left, right) => (
    kindOrder[left.kind] - kindOrder[right.kind]
    || stableHash(left.id) - stableHash(right.id)
    || left.label.localeCompare(right.label, 'zh-CN')
  ))
}

function normalize(vector: Vector3Like): Vector3Like {
  const length = Math.hypot(vector.x, vector.y, vector.z) || 1
  return {
    x: vector.x / length,
    y: vector.y / length,
    z: vector.z / length,
  }
}

function cross(left: Vector3Like, right: Vector3Like): Vector3Like {
  return {
    x: left.y * right.z - left.z * right.y,
    y: left.z * right.x - left.x * right.z,
    z: left.x * right.y - left.y * right.x,
  }
}

function scale(vector: Vector3Like, amount: number): Vector3Like {
  return {
    x: vector.x * amount,
    y: vector.y * amount,
    z: vector.z * amount,
  }
}

function fibonacciDirection(index: number, count: number, phase = 0): Vector3Like {
  const vertical = 1 - (2 * (index + 0.5)) / Math.max(count, 1)
  const shell = Math.sqrt(Math.max(0, 1 - vertical * vertical))
  const angle = index * GOLDEN_ANGLE + phase
  return {
    x: Math.cos(angle) * shell,
    y: vertical,
    z: Math.sin(angle) * shell,
  }
}

function graphAdjacency(graph: UnifiedKnowledgeGraph) {
  const adjacency = new Map(graph.nodes.map((node) => [node.id, new Set<string>()]))
  graph.edges.forEach((edge) => {
    adjacency.get(edge.source)?.add(edge.target)
    adjacency.get(edge.target)?.add(edge.source)
  })
  return adjacency
}

function perturbedDirection(base: Vector3Like, seed: number): Vector3Like {
  const normalizedBase = normalize(base)
  const reference = Math.abs(normalizedBase.z) < 0.88
    ? { x: 0, y: 0, z: 1 }
    : { x: 0, y: 1, z: 0 }
  const tangentA = normalize(cross(normalizedBase, reference))
  const tangentB = normalize(cross(normalizedBase, tangentA))
  const jitterA = ((seed % 997) / 996 - 0.5) * 0.7
  const jitterB = (((seed >>> 9) % 991) / 990 - 0.5) * 0.7
  return normalize({
    x: normalizedBase.x + tangentA.x * jitterA + tangentB.x * jitterB,
    y: normalizedBase.y + tangentA.y * jitterA + tangentB.y * jitterB,
    z: normalizedBase.z + tangentA.z * jitterA + tangentB.z * jitterB,
  })
}

/**
 * 为现有真实节点计算稳定三维坐标。岗位位于内层球面，专业技能优先沿其关联岗位
 * 的方向分簇到外层球壳；函数不会新增节点、边或业务含义。
 */
export function createNebulaLayout(
  graph: UnifiedKnowledgeGraph,
): NebulaLayoutPositions {
  const positions: NebulaLayoutPositions = {}
  const adjacency = graphAdjacency(graph)
  const roles = sortNodes(graph.nodes.filter((node) => node.kind === 'role'))
  const skills = sortNodes(graph.nodes.filter((node) => node.kind === 'skill'))
  const remainder = sortNodes(graph.nodes.filter(
    (node) => node.kind !== 'role' && node.kind !== 'skill',
  ))

  roles.forEach((node, index) => {
    const phase = (stableHash(node.id) % 360) * (Math.PI / 180) * 0.04
    const direction = fibonacciDirection(index, roles.length, phase)
    const radius = 245 + (stableHash(node.id) % 42)
    positions[node.id] = scale(direction, radius)
  })

  const roleIdSet = new Set(roles.map((node) => node.id))
  skills.forEach((node, index) => {
    const relatedRoles = [...(adjacency.get(node.id) ?? [])]
      .filter((id) => roleIdSet.has(id))
      .flatMap((id) => positions[id] ? [normalize(positions[id])] : [])
    const fallback = fibonacciDirection(
      index,
      skills.length,
      (stableHash(node.id) % 360) * (Math.PI / 180) * 0.05,
    )
    const centroid = relatedRoles.reduce<Vector3Like>(
      (sum, item) => ({
        x: sum.x + item.x,
        y: sum.y + item.y,
        z: sum.z + item.z,
      }),
      { x: 0, y: 0, z: 0 },
    )
    const base = Math.hypot(centroid.x, centroid.y, centroid.z) > 0.18
      ? centroid
      : fallback
    const direction = perturbedDirection(base, stableHash(node.id))
    const radius = 470 + (stableHash(node.id) % 135)
    positions[node.id] = scale(direction, radius)
  })

  remainder.forEach((node, index) => {
    const direction = fibonacciDirection(index, remainder.length)
    positions[node.id] = scale(direction, 650 + (stableHash(node.id) % 80))
  })

  return positions
}

export function nebulaColor(
  node: Pick<UnifiedKnowledgeGraphNode, 'id' | 'kind' | 'external'>,
  theme: NebulaTheme = 'dark',
) {
  if (theme === 'light') {
    if (node.external) return '#c94f00'
    if (node.kind === 'role') {
      const rolePalette = ['#006fd6', '#008ba5', '#007d69']
      return rolePalette[stableHash(node.id) % rolePalette.length]
    }
    if (node.kind === 'responsibility') return '#6436cf'
    if (node.kind === 'evidence') return '#b65e00'
    const palette = ['#0066ff', '#008fa8', '#1d4ed8', '#6938d3', '#b7269a', '#d76b00', '#00865f']
    return palette[stableHash(node.id) % palette.length]
  }
  if (node.external) return '#ff8a24'
  if (node.kind === 'role') {
    const rolePalette = ['#00e5ff', '#2f8cff', '#31e6b1']
    return rolePalette[stableHash(node.id) % rolePalette.length]
  }
  if (node.kind === 'responsibility') return '#9b5cff'
  if (node.kind === 'evidence') return '#ffb62e'
  const palette = ['#00e7ff', '#20d6c2', '#2e8cff', '#6d63ff', '#a94dff', '#ff3f96', '#f2a33a', '#35c995']
  return palette[stableHash(node.id) % palette.length]
}
