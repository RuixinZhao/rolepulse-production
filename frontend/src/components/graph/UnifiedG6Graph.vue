<script setup lang="ts">
import { CanvasEvent, Graph, NodeEvent } from '@antv/g6'
import type { EdgeData, IElementEvent, NodeData } from '@antv/g6'
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type {
  UnifiedEdgeKind,
  UnifiedKnowledgeGraph,
  UnifiedKnowledgeGraphNode,
  UnifiedNodeKind,
} from '@/views/graph/unifiedKnowledgeGraph'
import { getUnifiedHighlightScope } from '@/views/graph/unifiedKnowledgeGraph'
import { classicOverviewSixRingLayout, twoHopRingLayout } from './classicGraphLayout'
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
  rendering: []
  ready: []
  renderError: [error: Error]
  roleSelect: [graphId: string]
  nodeSelect: [node: UnifiedKnowledgeGraphNode | null]
}>()

const container = ref<HTMLElement | null>(null)
const graphInstance = shallowRef<Graph | null>(null)
const rendering = ref(true)
let resizeObserver: ResizeObserver | null = null
let renderVersion = 0
let graphWork = Promise.resolve()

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

let highlightedNodeId = ''

function destroyGraph() {
  const instance = graphInstance.value
  graphInstance.value = null
  highlightedNodeId = ''
  if (instance && !instance.destroyed) instance.destroy()
}

// G6 render, highlight and camera updates are asynchronous. Keep disposal behind
// outstanding work, even when Vue has already removed the component's element.
function enqueue(version: number, operation: () => Promise<void> | void) {
  graphWork = graphWork.then(async () => {
    if (version === renderVersion) await operation()
  }).catch((error: unknown) => {
    if (version !== renderVersion) return
    rendering.value = false
    emit('renderError', error instanceof Error ? error : new Error(String(error)))
  })
  return graphWork
}

async function highlightSelection(instance: Graph, nodeId: string, version: number) {
  if (nodeId === highlightedNodeId) return
  const renderedNodeIds = instance.getNodeData().map((node) => String(node.id))
  const renderedEdgeIds = instance.getEdgeData().map((edge) => String(edge.id))
  if (nodeId && !renderedNodeIds.includes(nodeId)) return
  const scope = getUnifiedHighlightScope(props.graphData, nodeId)
  const animate = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const states = Object.fromEntries([
    ...renderedNodeIds.map((id) => [
      id,
      id === scope?.target.id
        ? ['selected']
        : scope?.nodeIds.has(id) ? ['highlight'] : [],
    ]),
    ...renderedEdgeIds.map((id) => [id, scope?.edgeIds.has(id) ? ['highlight'] : []]),
  ])
  await instance.setElementState(states, animate)
  highlightedNodeId = nodeId
  if (version !== renderVersion || nodeId !== props.selectedNodeId) return
  if (scope && props.graphData.nodes.length > detailViewportNodeThreshold) {
    await instance.zoomTo(0.5, animate)
    if (version === renderVersion && nodeId === props.selectedNodeId) {
      await instance.focusElement(nodeId, animate)
    }
  } else {
    await instance.fitView({ when: 'always' }, animate)
  }
}

function applySelectionHighlight(nodeId = props.selectedNodeId) {
  const version = renderVersion
  return enqueue(version, async () => {
    if (graphInstance.value && !rendering.value && nodeId === props.selectedNodeId) {
      await highlightSelection(graphInstance.value, nodeId, version)
    }
  })
}

function rebuildGraph() {
  const version = ++renderVersion
  rendering.value = true
  emit('rendering')
  return enqueue(version, async () => {
    await nextTick()
    if (!container.value || version !== renderVersion) return
    destroyGraph()

    const renderedGraph = props.graphData
    const layoutVariant = props.selectedNodeId
    const cachedLayout = getGraphLayout(renderedGraph, layoutVariant)
    const resolvedLayout = cachedLayout ?? (layoutVariant
      ? twoHopRingLayout(renderedGraph, layoutVariant)
      : classicOverviewSixRingLayout(renderedGraph))
    const instance = createGraph(container.value, resolvedLayout)
    graphInstance.value = instance

    instance.on(NodeEvent.CLICK, (event: IElementEvent) => {
      if (version !== renderVersion || rendering.value) return
      const node = renderedGraph.nodes.find((item) => item.id === String(event.target.id))
      if (!node) return
      emit('nodeSelect', node)
      if (node.kind === 'role' && !node.external && node.graphIds[0]) {
        emit('roleSelect', node.graphIds[0])
      }
    })
    instance.on(CanvasEvent.CLICK, () => {
      if (version === renderVersion && !rendering.value) emit('nodeSelect', null)
    })

    try {
      await instance.render()
      if (version !== renderVersion) return
      if (!cachedLayout) {
        if (resolvedLayout) setGraphLayout(renderedGraph, resolvedLayout, layoutVariant)
        else rememberCurrentLayout(instance, renderedGraph, layoutVariant)
      }
      if (props.selectedNodeId) {
        await highlightSelection(instance, props.selectedNodeId, version)
      }
      if (version !== renderVersion) return
      rendering.value = false
      emit('ready')
    } catch (error) {
      destroyGraph()
      throw error
    }
  })
}

function fitView() {
  const version = renderVersion
  return enqueue(version, async () => {
    if (graphInstance.value && !rendering.value) {
      await graphInstance.value.fitView({ when: 'always' }, true)
    }
  })
}

watch([() => props.graphData, () => props.showAllLabels], rebuildGraph)
watch(() => props.selectedNodeId, () => { void applySelectionHighlight() })

onMounted(() => {
  void rebuildGraph()
  if (container.value) {
    resizeObserver = new ResizeObserver(() => {
      if (!rendering.value) graphInstance.value?.resize()
    })
    resizeObserver.observe(container.value)
  }
})

onBeforeUnmount(() => {
  const version = ++renderVersion
  resizeObserver?.disconnect()
  resizeObserver = null
  void enqueue(version, destroyGraph)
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
