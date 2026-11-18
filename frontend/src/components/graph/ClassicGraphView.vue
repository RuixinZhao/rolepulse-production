<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import type { UnifiedKnowledgeGraph, UnifiedKnowledgeGraphNode } from '@/views/graph/unifiedKnowledgeGraph'
import { classicOverviewSixRingLayout, twoHopRingLayout } from './classicGraphLayout'

type Renderer = typeof import('./UnifiedG6Graph.vue')['default']

const props = defineProps<{
  graphData: UnifiedKnowledgeGraph
  selectedNodeId: string
  showAllLabels: boolean
  height: number
}>()
const emit = defineEmits<{
  roleSelect: [graphId: string]
  nodeSelect: [node: UnifiedKnowledgeGraphNode | null]
}>()

const renderer = shallowRef<Renderer>()
const canvas = ref<InstanceType<Renderer>>()
const ready = ref(false)
const failure = ref<'load' | 'render' | null>(null)
const attempt = ref(0)

// Use the same projection and ring coordinates while the interactive canvas loads.
const preview = computed(() => {
  const graph = props.graphData
  const positions = twoHopRingLayout(graph, props.selectedNodeId)
    ?? classicOverviewSixRingLayout(graph)
    ?? twoHopRingLayout(graph, graph.nodes[0]?.id ?? '')
  if (!positions) return null
  const nodes = graph.nodes.map(node => ({ node, point: positions[node.id] }))
  const edges = graph.edges.flatMap(edge => {
    const source = positions[edge.source]
    const target = positions[edge.target]
    return source && target ? [{ id: edge.id, source, target }] : []
  })
  const radius = nodes.reduce((max, { point }) => Math.max(max, Math.abs(point.x), Math.abs(point.y)), 40) + 24
  return { nodes, edges, viewBox: [-radius, -radius, 2 * radius, 2 * radius].join(' ') }
})

function selectNode(node: UnifiedKnowledgeGraphNode) {
  emit('nodeSelect', node)
  if (node.kind === 'role' && !node.external && node.graphIds[0]) emit('roleSelect', node.graphIds[0])
}

onMounted(async () => {
  try {
    renderer.value = (await import('./UnifiedG6Graph.vue')).default
  } catch {
    failure.value = 'load'
  }
})

function retry() {
  // A new page also gets the current asset URLs after a deployment.
  if (failure.value === 'load') {
    window.location.reload()
    return
  }
  failure.value = null
  attempt.value++
}

defineExpose({
  fitView: () => canvas.value?.fitView(),
  applySelectionHighlight: (nodeId?: string) => canvas.value?.applySelectionHighlight(nodeId),
})
</script>

<template>
  <div
    class="classic-stage"
    :style="{ height: height + 'px' }"
  >
    <component
      :is="renderer"
      v-if="renderer && graphData.nodes.length"
      :key="attempt"
      ref="canvas"
      v-bind="props"
      @rendering="ready = false"
      @ready="ready = true; failure = null"
      @render-error="ready = false; failure = 'render'"
      @node-select="emit('nodeSelect', $event)"
      @role-select="emit('roleSelect', $event)"
    />
    <div
      v-if="!graphData.nodes.length"
      class="classic-stage__empty"
    >
      当前视图暂无节点
    </div>
    <div
      v-else-if="!ready && preview"
      class="classic-preview"
    >
      <svg
        data-testid="classic-graph-preview"
        role="img"
        aria-label="岗位与技能关系图"
        :viewBox="preview.viewBox"
      >
        <g
          stroke="#50aeb3"
          stroke-opacity=".36"
        >
          <line
            v-for="edge in preview.edges"
            :key="edge.id"
            :x1="edge.source.x"
            :y1="edge.source.y"
            :x2="edge.target.x"
            :y2="edge.target.y"
          />
        </g>
        <circle
          v-for="{ node, point } in preview.nodes"
          :key="node.id"
          :cx="point.x"
          :cy="point.y"
          :r="node.kind === 'role' ? 10 : 7"
          :class="node.kind"
          @click="selectNode(node)"
        ><title>{{ node.label }}</title></circle>
      </svg>
      <div
        class="classic-preview__status"
        role="status"
      >
        <template v-if="failure">
          交互画布加载失败
          <button
            type="button"
            data-testid="classic-graph-retry"
            @click="retry"
          >
            {{ failure === 'load' ? '刷新页面' : '重试' }}
          </button>
        </template>
        <template v-else>
          正在加载缩放和拖动功能…
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.classic-stage { position: relative; }
.classic-preview, .classic-stage__empty {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  border: 1px solid #e3eaf2;
  border-radius: 14px;
  background: #fff;
  color: var(--color-text-secondary);
}
.classic-preview svg { width: 100%; height: 100%; min-height: 0; }
.classic-preview circle { fill: #35bdf2; stroke: #fff; cursor: pointer; }
.classic-preview .role { fill: #16c784; }
.classic-preview .responsibility { fill: #9b6cff; }
.classic-preview .evidence { fill: #f59e0b; }
.classic-preview__status {
  position: absolute;
  bottom: 12px;
  right: 14px;
  padding: 5px 9px;
  border-radius: 6px;
  background: rgba(255,255,255,.95);
  font-size: 12px;
}
.classic-preview__status button { color: var(--color-primary); cursor: pointer; }
</style>
