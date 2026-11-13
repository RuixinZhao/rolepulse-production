<script setup lang="ts">
import { CanvasEvent, Graph, GraphEvent, NodeEvent } from '@antv/g6'
import type { EdgeData, IElementEvent, NodeData } from '@antv/g6'
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type {
  UnifiedEdgeKind,
  UnifiedKnowledgeGraph,
  UnifiedKnowledgeGraphNode,
  UnifiedNodeKind,
} from '@/views/graph/unifiedKnowledgeGraph'
import { getUnifiedHighlightScope } from '@/views/graph/unifiedKnowledgeGraph'
import {
  getGraphLayout,
  setGraphLayout,
  type GraphLayoutPositions,
} from './g6LayoutCache'

const props = withDefaults(defineProps<{
  graphData: UnifiedKnowledgeGraph
  selectedNodeId?: string
  showAllLabels?: boolean
  height?: number
}>(), {
  selectedNodeId: '',
  showAllLabels: false,
  height: 720,
})

const emit = defineEmits<{
  roleSelect: [graphId: string]
  nodeSelect: [node: UnifiedKnowledgeGraphNode | null]
}>()

const container = ref<HTMLElement | null>(null)
const graphInstance = shallowRef<Graph | null>(null)
const rendering = ref(true)
let resizeObserver: ResizeObserver | null = null
let renderVersion = 0

const detailViewportNodeThreshold = 220

function initialViewportZoom(nodeCount: number) {
  return nodeCount > detailViewportNodeThreshold ? 0.86 : 1
}

const nodeColors: Record<UnifiedNodeKind, string> = {
  role: '#16c784',
  responsibility: '#9b6cff',
  skill: '#35bdf2',
  evidence: '#f59e0b',
}

const edgeColors: Record<UnifiedEdgeKind, string> = {
  role_responsibility: '#9b6cff',
  requirement: '#16c784',
  prerequisite: '#f59e0b',
  responsibility_skill: '#35bdf2',
  related_role: '#22d3ee',
  evidence_support: '#64748b',
}

const nodeSizes: Record<UnifiedNodeKind, number> = {
  role: 62,
  responsibility: 42,
  skill: 38,
  evidence: 26,
}

function datumKind(datum: NodeData): UnifiedNodeKind {
  return datum.data?.kind as UnifiedNodeKind
}

function edgeKind(datum: EdgeData): UnifiedEdgeKind {
  return datum.data?.kind as UnifiedEdgeKind
}

function shortenedLabel(label: string, kind: UnifiedNodeKind) {
  const maximum = kind === 'role' ? 12 : kind === 'evidence' ? 8 : 10
  return label.length > maximum ? `${label.slice(0, maximum)}…` : label
}

function visualNodeSize(datum: NodeData) {
  const kind = datumKind(datum)
  const degree = Number(datum.data?.degree ?? 0)
  if (kind === 'role') return Math.min(86, 66 + degree * 2)
  if (kind === 'skill') return Math.min(48, 36 + degree * 1.5)
  if (kind === 'responsibility') return Math.min(48, 40 + degree)
  return nodeSizes[kind]
}

function twoHopRingLayout(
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

function classicOverviewSixRingLayout(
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

function toG6Data(
  data: UnifiedKnowledgeGraph,
  positions: GraphLayoutPositions | null,
) {
  const degreeByNodeId = Object.fromEntries(data.nodes.map((node) => [node.id, 0]))
  data.edges.forEach((edge) => {
    degreeByNodeId[edge.source] = (degreeByNodeId[edge.source] ?? 0) + 1
    degreeByNodeId[edge.target] = (degreeByNodeId[edge.target] ?? 0) + 1
  })
  return {
    nodes: data.nodes.map((node) => ({
      id: node.id,
      style: positions?.[node.id]
        ? { x: positions[node.id].x, y: positions[node.id].y }
        : undefined,
      data: {
        label: node.label,
        kind: node.kind,
        external: Boolean(node.external),
        degree: degreeByNodeId[node.id] ?? 0,
      },
    })),
    edges: data.edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      data: { kind: edge.kind },
    })),
  }
}

function createGraph(
  element: HTMLElement,
  positions: GraphLayoutPositions | null,
) {
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const useDetailViewport = props.graphData.nodes.length > detailViewportNodeThreshold
  const layoutData = toG6Data(props.graphData, positions)
  const hasSearchFocus = Boolean(
    props.selectedNodeId
    && props.graphData.nodes.some((node) => node.id === props.selectedNodeId),
  )
  const isClassicOverview = !hasSearchFocus
    && props.graphData.nodes.length >= 24
    && props.graphData.nodes.every((node) => node.kind === 'role' || node.kind === 'skill')
  return new Graph({
    container: element,
    autoResize: true,
    autoFit: hasSearchFocus && useDetailViewport ? 'center' : 'view',
    ...(hasSearchFocus && useDetailViewport
      ? { zoom: initialViewportZoom(props.graphData.nodes.length) }
      : {}),
    zoomRange: [0.04, 3],
    animation: reducedMotion ? false : { duration: 240 },
    background: '#ffffff',
    data: layoutData,
    layout: positions
      ? undefined
      : hasSearchFocus
        ? {
            type: 'radial',
            focusNode: props.selectedNodeId,
            linkDistance: 120,
            unitRadius: props.graphData.nodes.length > 100 ? 245 : 205,
            preventOverlap: true,
            nodeSize: (node: NodeData) => visualNodeSize(node) + 22,
            strictRadial: false,
            sortBy: (node: NodeData) => {
              const kind = datumKind(node)
              return kind === 'role' ? 0 : kind === 'responsibility' ? 1 : 2
            },
            sortStrength: 16,
            maxIteration: 720,
          }
        : {
            type: 'concentric',
            preventOverlap: true,
            nodeSize: (node: NodeData) => visualNodeSize(node) + 26,
            equidistant: true,
            startAngle: -Math.PI / 2,
            clockwise: true,
            maxLevelDiff: 14,
            sortBy: (node: NodeData) => {
              const kind = datumKind(node)
              const degree = Number(node.data?.degree ?? 0)
              return (kind === 'role' ? 100 : kind === 'skill' ? 30 : 10) + degree
            },
          },
    node: {
      type: 'circle',
      style: (datum) => {
        const kind = datumKind(datum)
        const label = String(datum.data?.label ?? datum.id)
        const external = Boolean(datum.data?.external)
        return {
          size: external
            ? 48
            : isClassicOverview
              ? kind === 'role' ? 22 : 14
              : visualNodeSize(datum),
          fill: external ? '#e8f8fb' : nodeColors[kind],
          fillOpacity: external ? 0.88 : 0.94,
          stroke: external ? '#22a9c7' : '#ffffff',
          strokeOpacity: external ? 0.82 : 0.9,
          lineWidth: external ? 2 : 1,
          lineDash: external ? [5, 4] : undefined,
          shadowColor: nodeColors[kind],
          shadowBlur: isClassicOverview
            ? kind === 'role' ? 7 : 4
            : kind === 'role' ? 18 : Number(datum.data?.degree ?? 0) >= 3 ? 10 : 5,
          label: props.showAllLabels
            || datum.id === props.selectedNodeId
            || (!isClassicOverview && (
              (kind === 'role' && (
                props.graphData.nodes.length <= 120
                || Number(datum.data?.degree ?? 0) >= 3
              ))
              || (
                props.graphData.nodes.length <= 120
                && Number(datum.data?.degree ?? 0) >= 3
              )
            )),
          labelText: shortenedLabel(label, kind),
          labelPlacement: 'bottom',
          labelOffsetY: 7,
          labelFill: '#23384a',
          labelFontSize: kind === 'role' ? 13 : 11,
          labelFontWeight: kind === 'role' ? 700 : 500,
          labelBackground: true,
          labelBackgroundFill: 'rgba(255, 255, 255, .92)',
          labelBackgroundRadius: 5,
          labelPadding: [3, 5],
        }
      },
      state: {
        selected: {
          opacity: 1,
          lineWidth: 4,
          stroke: '#ffffff',
          halo: true,
          haloStroke: '#16c784',
          haloLineWidth: 14,
          haloStrokeOpacity: 0.28,
          label: true,
          labelFontWeight: 800,
        },
        highlight: {
          opacity: 1,
          lineWidth: 2.5,
          stroke: '#dffcff',
          halo: true,
          haloStroke: '#38bdf8',
          haloLineWidth: 8,
          haloStrokeOpacity: 0.16,
          label: true,
        },
        inactive: {
          opacity: 0.11,
          labelOpacity: 0.08,
          shadowBlur: 0,
        },
      },
    },
    edge: {
      type: 'line',
      style: (datum) => {
        const kind = edgeKind(datum)
        const isPrimaryPath = [
          'role_responsibility',
          'responsibility_skill',
          'requirement',
        ].includes(kind)
        return {
          stroke: edgeColors[kind],
          strokeOpacity: isClassicOverview
            ? kind === 'requirement' ? 0.15 : 0.08
            : isPrimaryPath
              ? 0.52
              : kind === 'evidence_support'
                ? 0.16
                : 0.25,
          lineWidth: isClassicOverview
            ? 0.75
            : kind === 'requirement'
              ? 1.8
              : kind === 'role_responsibility'
                ? 1.55
                : kind === 'responsibility_skill'
                  ? 1.4
                  : 1,
          lineDash: ['prerequisite', 'related_role', 'evidence_support'].includes(kind)
            ? [5, 5]
            : undefined,
          endArrow: !isClassicOverview
            && kind !== 'role_responsibility'
            && kind !== 'evidence_support',
          endArrowFill: edgeColors[kind],
          endArrowStroke: edgeColors[kind],
        }
      },
      state: {
        highlight: {
          strokeOpacity: 0.95,
          lineWidth: 2.6,
          halo: true,
          haloStroke: '#38bdf8',
          haloLineWidth: 5,
          haloStrokeOpacity: 0.16,
        },
        inactive: {
          strokeOpacity: 0.035,
        },
      },
    },
    behaviors: ['drag-canvas', 'zoom-canvas'],
  })
}

function rememberCurrentLayout(
  instance: Graph,
  graph: UnifiedKnowledgeGraph,
  variant = '',
) {
  const positions = Object.fromEntries(
    instance.getNodeData().flatMap((node) => {
      const x = Number(node.style?.x)
      const y = Number(node.style?.y)
      return Number.isFinite(x) && Number.isFinite(y)
        ? [[String(node.id), { x, y }]]
        : []
    }),
  )
  setGraphLayout(graph, positions, variant)
}

async function applySelectionHighlight(nodeId = props.selectedNodeId) {
  const instance = graphInstance.value
  const version = renderVersion
  if (!instance || rendering.value) return
  const renderedNodeIds = new Set(instance.getNodeData().map((node) => String(node.id)))
  const renderedEdgeIds = new Set(instance.getEdgeData().map((edge) => String(edge.id)))
  if (nodeId && !renderedNodeIds.has(nodeId)) return
  const scope = getUnifiedHighlightScope(props.graphData, nodeId)
  const animate = !window.matchMedia('(prefers-reduced-motion: reduce)').matches

  if (!scope) {
    const clearStates = Object.fromEntries([
      ...[...renderedNodeIds].map((id) => [id, []]),
      ...[...renderedEdgeIds].map((id) => [id, []]),
    ])
    await instance.setElementState(clearStates, animate)
    if (version !== renderVersion || instance !== graphInstance.value) return
    if (!nodeId) {
      await instance.fitView({ when: 'always' }, animate)
    }
    return
  }

  const states = Object.fromEntries([
    ...[...renderedNodeIds].map((id) => [
      id,
      id === scope.target.id
        ? ['selected']
        : scope.nodeIds.has(id)
          ? ['highlight']
          : [],
    ]),
    ...[...renderedEdgeIds].map((id) => [
      id,
      scope.edgeIds.has(id) ? ['highlight'] : [],
    ]),
  ])
  await instance.setElementState(states, animate)
  if (version !== renderVersion || instance !== graphInstance.value) return
  if (props.graphData.nodes.length > detailViewportNodeThreshold) {
    await instance.zoomTo(0.5, animate)
    await instance.focusElement(nodeId, animate)
  } else {
    await instance.fitView({ when: 'always' }, animate)
  }
}

async function rebuildGraph() {
  const version = ++renderVersion
  const renderedGraph = props.graphData
  const layoutVariant = props.selectedNodeId
  const cachedLayout = getGraphLayout(renderedGraph, layoutVariant)
  const resolvedLayout = cachedLayout
    ?? (layoutVariant
      ? twoHopRingLayout(renderedGraph, layoutVariant)
      : classicOverviewSixRingLayout(renderedGraph))
  if (cachedLayout === null && resolvedLayout !== null) {
    setGraphLayout(renderedGraph, resolvedLayout, layoutVariant)
  }
  rendering.value = resolvedLayout === null
  await nextTick()
  if (!container.value || version !== renderVersion) return

  graphInstance.value?.destroy()
  const instance = createGraph(container.value, resolvedLayout)
  graphInstance.value = instance

  instance.on(NodeEvent.CLICK, (event: IElementEvent) => {
    const node = renderedGraph.nodes.find(
      (item) => item.id === String(event.target.id),
    )
    if (!node) return
    emit('nodeSelect', node)
    if (node.kind === 'role' && !node.external && node.graphIds[0]) {
      emit('roleSelect', node.graphIds[0])
    }
  })
  instance.on(CanvasEvent.CLICK, () => {
    emit('nodeSelect', null)
  })
  instance.on(GraphEvent.AFTER_LAYOUT, () => {
    rememberCurrentLayout(instance, renderedGraph, layoutVariant)
    void nextTick().then(() => applySelectionHighlight())
  })

  await instance.render()
  if (version !== renderVersion) {
    instance.destroy()
    return
  }
  rememberCurrentLayout(instance, renderedGraph, layoutVariant)
  rendering.value = false
  await applySelectionHighlight()
}

async function fitView() {
  await graphInstance.value?.fitView({ when: 'always' }, true)
}

watch(
  () => props.graphData,
  () => void rebuildGraph(),
)
watch(
  () => props.showAllLabels,
  () => void rebuildGraph(),
)
watch(
  () => props.selectedNodeId,
  () => {
    void applySelectionHighlight()
  },
)

onMounted(() => {
  void rebuildGraph()
  if (container.value) {
    resizeObserver = new ResizeObserver(() => graphInstance.value?.resize())
    resizeObserver.observe(container.value)
  }
})

onBeforeUnmount(() => {
  renderVersion += 1
  resizeObserver?.disconnect()
  resizeObserver = null
  if (graphInstance.value) {
    rememberCurrentLayout(graphInstance.value, props.graphData, props.selectedNodeId)
  }
  graphInstance.value?.destroy()
  graphInstance.value = null
})

defineExpose({ fitView, applySelectionHighlight })
</script>

<template>
  <div
    class="g6-shell"
    :style="{ height: `${height}px` }"
    data-testid="knowledge-graph"
  >
    <div
      ref="container"
      class="g6-canvas"
      aria-label="岗位知识图谱画布"
    />
    <div
      v-if="rendering"
      class="g6-loading"
    >
      <span class="g6-loading__dot" />
      正在读取本地布局…
    </div>
    <div class="g6-hint">
      拖动画布 · 滚轮缩放 · 搜索展开两级关系
    </div>
  </div>
</template>

<style scoped>
.g6-shell {
  position: relative;
  overflow: hidden;
  min-height: 560px;
  border: 1px solid #e3eaf2;
  border-radius: 14px;
  background:
    radial-gradient(circle at 22% 18%, rgba(53, 189, 242, .10), transparent 27%),
    radial-gradient(circle at 78% 72%, rgba(22, 199, 132, .09), transparent 30%),
    #ffffff;
}

.g6-canvas {
  width: 100%;
  height: 100%;
}

.g6-loading {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--color-text-secondary);
  background: rgba(255, 255, 255, .88);
  backdrop-filter: blur(4px);
}

.g6-loading__dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--color-success);
  box-shadow: 0 0 14px rgba(22, 199, 132, .75);
  animation: pulse 1.1s ease-in-out infinite alternate;
}

.g6-hint {
  position: absolute;
  right: 14px;
  bottom: 12px;
  padding: 6px 9px;
  border: 1px solid #e3eaf2;
  border-radius: 7px;
  color: #667085;
  font-size: 11px;
  background: rgba(255, 255, 255, .92);
  pointer-events: none;
}

@keyframes pulse {
  from { opacity: .45; transform: scale(.85); }
  to { opacity: 1; transform: scale(1.08); }
}

@media (prefers-reduced-motion: reduce) {
  .g6-loading__dot { animation: none; }
}
</style>
