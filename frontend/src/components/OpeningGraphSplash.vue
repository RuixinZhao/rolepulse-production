<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import BrandMark from '@/components/BrandMark.vue'

type NodeKind = 'role' | 'skill' | 'responsibility' | 'evidence'

interface OpeningNode {
  id: string
  label: string
  kind: NodeKind
}

interface OpeningEdge {
  id: string
  source: string
  target: string
  kind: string
}

interface OpeningMetrics {
  graphVersions?: number
  visibleGraphs?: number
  roleNodes?: number
  skillCount?: number
  evidenceTotal?: number
}

const props = withDefaults(defineProps<{
  nodes?: OpeningNode[]
  edges?: OpeningEdge[]
  metrics?: OpeningMetrics
  phase?: 'loading' | 'ready' | 'hidden'
  autoDismiss?: boolean
}>(), {
  nodes: () => [],
  edges: () => [],
  metrics: () => ({}),
  phase: 'loading',
  autoDismiss: true,
})

const emit = defineEmits<{ dismiss: [] }>()
const isLeaving = ref(false)
const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches

const orbitSizes: Record<NodeKind, readonly [number, number]> = {
  role: [212, 132],
  responsibility: [294, 178],
  skill: [378, 224],
  evidence: [452, 270],
}

const nodePalette: Record<NodeKind, string> = {
  role: '#126fff',
  responsibility: '#8065ff',
  skill: '#11afd1',
  evidence: '#e6953b',
}

const graphNodes = computed(() => {
  const limits: Record<NodeKind, number> = { role: 10, responsibility: 9, skill: 14, evidence: 6 }
  const visible = (['role', 'responsibility', 'skill', 'evidence'] as const)
    .flatMap((kind) => props.nodes.filter((node) => node.kind === kind).slice(0, limits[kind]))
  const byKind = new Map<NodeKind, OpeningNode[]>()
  visible.forEach((node) => byKind.set(node.kind, [...(byKind.get(node.kind) ?? []), node]))

  return visible.map((node, index) => {
    const kindNodes = byKind.get(node.kind) ?? []
    const position = kindNodes.findIndex((item) => item.id === node.id)
    const [radiusX, radiusY] = orbitSizes[node.kind]
    const angle = -Math.PI / 2 + (position / Math.max(kindNodes.length, 1)) * Math.PI * 2
    const x = 600 + Math.cos(angle) * radiusX
    const y = 320 + Math.sin(angle) * radiusY
    const label = Array.from(node.label).slice(0, 12).join('')
    return {
      ...node,
      x,
      y,
      color: nodePalette[node.kind],
      label,
      showLabel: position < (node.kind === 'role' ? 8 : node.kind === 'skill' ? 5 : 4),
      delay: `${Math.min(index * 28, 660)}ms`,
    }
  })
})

const graphEdges = computed(() => {
  const nodes = new Map(graphNodes.value.map((node) => [node.id, node] as const))
  return props.edges.flatMap((edge, index) => {
    const source = nodes.get(edge.source)
    const target = nodes.get(edge.target)
    if (!source || !target) return []
    const bendX = (source.x + target.x) / 2 + ((index % 3) - 1) * 26
    const bendY = (source.y + target.y) / 2 - 14
    return [{
      ...edge,
      path: `M ${source.x} ${source.y} Q ${bendX} ${bendY} ${target.x} ${target.y}`,
    }]
  }).slice(0, 48)
})

const statItems = computed(() => [
  { label: '岗位版本', value: props.metrics.graphVersions },
  { label: '岗位能力', value: props.metrics.skillCount },
  { label: '可追溯证据', value: props.metrics.evidenceTotal },
])

let autoExitTimer: number | undefined
let exitTimer: number | undefined
let appRoot: HTMLElement | null = null
let appRootWasInert = false

function formatCount(value: number | undefined) {
  return typeof value === 'number' ? new Intl.NumberFormat('zh-CN').format(value) : '—'
}

function requestDismiss() {
  if (isLeaving.value) return
  isLeaving.value = true
  if (autoExitTimer) window.clearTimeout(autoExitTimer)
  if (exitTimer) window.clearTimeout(exitTimer)
  exitTimer = window.setTimeout(() => emit('dismiss'), prefersReducedMotion ? 50 : 360)
}

function handleKeydown(event: KeyboardEvent) {
  if (!['Enter', ' ', 'Escape'].includes(event.key)) return
  event.preventDefault()
  requestDismiss()
}

onMounted(() => {
  document.documentElement.classList.add('opening-splash-active')
  appRoot = document.getElementById('app')
  appRootWasInert = Boolean(appRoot?.hasAttribute('inert'))
  appRoot?.setAttribute('inert', '')
  window.addEventListener('keydown', handleKeydown)

  if (props.autoDismiss) {
    autoExitTimer = window.setTimeout(requestDismiss, prefersReducedMotion ? 180 : 1900)
  }
})

onBeforeUnmount(() => {
  document.documentElement.classList.remove('opening-splash-active')
  if (appRoot && !appRootWasInert) appRoot.removeAttribute('inert')
  window.removeEventListener('keydown', handleKeydown)
  if (autoExitTimer) window.clearTimeout(autoExitTimer)
  if (exitTimer) window.clearTimeout(exitTimer)
})
</script>

<template>
  <Teleport to="body">
    <section
      class="opening-splash"
      :class="{ 'is-ready': phase === 'ready', 'is-leaving': isLeaving }"
      data-testid="opening-graph-splash"
      role="dialog"
      aria-modal="true"
      aria-labelledby="opening-splash-title"
      tabindex="-1"
      @pointerdown="requestDismiss"
      @wheel.prevent="requestDismiss"
    >
      <div class="opening-splash__mesh" aria-hidden="true" />
      <div class="opening-splash__glow opening-splash__glow--blue" aria-hidden="true" />
      <div class="opening-splash__glow opening-splash__glow--violet" aria-hidden="true" />

      <header class="opening-splash__header">
        <div class="opening-splash__identity">
          <span class="opening-splash__dot" />
          <span><strong>ROLEPULSE</strong><small>REAL-TIME TALENT GRAPH</small></span>
        </div>
        <span class="opening-splash__status"><i />{{ phase === 'ready' ? '岗位图谱已连接' : '正在连接岗位图谱' }}</span>
      </header>

      <div class="opening-splash__content">
        <div class="opening-splash__copy">
          <span class="opening-splash__eyebrow">岗位 · 技能 · 证据</span>
          <h1 id="opening-splash-title">让岗位变化<br><span>一眼可见。</span></h1>
          <p>从真实岗位图谱出发，把能力和证据连接起来。</p>
          <div class="opening-splash__actions">
            <button type="button" class="opening-splash__enter" @click.stop="requestDismiss">进入 RolePulse <span>↗</span></button>
            <span>点击任意位置继续</span>
          </div>
        </div>

        <div class="opening-splash__graph-card">
          <div class="opening-splash__graph-head">
            <span><i /> LIVE KNOWLEDGE GRAPH</span>
            <small>{{ formatCount(metrics.visibleGraphs) }} 个有效图谱</small>
          </div>
          <svg
            class="opening-graph"
            data-testid="opening-graph"
            viewBox="0 0 1200 640"
            role="img"
            aria-label="岗位、能力和证据之间的真实图谱关系"
          >
            <ellipse class="opening-graph__orbit" cx="600" cy="320" rx="212" ry="132" />
            <ellipse class="opening-graph__orbit opening-graph__orbit--outer" cx="600" cy="320" rx="452" ry="270" />
            <g class="opening-graph__edges">
              <path v-for="edge in graphEdges" :key="edge.id" :d="edge.path" />
            </g>
            <g v-for="(node, index) in graphNodes" :key="node.id" class="opening-node" :style="{ '--node-delay': node.delay }">
              <circle :cx="node.x" :cy="node.y" :r="index % 3 === 0 ? 7 : 5" :fill="node.color" />
              <circle class="opening-node__ring" :cx="node.x" :cy="node.y" :r="index % 3 === 0 ? 12 : 9" :stroke="node.color" />
              <text v-if="node.showLabel" :x="node.x + 14" :y="node.y + 4">{{ node.label }}</text>
            </g>
            <g class="opening-graph__core">
              <circle cx="600" cy="320" r="76" />
              <foreignObject x="556" y="276" width="88" height="88">
                <BrandMark class="opening-graph__brand" />
              </foreignObject>
            </g>
          </svg>
          <div class="opening-splash__metrics">
            <article v-for="item in statItems" :key="item.label">
              <strong>{{ formatCount(item.value) }}</strong><span>{{ item.label }}</span>
            </article>
          </div>
        </div>
      </div>

      <span class="opening-splash__skip">跳过动画 <kbd>ESC</kbd></span>
    </section>
  </Teleport>
</template>

<style scoped>
:global(html.opening-splash-active),
:global(html.opening-splash-active body) { overflow: hidden; }

.opening-splash {
  position: fixed;
  z-index: 1000;
  inset: 0;
  display: grid;
  grid-template-rows: auto 1fr;
  overflow: hidden;
  color: #e8f1ff;
  background: #08111e;
  isolation: isolate;
  transition: opacity .34s ease, filter .34s ease;
}
.opening-splash.is-leaving { opacity: 0; filter: blur(8px); pointer-events: none; }
.opening-splash__mesh {
  position: absolute;
  z-index: -1;
  inset: 0;
  opacity: .2;
  background-image: linear-gradient(rgba(119, 154, 198, .12) 1px, transparent 1px), linear-gradient(90deg, rgba(119, 154, 198, .12) 1px, transparent 1px);
  background-size: 56px 56px;
  mask-image: radial-gradient(ellipse at 62% 48%, #000 0, transparent 76%);
}
.opening-splash__glow { position: absolute; z-index: -1; width: 50vw; aspect-ratio: 1; border-radius: 50%; filter: blur(100px); opacity: .16; pointer-events: none; }
.opening-splash__glow--blue { top: 3%; right: 3%; background: #126fff; animation: glow-float 9s ease-in-out infinite alternate; }
.opening-splash__glow--violet { right: 15%; bottom: -44%; width: 42vw; background: #8065ff; opacity: .09; animation: glow-float 12s ease-in-out infinite alternate-reverse; }
.opening-splash__header { display: flex; align-items: center; justify-content: space-between; padding: 24px clamp(24px, 5vw, 76px); }
.opening-splash__identity { display: flex; align-items: center; gap: 12px; }
.opening-splash__dot { width: 9px; height: 9px; border-radius: 50%; background: #3b82f6; box-shadow: 0 0 0 6px rgba(59, 130, 246, .14); }
.opening-splash__identity strong, .opening-splash__identity small { display: block; }
.opening-splash__identity strong { font-size: 12px; letter-spacing: .18em; }
.opening-splash__identity small { margin-top: 4px; color: #8798ad; font-size: 9px; letter-spacing: .13em; }
.opening-splash__status, .opening-splash__graph-head { display: inline-flex; align-items: center; gap: 9px; color: #a9b8ca; font-size: 11px; }
.opening-splash__status i, .opening-splash__graph-head i { width: 6px; height: 6px; border-radius: 50%; background: #46d69b; box-shadow: 0 0 12px rgba(70, 214, 155, .44); }
.opening-splash__content { width: min(1280px, calc(100% - 64px)); margin: 0 auto; display: grid; grid-template-columns: .78fr 1.22fr; align-items: center; gap: clamp(38px, 7vw, 100px); padding-bottom: 42px; }
.opening-splash__copy { animation: copy-arrive .65s cubic-bezier(.2,.8,.2,1) both; }
.opening-splash__eyebrow { color: #76d5ff; font-size: 12px; letter-spacing: .13em; }
.opening-splash__copy h1 { margin: 20px 0 15px; color: #f2f7ff; font-size: clamp(40px, 5vw, 64px); line-height: 1.16; letter-spacing: -.055em; }
.opening-splash__copy h1 span { color: #79b8ff; }
.opening-splash__copy p { margin: 0; color: #a0afc3; font-size: 15px; line-height: 1.8; }
.opening-splash__actions { display: flex; align-items: center; gap: 16px; margin-top: 32px; }
.opening-splash__enter { min-height: 44px; padding: 0 18px; border: 1px solid rgba(114, 178, 255, .26); border-radius: 8px; color: #fff; background: linear-gradient(110deg, #1676f5, #316cff); font: inherit; cursor: pointer; box-shadow: 0 10px 28px rgba(18, 111, 255, .2); }
.opening-splash__enter span { padding-left: 12px; }
.opening-splash__actions > span { color: #76869b; font-size: 11px; }
.opening-splash__graph-card { overflow: hidden; border: 1px solid rgba(140, 178, 230, .16); border-radius: 14px; background: linear-gradient(145deg, rgba(21, 35, 55, .86), rgba(12, 22, 36, .74)); box-shadow: 0 32px 96px rgba(0, 0, 0, .24); backdrop-filter: blur(14px); animation: card-arrive .8s .1s cubic-bezier(.2,.8,.2,1) both; }
.opening-splash__graph-head { justify-content: space-between; padding: 16px 19px 0; font-size: 9px; letter-spacing: .09em; }
.opening-splash__graph-head small { color: #9bacc1; font-size: 10px; letter-spacing: 0; }
.opening-graph { display: block; width: 100%; height: clamp(300px, 42vh, 400px); overflow: visible; }
.opening-graph__orbit { fill: none; stroke: rgba(121, 184, 255, .2); stroke-width: 1; stroke-dasharray: 3 9; }
.opening-graph__orbit--outer { stroke: rgba(153, 137, 255, .16); }
.opening-graph__edges path { fill: none; stroke: rgba(105, 175, 255, .2); stroke-width: 1; stroke-dasharray: 6 9; animation: edge-flow 8s linear infinite; }
.opening-node { opacity: 0; animation: node-arrive .4s var(--node-delay) ease forwards; }
.opening-node > circle:first-child { filter: drop-shadow(0 0 7px currentColor); }
.opening-node__ring { fill: none; stroke-width: 1; opacity: .4; }
.opening-node text { fill: #aebdd0; font: 12px "PingFang SC", "Microsoft YaHei", sans-serif; }
.opening-graph__core circle { fill: rgba(34, 78, 135, .16); stroke: rgba(111, 174, 255, .32); stroke-width: 1; }
.opening-graph__brand { width: 88px; height: 88px; }
.opening-splash__metrics { display: grid; grid-template-columns: repeat(3, 1fr); border-top: 1px solid rgba(140, 178, 230, .12); }
.opening-splash__metrics article { display: grid; gap: 5px; padding: 14px 18px; border-right: 1px solid rgba(140, 178, 230, .12); }
.opening-splash__metrics article:last-child { border: 0; }
.opening-splash__metrics strong { color: #d8eaff; font-size: 18px; }
.opening-splash__metrics span { color: #8496ad; font-size: 10px; }
.opening-splash__skip { position: absolute; right: clamp(24px, 5vw, 76px); bottom: 24px; color: #78899e; font-size: 10px; }
.opening-splash__skip kbd { margin-left: 6px; padding: 2px 6px; border: 1px solid rgba(140, 178, 230, .2); border-radius: 4px; font: inherit; }
.is-ready .opening-splash__status i { animation: status-pulse 1.7s ease-in-out infinite; }

@keyframes copy-arrive { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: translateY(0); } }
@keyframes card-arrive { from { opacity: 0; transform: translateY(12px) scale(.99); } to { opacity: 1; transform: translateY(0) scale(1); } }
@keyframes node-arrive { to { opacity: .95; } }
@keyframes edge-flow { to { stroke-dashoffset: -120; } }
@keyframes status-pulse { 50% { opacity: .42; } }
@keyframes glow-float { to { transform: translate3d(-18px, 16px, 0) scale(1.08); } }

@media (max-width: 900px) {
  .opening-splash__content { grid-template-columns: .72fr 1.28fr; width: min(100% - 40px, 760px); gap: 28px; }
  .opening-splash__copy h1 { font-size: clamp(36px, 5vw, 50px); }
  .opening-graph { height: 320px; }
}
@media (max-width: 640px) {
  .opening-splash__header { padding: 18px 20px; }
  .opening-splash__status { max-width: 150px; font-size: 9px; }
  .opening-splash__content { grid-template-columns: 1fr; width: calc(100% - 36px); gap: 24px; align-content: center; padding: 12px 0 46px; }
  .opening-splash__copy h1 { margin: 13px 0 8px; font-size: 39px; }
  .opening-splash__copy p { font-size: 13px; }
  .opening-splash__actions { margin-top: 18px; }
  .opening-splash__graph-card { display: none; }
  .opening-splash__skip { right: 20px; bottom: 18px; }
}
@media (max-height: 680px) and (min-width: 641px) {
  .opening-splash__content { gap: 44px; }
  .opening-graph { height: 260px; }
  .opening-splash__copy h1 { margin: 12px 0; font-size: 44px; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: .01ms !important; animation-iteration-count: 1 !important; scroll-behavior: auto !important; }
  .opening-splash, .opening-splash * { transition-duration: .01ms !important; }
}
</style>
