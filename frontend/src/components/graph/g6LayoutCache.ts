import type { UnifiedKnowledgeGraph } from '@/views/graph/unifiedKnowledgeGraph'

export interface GraphLayoutPoint {
  x: number
  y: number
}

export type GraphLayoutPositions = Record<string, GraphLayoutPoint>

interface StoredLayout {
  topologyKey: string
  positions: GraphLayoutPositions
}

// v6 persists deterministic concentric/radial layouts across browser restarts.
const CACHE_VERSION = 'v6'
const memoryCache = new Map<string, GraphLayoutPositions>()

function hashText(value: string) {
  let hash = 2166136261
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index)
    hash = Math.imul(hash, 16777619)
  }
  return (hash >>> 0).toString(36)
}

export function graphTopologyKey(
  graph: UnifiedKnowledgeGraph,
  variant = '',
) {
  const nodes = graph.nodes.map((node) => node.id).sort().join('|')
  const edges = graph.edges
    .map((edge) => `${edge.kind}:${edge.source}>${edge.target}`)
    .sort()
    .join('|')
  const topology = `${variant}::${nodes}::${edges}`
  return `${CACHE_VERSION}:${graph.nodes.length}:${graph.edges.length}:${hashText(topology)}`
}

function isCompleteLayout(
  graph: UnifiedKnowledgeGraph,
  positions: GraphLayoutPositions,
) {
  return graph.nodes.every((node) => {
    const point = positions[node.id]
    return point && Number.isFinite(point.x) && Number.isFinite(point.y)
  })
}

function storageKey(topologyKey: string) {
  return `jobgraph:g6-layout:${topologyKey}`
}

export function getGraphLayout(
  graph: UnifiedKnowledgeGraph,
  variant = '',
): GraphLayoutPositions | null {
  const topologyKey = graphTopologyKey(graph, variant)
  const inMemory = memoryCache.get(topologyKey)
  if (inMemory && isCompleteLayout(graph, inMemory)) return inMemory

  if (typeof window === 'undefined') return null
  try {
    const serialized = window.localStorage.getItem(storageKey(topologyKey))
    if (!serialized) return null
    const stored = JSON.parse(serialized) as StoredLayout
    if (
      stored.topologyKey !== topologyKey
      || !isCompleteLayout(graph, stored.positions)
    ) return null
    memoryCache.set(topologyKey, stored.positions)
    return stored.positions
  } catch {
    return null
  }
}

export function setGraphLayout(
  graph: UnifiedKnowledgeGraph,
  positions: GraphLayoutPositions,
  variant = '',
) {
  if (!isCompleteLayout(graph, positions)) return
  const topologyKey = graphTopologyKey(graph, variant)
  memoryCache.set(topologyKey, positions)
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(
      storageKey(topologyKey),
      JSON.stringify({ topologyKey, positions } satisfies StoredLayout),
    )
  } catch {
    // In-memory caching still speeds up route changes when storage is blocked.
  }
}
