<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useDocumentVisibility, useMediaQuery } from '@vueuse/core'
import { Bottom, Briefcase, Check, Top, TopRight } from '@element-plus/icons-vue'
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import type { LoginType } from '@/api/auth'
import type { Metric, Evidence } from '@/types/domain'
import { getDashboardEvidencePreview } from '@/api/dashboard'
import { getKnowledgeGraphPanorama, listKnowledgeGraphs, searchKnowledgeGraph } from '@/api/graph'
import BrandMark from '@/components/BrandMark.vue'
import SparkSupportMark from '@/components/SparkSupportMark.vue'
import OpeningGraphSplash from '@/components/OpeningGraphSplash.vue'
import SpotlightCard from '@/components/react-bits/SpotlightCard.vue'
import AnimatedContent from '@/components/react-bits/AnimatedContent.vue'
import { useLandingMotion } from '@/composables/useLandingMotion'
import { useAppStore } from '@/stores/app'
import type {
  KnowledgeGraphProjection,
  KnowledgeGraphProjectionNodeKind,
  KnowledgeGraphSearchMatch,
  KnowledgeGraphSummary,
} from '@/types/knowledgeGraph'

const router = useRouter()
const route = useRoute()
const appStore = useAppStore()

interface LoginFormModel {
  account: string
  password: string
  remember_me: boolean
}

interface RegisterFormModel {
  display_name: string
  account: string
  password: string
  confirm_password: string
  consent: boolean
}

const loginType = ref<LoginType>('personal')
const authPanel = ref<'login' | 'register'>('login')
const loginFormRef = ref<FormInstance>()
const registerFormRef = ref<FormInstance>()
const loginForm = reactive<LoginFormModel>({ account: '', password: '', remember_me: false })
const registerForm = reactive<RegisterFormModel>({
  display_name: '',
  account: '',
  password: '',
  confirm_password: '',
  consent: false,
})
const loginRules: FormRules<LoginFormModel> = {
  account: [{ required: true, message: '请输入手机号或邮箱', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}
const registerRules: FormRules<RegisterFormModel> = {
  display_name: [
    { required: true, message: '请输入昵称', trigger: 'blur' },
    { min: 2, max: 30, message: '昵称长度为 2-30 个字符', trigger: 'blur' },
  ],
  account: [{ required: true, message: '请输入手机号或邮箱', trigger: 'blur' }],
  password: [
    { required: true, message: '请设置密码', trigger: 'blur' },
    { min: 8, message: '密码至少 8 位', trigger: 'blur' },
  ],
  confirm_password: [{
    validator: (_rule, value, callback) => {
      if (!value) callback(new Error('请再次输入密码'))
      else if (value !== registerForm.password) callback(new Error('两次输入的密码不一致'))
      else callback()
    },
    trigger: 'blur',
  }],
  consent: [{
    validator: (_rule, value, callback) => {
      if (!value) callback(new Error('请先同意用户协议和隐私政策'))
      else callback()
    },
    trigger: 'change',
  }],
}

const capabilityItems = [
  { index: '01', kicker: 'DISCOVER', title: '发现岗位的新可能', description: '从真实岗位和技能组合中，发现正在发生的变化。', action: '探索岗位', icon: 'TrendCharts' },
  { index: '02', kicker: 'VERIFY', title: '让结论有据可循', description: '保留来源、时间与原文，让每条岗位判断都能回溯。', action: '查看证据', icon: 'DocumentChecked' },
  { index: '03', kicker: 'DIAGNOSE', title: '看清自己的能力坐标', description: '从简历中提取技能和项目经历，逐项回看原文。', action: '开始诊断', icon: 'DataAnalysis' },
  { index: '04', kicker: 'GROW', title: '让下一步更清晰', description: '从能力差距出发，把学习、实践和目标岗位连成一条成长路径。', action: '规划成长', icon: 'Guide' },
] as const

function handleCapabilityPointer(event: PointerEvent) {
  if (event.pointerType === 'touch') return
  const card = event.currentTarget
  if (!(card instanceof HTMLElement)) return
  const bounds = card.getBoundingClientRect()
  card.style.setProperty('--capability-pointer-x', `${event.clientX - bounds.left}px`)
  card.style.setProperty('--capability-pointer-y', `${event.clientY - bounds.top}px`)
  card.dataset.capabilityActive = 'true'
}

function clearCapabilityPointer(event: PointerEvent) {
  const card = event.currentTarget
  if (!(card instanceof HTMLElement)) return
  if (event.relatedTarget instanceof Node && card.contains(event.relatedTarget)) return
  card.dataset.capabilityActive = 'false'
}

interface HeroGraphNode {
  id: string
  name: string
  displayName?: string
  x: number
  y: number
  size: number
  color: string
  border: string
  label: boolean
  tone: 'role' | 'responsibility' | 'skill' | 'minor'
  kind: KnowledgeGraphProjectionNodeKind
}

type HeroGraphLink = readonly [string, string]
type BootGraphNodeKind = KnowledgeGraphProjectionNodeKind | 'evidence'
type BootGraphNodeSource = {
  id: string
  label: string
  kind: BootGraphNodeKind
}

const HERO_GRAPH_WIDTH = 1120
const HERO_GRAPH_HEIGHT = 500
const HERO_GRAPH_CENTER = { x: 560, y: 250 }

const showRolePicker = computed(() => ['login', 'roles'].includes(String(route.query.mode ?? '')))
const { scrolled, activeSection, scrollToSection, refreshSurface } = useLandingMotion(computed(() => !showRolePicker.value))
const holdOpeningPreview = computed(() => String(route.query.preview ?? '') === 'opening')
const redirectPath = computed(() => String(route.query.redirect ?? ''))
const authLoading = computed(() => appStore.authStatus === 'loading')
const dashboard = ref<{ metrics: Metric[]; evidenceCount: number; evidences: Evidence[] } | null>(null)
const graphStatus = ref<'idle' | 'loading' | 'success' | 'empty' | 'error'>('idle')
const evidencePreviewStatus = ref<'loading' | 'success' | 'error'>('loading')
const graphCatalog = ref<KnowledgeGraphSummary[]>([])
const graphVersionTotal = ref(0)
const graphRoleTotal = ref(0)
const graphVisibleTotal = ref(0)
const panoramaGraph = shallowRef<KnowledgeGraphProjection | null>(null)
const heroFocusGraph = ref<KnowledgeGraphProjection | null>(null)
const heroFocusMatch = ref<KnowledgeGraphSearchMatch | null>(null)
const heroSearchQuery = ref('')
const heroSearchLoading = ref(false)
const heroSearchSuggestions = ref<KnowledgeGraphSearchMatch[]>([])
const heroActiveNodeId = ref('')
const homeBootVisible = ref(!showRolePicker.value)
const homeBootPhase = ref<'loading' | 'ready' | 'hidden'>(
  showRolePicker.value ? 'hidden' : 'loading',
)
const graphRef = ref<HTMLDivElement | null>(null)
let graphChart: echarts.ECharts | undefined
let graphObserver: IntersectionObserver | undefined
const compactViewport = ref(window.innerWidth <= 820)
const activeEvidence = ref(0)
const prefersReducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')
const graphInView = ref(true)
const documentVisibility = useDocumentVisibility()
const graphMotionEnabled = computed(() => !prefersReducedMotion.value && graphInView.value && documentVisibility.value === 'visible')

const invalidGraphLabels = new Set([
  '', 'true', 'false', 'null', 'undefined', 'none', 'n/a', 'na', '[object object]', '{}', '[]',
])

function normalizeGraphLabel(value: unknown) {
  if (typeof value !== 'string') return ''
  const label = value.replace(/\s+/g, ' ').trim()
  return invalidGraphLabels.has(label.toLocaleLowerCase('en-US')) ? '' : label
}

function compactGraphLabel(label: string, maxLength: number) {
  const characters = Array.from(label)
  return characters.length > maxLength ? `${characters.slice(0, maxLength - 1).join('')}…` : label
}

function isRenderableGraphNode(node: KnowledgeGraphProjection['nodes'][number]) {
  return Boolean(normalizeGraphLabel(node.label)) && ['role', 'skill', 'responsibility'].includes(node.kind)
}

function orbitPosition(
  index: number,
  total: number,
  radiusX: number,
  radiusY: number,
  startAngle = -92,
) {
  const ringCount = total > 500 ? 5 : total > 100 ? 3 : total > 36 ? 2 : 1
  const ring = index % ringCount
  const position = Math.floor(index / ringCount)
  const ringTotal = Math.ceil(total / ringCount)
  const radiusScale = ringCount === 1 ? 1 : 0.38 + ((ring + 1) / ringCount) * 0.62
  const angle = ((startAngle + (360 / Math.max(ringTotal, 1)) * position + ring * (180 / ringCount)) * Math.PI) / 180
  const drift = position % 2 === 0 ? 1 : -1
  return [
    Math.round(HERO_GRAPH_CENTER.x + Math.cos(angle) * radiusX * radiusScale + drift * ((position % 5) * 4)),
    Math.round(HERO_GRAPH_CENTER.y + Math.sin(angle) * radiusY * radiusScale - drift * ((position % 4) * 3)),
  ] as const
}

function uniqueByNormalizedLabel<T extends { label: string }>(items: readonly T[]) {
  const seen = new Set<string>()
  return items.filter((item) => {
    const label = normalizeGraphLabel(item.label)
    const key = label.toLocaleLowerCase('zh-CN')
    if (!key || seen.has(key)) return false
    seen.add(key)
    return true
  })
}

const summaryStatus = computed(() => {
  if (graphStatus.value === 'loading' || graphStatus.value === 'idle') return 'loading'
  if (hasRealGraphData.value) return 'success'
  return graphStatus.value === 'error' ? 'error' : 'empty'
})
const graphStats = computed(() => {
  const catalog = graphCatalog.value
  const projection = panoramaGraph.value
  const projectionNodes = projection?.nodes ?? []
  const visibleGraphs = graphVisibleTotal.value || catalog.length
  const graphVersions = graphVersionTotal.value || visibleGraphs
  const uniqueRoles = graphRoleTotal.value || visibleGraphs
  const roleNodes = projectionNodes.filter((node) => node.kind === 'role').length || visibleGraphs
  const skillCount = catalog.reduce((total, item) => total + item.skill_count, 0)
  const responsibilityCount = catalog.reduce((total, item) => total + item.responsibility_count, 0)
  const evidenceTotal = catalog.reduce((total, item) => total + item.evidence_count, 0)
  return {
    graphVersions,
    uniqueRoles,
    visibleGraphs,
    roleNodes,
    skillCount,
    responsibilityCount,
    evidenceTotal,
    sourceGraphCount: projection?.source_graph_count ?? 0,
    edgeCount: projection?.edges.length ?? 0,
  }
})
const hasRealGraphData = computed(() => graphStats.value.visibleGraphs > 0 || Boolean(panoramaGraph.value?.nodes.length))
const scaleMetrics = computed(() => {
  if (hasRealGraphData.value) {
    return [
      { label: '图谱版本', value: graphStats.value.graphVersions, tone: 'primary' as const, trend: '真实 JSON 图谱' },
      { label: '唯一岗位', value: graphStats.value.uniqueRoles, tone: 'primary' as const, trend: '按岗位归并版本' },
      { label: '有效图谱', value: graphStats.value.visibleGraphs, tone: 'success' as const, trend: '技能与要求完整' },
      { label: '技能要求', value: graphStats.value.skillCount, tone: 'success' as const, trend: '跨岗位汇总' },
      { label: '职责节点', value: graphStats.value.responsibilityCount, tone: 'success' as const, trend: '职责证据链' },
      { label: '证据切片', value: graphStats.value.evidenceTotal, tone: 'warning' as const, trend: '可追溯来源' },
    ]
  }
  return dashboard.value?.metrics ?? []
})
const evidenceConfidence = computed(() => {
  const evidences = dashboard.value?.evidences ?? []
  if (!evidences.length) return undefined
  return Math.round((evidences.reduce((total, item) => total + item.confidence, 0) / evidences.length) * 100)
})
const evidenceCount = computed(() => dashboard.value?.evidenceCount ?? graphStats.value.evidenceTotal)
const evidenceItems = computed(() => dashboard.value?.evidences ?? [])
const heroGraphSource = computed(() => heroFocusGraph.value ?? panoramaGraph.value)
const activeEvidenceItem = computed(() => evidenceItems.value[activeEvidence.value] ?? evidenceItems.value[0])
const heroGraphCountLabel = computed(() => (
  graphStatus.value === 'loading'
    ? '正在同步图谱数据'
    : graphStatus.value === 'error'
      ? '图谱连接中断'
      : `${formatCount(graphStats.value.sourceGraphCount || graphStats.value.visibleGraphs)} 份图谱 · 全库 ${formatCount(panoramaGraph.value?.nodes.length ?? 0)} 个节点`
))
const heroFeaturedRoles = computed(() => graphCatalog.value
  .map((item) => ({
    graphId: item.graph_id,
    name: normalizeGraphLabel(item.role_name),
    meta: `${formatCount(item.skill_count)} 技能 · ${formatCount(item.responsibility_count)} 职责`,
    score: item.skill_count * 2 + item.responsibility_count + item.evidence_count,
  }))
  .filter((item) => item.name)
  .sort((left, right) => right.score - left.score || left.name.localeCompare(right.name))
  .slice(0, 4))
const bootGraphNodes = computed(() => {
  const projectionNodes: BootGraphNodeSource[] = (heroGraphSource.value?.nodes ?? [])
    .filter(isRenderableGraphNode)
    .map((node) => ({
      id: node.id,
      label: normalizeGraphLabel(node.label),
      kind: node.kind,
    }))
  const evidenceNodes: BootGraphNodeSource[] = Array.from(new Set(
    (heroGraphSource.value?.edges ?? []).flatMap((edge) => edge.evidence_ids),
  ))
    .filter(Boolean)
    .slice(0, 14)
    .map((evidenceId, index) => ({
      id: `evidence:${evidenceId}`,
      label: `证据切片 ${String(index + 1).padStart(2, '0')}`,
      kind: 'evidence',
    }))
  const catalogNodes: BootGraphNodeSource[] = graphCatalog.value.map((item) => ({
    id: `catalog:${item.graph_id}`,
    label: normalizeGraphLabel(item.role_name),
    kind: 'role',
  }))
  const sourceNodes = uniqueByNormalizedLabel([...projectionNodes, ...catalogNodes])
  return [...sourceNodes, ...evidenceNodes].slice(0, 72).map((node, index) => ({
    id: node.id,
    label: compactGraphLabel(node.label, index % 5 === 0 ? 18 : 14),
    kind: node.kind,
  }))
})

const bootGraphEdges = computed(() => {
  const sourceEdges = heroGraphSource.value?.edges ?? []
  const evidenceEdges = sourceEdges.flatMap((edge, edgeIndex) => edge.evidence_ids.slice(0, 2).map((evidenceId, evidenceIndex) => ({
    id: `evidence-support:${edge.id}:${edgeIndex}:${evidenceIndex}`,
    source: edge.target,
    target: `evidence:${evidenceId}`,
    kind: 'evidence_support',
  }))).slice(0, 36)
  return [...sourceEdges, ...evidenceEdges]
})

const heroGraphNodes = computed<HeroGraphNode[]>(() => {
  const projection = heroGraphSource.value
  if (!projection?.nodes.length) return []

  const colors: Record<KnowledgeGraphProjectionNodeKind, Pick<HeroGraphNode, 'color' | 'border' | 'tone'>> = {
    role: { color: '#dceaff', border: '#3b82f6', tone: 'role' },
    responsibility: { color: '#edf4ff', border: '#8bb4ed', tone: 'responsibility' },
    skill: { color: '#f5f9ff', border: '#93baf2', tone: 'skill' },
  }
  const degrees = new Map<string, number>()
  projection.edges.forEach((edge) => {
    degrees.set(edge.source, (degrees.get(edge.source) ?? 0) + 1)
    degrees.set(edge.target, (degrees.get(edge.target) ?? 0) + 1)
  })
  const nodeById = new Map(projection.nodes.map((node) => [node.id, node]))
  const requirementsByRole = new Map<string, typeof projection.edges>()
  projection.edges.forEach((edge) => {
    if (edge.kind !== 'requirement' || nodeById.get(edge.source)?.kind !== 'role') return
    const roleRequirements = requirementsByRole.get(edge.source) ?? []
    roleRequirements.push(edge)
    requirementsByRole.set(edge.source, roleRequirements)
  })
  const roleLimit = compactViewport.value ? 4 : 9
  const skillLimitPerRole = compactViewport.value ? 3 : 5
  const roleCandidates = projection.nodes
    .filter((node) => node.kind === 'role' && isRenderableGraphNode(node) && requirementsByRole.has(node.id))
  const focusNode = projection.nodes.find((node) => node.id === projection.focus_node_id)
  const focusRoleIds = new Set(
    focusNode?.kind === 'skill'
      ? projection.edges
        .filter((edge) => edge.kind === 'requirement' && edge.target === focusNode.id)
        .map((edge) => edge.source)
      : [],
  )
  roleCandidates.sort((left, right) => {
    const leftFocus = left.id === projection.focus_node_id || focusRoleIds.has(left.id) ? 1 : 0
    const rightFocus = right.id === projection.focus_node_id || focusRoleIds.has(right.id) ? 1 : 0
    return rightFocus - leftFocus
      || (requirementsByRole.get(right.id)?.length ?? 0) - (requirementsByRole.get(left.id)?.length ?? 0)
      || left.label.localeCompare(right.label)
  })
  const selectedRoleIds = new Set(roleCandidates.slice(0, roleLimit).map((node) => node.id))
  const selectedSkillIds = new Set<string>()
  if (focusNode?.kind === 'skill') selectedSkillIds.add(focusNode.id)
  if (focusNode?.kind === 'role') selectedRoleIds.add(focusNode.id)
  selectedRoleIds.forEach((roleId) => {
    const requirements = requirementsByRole.get(roleId) ?? []
    requirements
      .slice()
      .sort((left, right) => (degrees.get(right.target) ?? 0) - (degrees.get(left.target) ?? 0))
      .slice(0, skillLimitPerRole)
      .forEach((edge) => selectedSkillIds.add(edge.target))
  })
  const visibleNodes = projection.nodes.filter((node) => (
    (node.kind === 'role' && selectedRoleIds.has(node.id))
    || (node.kind === 'skill' && selectedSkillIds.has(node.id))
  ))
  const geometry: Record<KnowledgeGraphProjectionNodeKind, { radiusX: number; radiusY: number; angle: number; labels: number }> = {
    role: { radiusX: 492, radiusY: 198, angle: -102, labels: 6 },
    responsibility: { radiusX: 352, radiusY: 150, angle: -64, labels: 4 },
    skill: { radiusX: 360, radiusY: 132, angle: -86, labels: 8 },
  }

  return (['role', 'responsibility', 'skill'] as const).flatMap((kind) => {
    const kindNodes = visibleNodes
      .filter((node) => node.kind === kind && isRenderableGraphNode(node))
      .sort((left, right) => {
        const leftFocus = left.id === projection.focus_node_id ? 1 : 0
        const rightFocus = right.id === projection.focus_node_id ? 1 : 0
        return rightFocus - leftFocus
          || (degrees.get(right.id) ?? 0) - (degrees.get(left.id) ?? 0)
          || left.label.localeCompare(right.label)
      })
    const orbit = geometry[kind]
    return kindNodes.map((node, index): HeroGraphNode => {
      const [x, y] = orbitPosition(index, kindNodes.length, orbit.radiusX, orbit.radiusY, orbit.angle)
      const selected = node.id === projection.focus_node_id || node.id === heroActiveNodeId.value
      // Spread readable labels around the graph instead of crowding one quadrant.
      const label = selected || index % Math.max(1, Math.ceil(kindNodes.length / orbit.labels)) === 0
      const prominent = selected || label || (kind === 'role' && index < 3)
      const size = selected ? 64 : kind === 'role' ? (prominent ? 31 : 17) : prominent ? 24 : 12
      return {
        id: node.id,
        name: node.label,
        displayName: compactGraphLabel(normalizeGraphLabel(node.label), kind === 'role' ? 18 : 15),
        x,
        y,
        size,
        label,
        kind,
        ...colors[kind],
        tone: prominent ? colors[kind].tone : 'minor',
      }
    })
  })
})

const heroGraphLinks = computed<HeroGraphLink[]>(() => {
  const projection = heroGraphSource.value
  if (!projection?.edges.length) return []
  const nodeIds = new Set(heroGraphNodes.value.map((node) => node.id))
  return projection.edges
    .filter((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target))
    .map((edge) => [edge.source, edge.target] as const)
})

// Adapted from Apache ECharts' open-source lines + effectScatter constellation pattern.
const graphOption = computed<EChartsOption>(() => {
  const nodes = heroGraphNodes.value
  const links = heroGraphLinks.value
  const nodeMap = new Map(nodes.map((node) => [node.id, node]))
  const majorNodes = nodes.filter((node) => node.tone !== 'minor')
  const minorNodes = nodes.filter((node) => node.tone === 'minor')
  const routeData = links.flatMap(([sourceId, targetId]) => {
    const source = nodeMap.get(sourceId)
    const target = nodeMap.get(targetId)
    if (!source || !target) return []
    return [{
      coords: [[source.x, source.y], [target.x, target.y]],
      lineStyle: { color: source.border },
    }]
  })
  const activeRoutes = routeData.filter((_, index) => index % 220 === 0).slice(0, 6)

  const toNodeData = (items: HeroGraphNode[]) => items.map((node) => {
    const active = !heroActiveNodeId.value || heroActiveNodeId.value === node.id
    const selected = heroActiveNodeId.value === node.id
    return {
      id: node.id,
      name: node.name,
      value: [node.x, node.y],
      symbolSize: selected ? node.size * 1.24 : node.size,
      itemStyle: {
        color: node.color,
        opacity: active ? 1 : .24,
        borderColor: selected ? '#006cff' : node.border,
        borderWidth: selected ? 3.2 : node.tone === 'minor' ? 0.8 : 1.6,
        shadowBlur: selected ? 12 : 0,
        shadowColor: `${selected ? '#006cff' : node.border}88`,
      },
      label: {
        show: (node.label || selected) && (!compactViewport.value || node.kind === 'role' || selected),
        formatter: node.displayName ?? node.name,
        color: selected ? '#006cff' : '#304967',
        fontSize: compactViewport.value ? 11 : selected ? 15 : node.tone === 'minor' ? 11 : 13,
        fontWeight: selected ? 650 : 500,
        width: compactViewport.value ? 104 : node.tone === 'role' ? 150 : node.tone === 'responsibility' ? 164 : 118,
        overflow: 'truncate' as const,
        ellipsis: '…',
        lineHeight: 19,
        position: compactViewport.value ? 'bottom' as const : node.x > HERO_GRAPH_WIDTH * 0.76 ? 'left' as const : 'right' as const,
      },
    }
  })

  return {
    animation: graphMotionEnabled.value,
    animationDuration: 900,
    animationDurationUpdate: 520,
    backgroundColor: 'transparent',
    textStyle: { fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif' },
    grid: { left: 20, right: 26, top: 24, bottom: 40 },
    xAxis: { type: 'value', min: 0, max: HERO_GRAPH_WIDTH, show: false },
    yAxis: { type: 'value', min: 0, max: HERO_GRAPH_HEIGHT, inverse: true, show: false },
    tooltip: {
      trigger: 'item',
      formatter: (params) => {
        if (!params || typeof params !== 'object' || !('name' in params)) return ''
        return String(params.name || '关系信号')
      },
      backgroundColor: 'rgba(255, 255, 255, .96)',
      borderColor: '#d7e5f5',
      textStyle: { color: '#17345f' },
    },
    series: [
      {
        type: 'lines',
        coordinateSystem: 'cartesian2d',
        z: 1,
        silent: true,
        data: routeData,
        lineStyle: { width: 1, opacity: .24, curveness: .1 },
      },
      {
        type: 'lines',
        coordinateSystem: 'cartesian2d',
        z: 2,
        silent: true,
        data: activeRoutes,
        lineStyle: { width: 1.3, opacity: .38, curveness: .1 },
        effect: {
          show: graphMotionEnabled.value,
          period: 3.8,
          trailLength: .22,
          symbol: 'circle',
          symbolSize: 4,
          color: '#5796ed',
        },
      },
      {
        type: 'effectScatter',
        coordinateSystem: 'cartesian2d',
        z: 3,
        showEffectOn: graphMotionEnabled.value ? 'render' : 'emphasis',
        rippleEffect: { period: 4.2, scale: 1.45, brushType: 'stroke' },
        data: toNodeData(majorNodes),
        labelLayout: { hideOverlap: true, moveOverlap: 'shiftY' },
        emphasis: { scale: 1.18, focus: 'self' },
      },
      {
        type: 'scatter',
        coordinateSystem: 'cartesian2d',
        z: 3,
        data: toNodeData(minorNodes),
        labelLayout: { hideOverlap: true, moveOverlap: 'shiftY' },
        emphasis: { scale: 1.28, focus: 'self' },
      },
    ],
  }
})

function formatCount(value: number | string | undefined) {
  return typeof value === 'number' ? new Intl.NumberFormat('zh-CN').format(value) : String(value ?? '--')
}

function renderGraph() {
  if (!graphRef.value) return
  graphChart ??= echarts.init(graphRef.value)
  graphChart.setOption(graphOption.value, true)
  graphChart.off('click')
  graphChart.on('click', (params) => {
    if (!params || typeof params !== 'object' || params.componentType !== 'series') return
    const data = params.data as { id?: string } | undefined
    if (!data?.id) return
    heroActiveNodeId.value = data.id
  })
}

function resizeGraph() {
  compactViewport.value = window.innerWidth <= 820
  graphChart?.resize()
}

async function loadHomeData() {
  if (!showRolePicker.value && homeBootPhase.value === 'hidden') {
    homeBootVisible.value = true
    homeBootPhase.value = 'loading'
  }
  await loadGraphLandingData()
  void loadDashboardEvidence()
  finishHomeBoot()
}

async function loadDashboardEvidence() {
  evidencePreviewStatus.value = 'loading'
  try {
    const evidences = await getDashboardEvidencePreview()
    dashboard.value = {
      metrics: [],
      evidenceCount: graphStats.value.evidenceTotal,
      evidences,
    }
    evidencePreviewStatus.value = 'success'
  } catch {
    // The graph remains useful when the optional evidence preview is offline.
    evidencePreviewStatus.value = 'error'
  }
}

async function loadGraphLandingData() {
  graphStatus.value = 'loading'
  const [catalogResult, panoramaResult] = await Promise.allSettled([
    listKnowledgeGraphs(),
    getKnowledgeGraphPanorama('all'),
  ])

  if (catalogResult.status === 'fulfilled') {
    const catalog = catalogResult.value
    graphCatalog.value = catalog.items
    graphVersionTotal.value = catalog.version_total
    graphRoleTotal.value = catalog.role_total
    graphVisibleTotal.value = catalog.visible_total
  }
  if (panoramaResult.status === 'fulfilled') panoramaGraph.value = panoramaResult.value

  const hasData = Boolean(graphCatalog.value.length || panoramaGraph.value?.nodes.length)
  const hasError = catalogResult.status === 'rejected' || panoramaResult.status === 'rejected'
  graphStatus.value = hasError ? 'error' : hasData ? 'success' : 'empty'
}

function finishHomeBoot() {
  if (!homeBootVisible.value) {
    homeBootPhase.value = 'hidden'
    return
  }
  homeBootPhase.value = 'ready'
}

function dismissHomeBoot() {
  homeBootPhase.value = 'hidden'
  homeBootVisible.value = false
}

async function focusHeroGraph(match: KnowledgeGraphSearchMatch) {
  heroSearchLoading.value = true
  try {
    const focused = await searchKnowledgeGraph('', match.node_id, 2)
    heroFocusGraph.value = focused.graph
    heroFocusMatch.value = match
    heroActiveNodeId.value = match.node_id
    await nextTick()
    renderGraph()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '图谱聚焦失败')
  } finally {
    heroSearchLoading.value = false
  }
}

async function searchHeroGraph(query = heroSearchQuery.value) {
  const keyword = query.trim()
  if (!keyword) {
    resetHeroGraphFocus()
    return
  }
  heroSearchQuery.value = keyword
  heroSearchLoading.value = true
  try {
    heroSearchSuggestions.value = []
    const result = await searchKnowledgeGraph(keyword)
    heroSearchSuggestions.value = result.matches.slice(0, 6)
    const match = result.matches[0]
    if (!match) {
      ElMessage.info('暂时没有找到匹配的岗位、职责或技能')
      return
    }
    await focusHeroGraph(match)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '图谱搜索失败')
  } finally {
    heroSearchLoading.value = false
  }
}

function resetHeroGraphFocus() {
  heroFocusGraph.value = null
  heroFocusMatch.value = null
  heroSearchSuggestions.value = []
  heroSearchQuery.value = ''
  heroActiveNodeId.value = ''
  void nextTick(renderGraph)
}

function onSurfaceEntered() {
  renderGraph()
  refreshSurface()
}

function selectEvidence(index: number) {
  activeEvidence.value = index
}

function onEvidenceKeydown(event: KeyboardEvent, index: number) {
  const count = Math.min(evidenceItems.value.length, 3)
  if (!count) return
  let next: number
  if (event.key === 'ArrowDown' || event.key === 'ArrowRight') next = (index + 1) % count
  else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') next = (index - 1 + count) % count
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = count - 1
  else return
  event.preventDefault()
  selectEvidence(next)
  document.getElementById(`evidence-tab-${next}`)?.focus()
}

function openRolePicker() {
  router.push({ path: '/login', query: { ...route.query, mode: 'login' } })
}

function backToHome() {
  const query = route.query.redirect ? { redirect: route.query.redirect } : undefined
  router.push({ path: '/login', query })
}

function selectLoginType(type: LoginType) {
  loginType.value = type
  authPanel.value = 'login'
  appStore.clearAuthError()
  loginFormRef.value?.clearValidate()
}

function showRegister() {
  authPanel.value = 'register'
  appStore.clearAuthError()
  registerFormRef.value?.clearValidate()
}

function showLogin() {
  authPanel.value = 'login'
  appStore.clearAuthError()
  loginFormRef.value?.clearValidate()
}

async function submitLogin() {
  const valid = await loginFormRef.value?.validate().catch(() => false)
  if (!valid) return
  try {
    await appStore.authenticate({
      account: loginForm.account,
      password: loginForm.password,
      login_type: loginType.value,
      remember_me: loginForm.remember_me,
    })
    await router.push(redirectPath.value || appStore.homePath)
  } catch {
    // The store exposes the normalized message in the login card.
  }
}

async function submitRegister() {
  const valid = await registerFormRef.value?.validate().catch(() => false)
  if (!valid) return
  try {
    await appStore.register({
      account: registerForm.account,
      password: registerForm.password,
      display_name: registerForm.display_name,
      consent: registerForm.consent,
    })
    ElMessage.success('注册成功，正在进入个人工作台')
    await router.push(redirectPath.value || appStore.homePath)
  } catch {
    // The store exposes the normalized message in the registration card.
  }
}

function showRecoveryNotice() {
  ElMessage.info(loginType.value === 'personal' ? '密码找回服务正在接入，请联系平台管理员' : '请联系账号发放管理员重置密码')
}

function showPolicy(name: string) {
  ElMessage.info(`${name}将在数据控制中心提供完整版本`)
}

watch(showRolePicker, async (isPicker) => {
  if (isPicker) {
    graphChart?.dispose()
    graphChart = undefined
    return
  }
  if (!hasRealGraphData.value) await loadHomeData()
  await nextTick()
  renderGraph()
})

watch(graphRef, (element) => {
  graphObserver?.disconnect()
  if (!element) return
  graphObserver = new IntersectionObserver(([entry]) => {
    graphInView.value = entry.isIntersecting
  }, { rootMargin: '80px' })
  graphObserver.observe(element)
  renderGraph()
})

watch(graphOption, async () => {
  await nextTick()
  renderGraph()
})

onMounted(async () => {
  if (!showRolePicker.value) void loadHomeData()
  await nextTick()
  renderGraph()
  window.addEventListener('resize', resizeGraph)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeGraph)
  graphChart?.dispose()
  graphObserver?.disconnect()
})
</script>

<template>
  <main :class="['landing-page', { 'is-auth-page': showRolePicker, 'is-scrolled': scrolled }]">
    <OpeningGraphSplash
      v-if="holdOpeningPreview && homeBootVisible && !showRolePicker"
      :nodes="bootGraphNodes"
      :edges="bootGraphEdges"
      :metrics="graphStats"
      :phase="homeBootPhase"
      :auto-dismiss="!holdOpeningPreview"
      @dismiss="dismissHomeBoot"
    />
    <header
      class="landing-nav"
      data-testid="home-nav"
    >
      <button
        class="landing-brand"
        type="button"
        aria-label="返回 RolePulse 主页"
        @click="backToHome"
      >
        <BrandMark class="landing-brand-mark" />
        <span><strong>RolePulse</strong></span>
      </button>
      <nav
        v-if="!showRolePicker"
        class="landing-links"
        aria-label="主页导航"
      >
        <a
          href="#overview"
          :class="{ active: activeSection === 'overview' }"
          data-testid="home-nav-overview"
          @click.prevent="scrollToSection('overview')"
        >概览</a>
        <a
          href="#capabilities"
          :class="{ active: activeSection === 'capabilities' }"
          data-testid="home-nav-capabilities"
          @click.prevent="scrollToSection('capabilities')"
        >平台能力</a>
        <a
          href="#evidence"
          :class="{ active: activeSection === 'evidence' }"
          data-testid="home-nav-evidence"
          @click.prevent="scrollToSection('evidence')"
        >证据体系</a>
      </nav>
      <el-button
        v-if="!showRolePicker"
        type="primary"
        class="landing-login-button"
        data-testid="home-login"
        @click="openRolePicker"
      >
        登录平台
        <el-icon><ArrowRight /></el-icon>
      </el-button>
      <el-button
        v-else
        text
        class="back-home-button"
        data-testid="back-home"
        @click="backToHome"
      >
        <el-icon><ArrowLeft /></el-icon>
        返回主页
      </el-button>
    </header>

    <Transition
      name="surface"
      mode="out-in"
      @after-enter="onSurfaceEntered"
    >
      <div
        v-if="!showRolePicker"
        key="home"
        class="home-surface"
      >
        <section
          id="overview"
          class="landing-hero"
          data-landing-section
          data-testid="home-hero"
        >
          <div class="hero-intro">
            <AnimatedContent
              class="hero-copy"
              trigger="mount"
              :stagger="0.08"
              :blur="3"
            >
              <span class="eyebrow">ROLEPULSE / TALENT INTELLIGENCE</span>
              <h1>看见岗位变化，<br><span>找到成长方向。</span></h1>
              <div class="hero-actions">
                <el-button
                  type="primary"
                  size="large"
                  data-testid="home-hero-login"
                  @click="openRolePicker"
                >
                  开始探索 <el-icon><ArrowRight /></el-icon>
                </el-button>
                <button
                  class="text-link"
                  type="button"
                  data-testid="home-enter-graph"
                  @click="scrollToSection('graph-demo')"
                >
                  浏览真实图谱 <el-icon><Bottom /></el-icon>
                </button>
              </div>
            </AnimatedContent>
            <AnimatedContent
              class="hero-aside"
              trigger="mount"
              :delay="0.2"
            >
              <p class="hero-lead">
                连接岗位、技能与证据。<br>让职业世界的变化，成为你下一步的方向。
              </p>
              <span class="connection-status">
                <i :class="['status-dot', { 'is-pending': graphStatus === 'loading' || graphStatus === 'idle', 'is-error': graphStatus === 'error' }]" />
                {{ graphStatus === 'error' ? '连接暂时中断' : graphStatus === 'loading' || graphStatus === 'idle' ? '正在连接岗位数据库' : graphStatus === 'empty' ? '暂无图谱数据' : '已连接真实岗位数据库' }}
              </span>
            </AnimatedContent>
          </div>

          <AnimatedContent
            id="graph-demo"
            class="hero-demo"
            trigger="mount"
            :delay="0.25"
            :distance="32"
            :duration="0.9"
          >
            <SpotlightCard
              class="hero-graph-card"
              spotlight-color="#006cff"
            >
              <div class="hero-graph-card-head">
                <div class="demo-title">
                  <el-icon><Connection /></el-icon><strong>岗位能力图谱</strong><span>LIVE EXPLORER</span>
                </div>
                <span class="graph-live-label">{{ heroGraphCountLabel }}</span>
              </div>
              <div class="graph-workspace">
                <aside class="graph-sidebar">
                  <div class="graph-sidebar-heading">
                    <span>探索职业世界</span><el-icon><TopRight /></el-icon>
                  </div>
                  <div class="sidebar-count">
                    <strong>{{ graphStatus === 'loading' || graphStatus === 'idle' ? '—' : formatCount(graphStats.uniqueRoles) }}</strong><span>个岗位，更多可能</span>
                  </div>
                  <span class="sidebar-caption">从一个岗位开始</span>
                  <div
                    v-if="heroFeaturedRoles.length"
                    class="hero-featured-roles"
                  >
                    <button
                      v-for="item in heroFeaturedRoles"
                      :key="item.graphId"
                      type="button"
                      :title="item.name"
                      :data-testid="`home-featured-${item.graphId}`"
                      @click="searchHeroGraph(item.name)"
                    >
                      <span><strong>{{ item.name }}</strong><small>{{ item.meta }}</small></span><el-icon><ArrowRight /></el-icon>
                    </button>
                  </div>
                  <el-skeleton
                    v-else-if="graphStatus === 'loading' || graphStatus === 'idle'"
                    :rows="4"
                    animated
                  />
                  <p
                    v-else
                    class="sidebar-empty"
                  >
                    {{ graphStatus === 'error' ? '连接恢复后可浏览岗位' : '暂无岗位目录' }}
                  </p>
                  <div class="graph-key">
                    <span><i />岗位</span><span><i />技能</span><span>连接即能力要求</span>
                  </div>
                </aside>
                <div class="graph-main">
                  <div class="graph-toolbar">
                    <span>{{ heroFocusMatch ? heroFocusMatch.label : '岗位与技能 · 关联预览' }}</span>
                    <button
                      v-if="heroFocusMatch"
                      class="text-link"
                      type="button"
                      data-testid="home-graph-reset"
                      @click="resetHeroGraphFocus"
                    >
                      返回总览 <el-icon><RefreshRight /></el-icon>
                    </button>
                    <span
                      v-else
                      class="graph-hint"
                    >点击节点，聚焦关系</span>
                  </div>
                  <div
                    class="hero-graph-stage"
                    data-testid="home-graph-panel"
                  >
                    <div
                      v-if="graphStatus === 'loading' || graphStatus === 'idle'"
                      class="hero-graph-state"
                    >
                      <span class="graph-loader" /><strong>正在展开岗位世界</strong><span>岗位与技能正在连接</span>
                    </div>
                    <div
                      v-else-if="graphStatus === 'error'"
                      class="hero-graph-state"
                    >
                      <strong>暂时无法连接岗位图谱</strong><span>数据加载失败，请重试。</span>
                      <el-button
                        size="small"
                        type="primary"
                        plain
                        data-testid="home-graph-retry"
                        @click="loadHomeData"
                      >
                        重新连接
                      </el-button>
                    </div>
                    <el-empty
                      v-else-if="graphStatus === 'empty'"
                      description="图谱目录暂无可展示的岗位"
                    />
                    <div
                      v-else
                      ref="graphRef"
                      class="hero-graph"
                      data-testid="home-graph"
                    />
                  </div>
                  <div class="hero-graph-footer">
                    <el-input
                      v-model="heroSearchQuery"
                      clearable
                      size="large"
                      placeholder="搜索岗位或技能，如 Python"
                      data-testid="home-graph-search"
                      @keyup.enter="searchHeroGraph()"
                      @clear="resetHeroGraphFocus"
                    >
                      <template #prefix>
                        <el-icon><Search /></el-icon>
                      </template>
                      <template #append>
                        <el-button
                          :loading="heroSearchLoading"
                          data-testid="home-graph-search-submit"
                          @click="searchHeroGraph()"
                        >
                          搜索 <el-icon><ArrowRight /></el-icon>
                        </el-button>
                      </template>
                    </el-input>
                    <div
                      v-if="heroSearchSuggestions.length"
                      class="hero-search-suggestions"
                      data-testid="home-graph-matches"
                    >
                      <button
                        v-for="item in heroSearchSuggestions"
                        :key="item.node_id"
                        type="button"
                        @click="focusHeroGraph(item)"
                      >
                        <strong>{{ item.label }}</strong><span>{{ item.meta }}</span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </SpotlightCard>
            <div class="demo-caption">
              <span>来自真实图谱的高关联样本 · 搜索可定位其他节点</span><span>向下，发现更多 <el-icon><Bottom /></el-icon></span>
            </div>
          </AnimatedContent>
        </section>

        <section
          id="scale"
          class="landing-section scale-section"
          data-testid="home-scale"
        >
          <AnimatedContent>
            <div class="scale-heading">
              <span class="eyebrow">BUILT ON REAL DATA</span><p>每一个连接，都来自真实岗位。</p>
            </div>
            <div
              v-if="summaryStatus === 'loading'"
              class="scale-loading"
              data-testid="home-scale-loading"
            >
              <el-skeleton
                :rows="2"
                animated
              />
            </div>
            <div
              v-else-if="summaryStatus === 'error'"
              class="inline-state"
              data-testid="home-scale-error"
            >
              <span>规模数据暂时无法加载</span><el-button
                text
                type="primary"
                data-testid="home-scale-retry"
                @click="loadHomeData"
              >
                重新加载
              </el-button>
            </div>
            <el-empty
              v-else-if="summaryStatus === 'empty'"
              description="暂无规模数据"
              data-testid="home-scale-empty"
            />
            <div
              v-else
              class="scale-grid"
            >
              <article
                v-for="metric in scaleMetrics"
                :key="metric.label"
                class="scale-item"
                :data-testid="`home-scale-${metric.label}`"
              >
                <strong>{{ formatCount(metric.value) }}</strong><span>{{ metric.label }}</span>
              </article>
            </div>
          </AnimatedContent>
        </section>

        <section
          id="capabilities"
          class="landing-section capability-section"
          data-landing-section
          data-testid="home-capabilities"
        >
          <AnimatedContent class="section-heading">
            <div><span class="eyebrow">EXPLORE THE POSSIBILITIES</span><h2>从看见变化，到找到方向。</h2></div>
            <p>发现、验证、诊断、成长。<br>把关于职业的疑问，一步步变成行动。</p>
          </AnimatedContent>
          <div
            class="capability-grid"
            data-testid="home-capability-experience"
          >
            <AnimatedContent
              v-for="(item, index) in capabilityItems"
              :key="item.index"
              :delay="index % 2 * 0.07"
              :class="['capability-card', `capability-card-${item.index}`]"
              data-capability-active="false"
              @pointerenter="handleCapabilityPointer"
              @pointermove="handleCapabilityPointer"
              @pointerleave="clearCapabilityPointer"
            >
              <div
                class="capability-preview"
                aria-hidden="true"
              >
                <span class="capability-preview-grid" />
                <span class="capability-preview-beam" />
                <template v-if="index === 0">
                  <div class="preview-list">
                    <div
                      v-for="role in heroFeaturedRoles.slice(0, 3)"
                      :key="role.graphId"
                      class="preview-role"
                    >
                      <el-icon><Briefcase /></el-icon><span>{{ role.name }}</span><small>{{ role.meta }}</small>
                    </div><p v-if="!heroFeaturedRoles.length">
                      {{ graphStatus === 'loading' ? '岗位目录连接中' : '在图谱中探索岗位与技能' }}
                    </p>
                  </div>
                </template>
                <template v-else-if="index === 1">
                  <div class="preview-document">
                    <div><el-icon><DocumentChecked /></el-icon><span>来源可追溯</span><el-icon><Check /></el-icon></div><strong>{{ evidenceItems[0]?.title || '从岗位结论，回到原始证据。' }}</strong><p>{{ evidenceItems[0]?.source || '原文 · 来源 · 时间' }}</p>
                  </div>
                </template>
                <template v-else-if="index === 2">
                  <div class="preview-diagnosis">
                    <div class="diagnosis-file">
                      <el-icon><Document /></el-icon><span>你的简历</span>
                    </div><span class="preview-connector" /><div class="diagnosis-skills">
                      <span>提取技能 <el-icon><Check /></el-icon></span><span>对齐岗位 <el-icon><Connection /></el-icon></span><span>发现能力差距 <el-icon><TopRight /></el-icon></span>
                    </div>
                  </div>
                </template>
                <template v-else>
                  <div class="preview-path">
                    <div><span>01</span><strong>补齐技能</strong></div><i /><div><span>02</span><strong>项目实践</strong></div><i /><div><span>03</span><strong>目标岗位</strong></div>
                  </div>
                </template>
              </div>
              <div class="capability-card-copy">
                <span class="eyebrow">{{ item.index }} / {{ item.kicker }}</span><h3>{{ item.title }}</h3><p>{{ item.description }}</p>
                <div v-if="item.kicker === 'DIAGNOSE'" class="capability-model"><SparkSupportMark /></div>
                <button
                  type="button"
                  class="text-link"
                  :data-testid="`home-capability-${item.index}`"
                  @click="openRolePicker"
                >
                  {{ item.action }} <el-icon><TopRight /></el-icon>
                </button>
              </div>
            </AnimatedContent>
          </div>
        </section>

        <section
          id="evidence"
          class="landing-section evidence-section"
          data-landing-section
          data-testid="home-evidence"
        >
          <AnimatedContent class="evidence-inner">
            <div class="evidence-copy">
              <span class="eyebrow">EVIDENCE, NOT GUESSWORK</span><h2>每一个判断，<br>都有出处。</h2><p>不止看见结论，也看见支撑它的原文。<br>选择一条证据，了解判断从何而来。</p>
              <div
                v-if="evidencePreviewStatus === 'success' && evidenceItems.length"
                class="evidence-tabs"
                role="tablist"
                aria-label="原始证据"
                aria-orientation="vertical"
                data-testid="home-evidence-tabs"
              >
                <span
                  class="evidence-tab-highlight"
                  :style="{ transform: `translateY(${activeEvidence * 68}px)` }"
                />
                <button
                  v-for="(item, index) in evidenceItems.slice(0, 3)"
                  :id="`evidence-tab-${index}`"
                  :key="item.id"
                  type="button"
                  role="tab"
                  :aria-selected="activeEvidence === index"
                  aria-controls="evidence-detail"
                  :tabindex="activeEvidence === index ? 0 : -1"
                  :class="{ active: activeEvidence === index }"
                  :data-testid="`home-evidence-entry-${item.id}`"
                  @click="selectEvidence(index)"
                  @keydown="onEvidenceKeydown($event, index)"
                >
                  <span>0{{ index + 1 }}</span><span><strong>{{ item.source }}</strong><small>{{ item.date }}</small></span><el-icon><ArrowRight /></el-icon>
                </button>
              </div>
              <button
                class="text-link"
                type="button"
                data-testid="home-evidence-login"
                @click="openRolePicker"
              >
                查看完整证据链 <el-icon><ArrowRight /></el-icon>
              </button>
            </div>
            <div
              class="evidence-console"
              data-testid="home-evidence-console"
            >
              <div class="evidence-console-head">
                <span><el-icon><Document /></el-icon>原文证据</span><span>{{ formatCount(evidenceCount) }} 条关联证据</span>
              </div>
              <div
                v-if="evidencePreviewStatus === 'loading'"
                class="evidence-stream-state"
              >
                <el-skeleton
                  :rows="5"
                  animated
                />
              </div>
              <div
                v-else-if="evidencePreviewStatus === 'error'"
                class="evidence-stream-state"
              >
                <el-icon><WarningFilled /></el-icon><span>证据暂时无法加载</span><el-button
                  text
                  type="primary"
                  data-testid="home-evidence-retry"
                  @click="loadDashboardEvidence"
                >
                  重新连接
                </el-button>
              </div>
              <el-empty
                v-else-if="!evidenceItems.length"
                description="暂无证据"
              />
              <Transition
                v-else
                name="evidence-detail"
                mode="out-in"
              >
                <article
                  v-if="activeEvidenceItem"
                  id="evidence-detail"
                  :key="activeEvidenceItem.id"
                  class="evidence-detail"
                  role="tabpanel"
                  :aria-labelledby="`evidence-tab-${activeEvidence}`"
                  tabindex="0"
                  data-testid="home-evidence-detail"
                >
                  <div class="evidence-detail-meta">
                    <span>{{ activeEvidenceItem.source }}</span><time>{{ activeEvidenceItem.date }}</time>
                  </div><h3>{{ activeEvidenceItem.title }}</h3><blockquote>{{ activeEvidenceItem.excerpt }}</blockquote>
                  <div class="evidence-detail-confidence">
                    <span>证据可信度</span><strong>{{ Math.round(activeEvidenceItem.confidence * 100) }}<small>%</small></strong>
                  </div>
                </article>
              </Transition>
              <div class="evidence-console-foot">
                <span>保留原始来源，支持人工核验</span><span>样本平均可信度 {{ evidenceConfidence === undefined ? '—' : `${evidenceConfidence}%` }}</span>
              </div>
            </div>
          </AnimatedContent>
        </section>

        <section class="landing-section landing-cta">
          <AnimatedContent>
            <span class="eyebrow">YOUR NEXT CHAPTER</span><h2>下一步，从了解自己开始。</h2><p>让岗位变化可见，让人才成长有路。</p><el-button
              type="primary"
              size="large"
              data-testid="home-footer-login"
              @click="openRolePicker"
            >
              进入 RolePulse <el-icon><ArrowRight /></el-icon>
            </el-button>
          </AnimatedContent>
        </section>
        <footer class="landing-footer">
          <strong>RolePulse<span>岗位能力智能系统</span></strong><span>岗位 · 技能 · 证据 · 成长</span><button
            class="text-link"
            type="button"
            data-testid="home-back-top"
            @click="scrollToSection('overview')"
          >
            回到顶部 <el-icon><Top /></el-icon>
          </button>
        </footer>
      </div>

      <section
        v-else
        key="auth"
        class="auth-shell"
        data-testid="auth-window"
      >
        <div class="auth-card-wrap">
          <article class="auth-card">
            <div class="auth-card-heading">
              <h2>{{ authPanel === 'register' ? '注册个人账号' : '登录平台' }}</h2>
              <p v-if="authPanel === 'login'">
                登录后将依据账号真实角色自动进入对应工作台。
              </p>
              <p v-else>
                创建个人账号，管理简历、能力画像和职业成长路径。
              </p>
            </div>

            <div
              v-if="authPanel === 'login'"
              class="auth-type-switch"
              role="tablist"
              aria-label="登录账号类型"
            >
              <button
                type="button"
                :class="{ active: loginType === 'personal' }"
                data-testid="auth-tab-personal"
                @click="selectLoginType('personal')"
              >
                <el-icon><User /></el-icon>
                个人用户
              </button>
              <button
                type="button"
                :class="{ active: loginType === 'organization' }"
                data-testid="auth-tab-organization"
                @click="selectLoginType('organization')"
              >
                <el-icon><OfficeBuilding /></el-icon>
                机构账号
              </button>
            </div>

            <el-alert
              v-if="appStore.authError"
              :title="appStore.authError"
              type="error"
              :closable="false"
              show-icon
              class="auth-error"
              data-testid="auth-error"
            />

            <el-form
              v-if="authPanel === 'login'"
              ref="loginFormRef"
              :model="loginForm"
              :rules="loginRules"
              label-position="top"
              class="auth-form"
              data-testid="auth-login-form"
              @submit.prevent="submitLogin"
            >
              <el-form-item
                :label="loginType === 'personal' ? '手机号或邮箱' : '机构账号'"
                prop="account"
              >
                <el-input
                  v-model="loginForm.account"
                  size="large"
                  :placeholder="loginType === 'personal' ? '请输入手机号或邮箱' : '请输入系统发放的机构账号'"
                  autocomplete="username"
                  data-testid="auth-account"
                  @input="appStore.clearAuthError"
                />
              </el-form-item>
              <el-form-item
                label="密码"
                prop="password"
              >
                <el-input
                  v-model="loginForm.password"
                  size="large"
                  type="password"
                  placeholder="请输入密码"
                  autocomplete="current-password"
                  show-password
                  data-testid="auth-password"
                  @input="appStore.clearAuthError"
                  @keyup.enter="submitLogin"
                />
              </el-form-item>
              <div class="auth-form-options">
                <el-checkbox
                  v-model="loginForm.remember_me"
                  data-testid="auth-remember"
                >
                  记住登录状态
                </el-checkbox>
                <button
                  type="button"
                  @click="showRecoveryNotice"
                >
                  忘记密码
                </button>
              </div>
              <el-button
                type="primary"
                size="large"
                native-type="submit"
                class="auth-submit"
                :loading="authLoading"
                data-testid="auth-submit"
              >
                安全登录
              </el-button>
            </el-form>

            <el-form
              v-else
              ref="registerFormRef"
              :model="registerForm"
              :rules="registerRules"
              label-position="top"
              class="auth-form"
              data-testid="auth-register-form"
              @submit.prevent="submitRegister"
            >
              <el-form-item
                label="昵称"
                prop="display_name"
              >
                <el-input
                  v-model="registerForm.display_name"
                  size="large"
                  placeholder="用于个人工作台展示"
                  autocomplete="nickname"
                  data-testid="register-name"
                />
              </el-form-item>
              <el-form-item
                label="手机号或邮箱"
                prop="account"
              >
                <el-input
                  v-model="registerForm.account"
                  size="large"
                  placeholder="用于登录与安全通知"
                  autocomplete="username"
                  data-testid="register-account"
                />
              </el-form-item>
              <div class="auth-password-grid">
                <el-form-item
                  label="设置密码"
                  prop="password"
                >
                  <el-input
                    v-model="registerForm.password"
                    size="large"
                    type="password"
                    show-password
                    autocomplete="new-password"
                    data-testid="register-password"
                  />
                </el-form-item>
                <el-form-item
                  label="确认密码"
                  prop="confirm_password"
                >
                  <el-input
                    v-model="registerForm.confirm_password"
                    size="large"
                    type="password"
                    show-password
                    autocomplete="new-password"
                    data-testid="register-confirm-password"
                  />
                </el-form-item>
              </div>
              <el-form-item prop="consent">
                <el-checkbox
                  v-model="registerForm.consent"
                  data-testid="register-consent"
                >
                  我已阅读并同意
                  <button
                    type="button"
                    @click.stop="showPolicy('用户协议')"
                  >
                    用户协议
                  </button>
                  和
                  <button
                    type="button"
                    @click.stop="showPolicy('隐私政策')"
                  >
                    隐私政策
                  </button>
                </el-checkbox>
              </el-form-item>
              <el-button
                type="primary"
                size="large"
                native-type="submit"
                class="auth-submit"
                :loading="authLoading"
                data-testid="register-submit"
              >
                创建个人账号
              </el-button>
            </el-form>

            <div class="auth-card-footer">
              <template v-if="authPanel === 'login' && loginType === 'personal'">
                <span>首次使用 RolePulse？</span>
                <button
                  type="button"
                  data-testid="show-register"
                  @click="showRegister"
                >
                  注册个人账号
                </button>
              </template>
              <template v-else-if="authPanel === 'register'">
                <span>已经拥有个人账号？</span>
                <button
                  type="button"
                  data-testid="show-login"
                  @click="showLogin"
                >
                  返回登录
                </button>
              </template>
              <template v-else>
                <span>HR、专家和管理员账号由系统统一发放。</span>
                <button
                  type="button"
                  @click="showRecoveryNotice"
                >
                  联系管理员
                </button>
              </template>
            </div>
          </article>
        </div>
      </section>
    </Transition>
  </main>
</template>

<style scoped>
/* Layout and motion follow the React Bits landing page; product data remains RolePulse's. */
.landing-page {
  --landing-ink: #102a4d;
  --landing-muted: #405a78;
  --landing-meta: #526b89;
  --landing-canvas: #eff4fa;
  --landing-surface: #ffffff;
  --landing-well: #f1f5fb;
  --landing-line: #dce5f1;
  --landing-blue: #0667f5;
  --landing-cyan: #008fb9;
  --landing-ease: cubic-bezier(.21, .47, .32, .98);
  min-height: 100vh;
  overflow: clip;
  background-color: var(--landing-canvas);
  background-image:
    radial-gradient(ellipse 1100px 620px at 12% 0%, rgba(210, 224, 247, .65), transparent 78%),
    linear-gradient(180deg, #eff4fa 0%, #f5f7fb 44%, #eef3f8 100%);
  color: var(--landing-ink);
  font-family: var(--font-sans);
  font-size: 16px;
  font-weight: 400;
  line-height: 1.6;
  --el-font-family: var(--font-sans);
  --el-font-size-base: 15px;
  --el-font-size-small: 13px;
  --el-text-color-placeholder: #66758a;
  -webkit-font-smoothing: antialiased;
}
:global(body:has(.landing-page)::before) { display: none; }
.landing-page :deep(.el-button) { box-shadow: none; font-family: inherit; font-weight: 500; }
.landing-page :deep(.el-button--primary) { background: var(--landing-blue); border-color: var(--landing-blue); box-shadow: 0 8px 20px rgba(6, 103, 245, .18); }
.landing-page :deep(.el-button--primary:hover) { background: #0058db; border-color: #0058db; box-shadow: 0 10px 26px rgba(6, 103, 245, .28); }
.landing-page :deep(.el-button--large) { height: 46px; padding: 0 21px; border-radius: 8px; }
.landing-page :deep(.el-button .el-icon) { margin-left: 9px; }
.landing-page :deep(.el-button), .text-link { transition: color .2s ease, background .2s ease, border-color .2s ease, transform .25s var(--landing-ease); }
.landing-page :deep(.el-button:active), .text-link:active { transform: scale(.98); }
.landing-page button:focus-visible, .landing-page a:focus-visible { outline: 2px solid #468ffa; outline-offset: 4px; }
.landing-nav {
  position: fixed;
  z-index: 100;
  top: 18px;
  left: 50%;
  transform: translateX(-50%);
  width: min(1360px, calc(100% - 64px));
  min-height: 56px;
  padding: 0 8px 0 4px;
  display: flex;
  align-items: center;
  gap: 32px;
  border: 1px solid transparent;
  border-radius: 12px;
  transition: width .5s var(--landing-ease), background .5s ease, border-color .5s ease, padding .5s ease, box-shadow .5s ease;
}
.is-scrolled .landing-nav {
  width: min(1200px, calc(100% - 48px));
  padding-left: 17px;
  background: rgba(255,255,255,.88);
  backdrop-filter: blur(20px) saturate(1.3);
  border-color: var(--landing-line);
  box-shadow: 0 6px 24px #17263d06;
}
.landing-brand { display: inline-flex; align-items: center; gap: 10px; flex-shrink: 0; padding: 0; border: 0; color: inherit; background: transparent; cursor: pointer; }
.landing-brand-mark { --brand-emblem-size: 33px; }
.landing-brand strong { font-size: 21px; font-weight: 760; letter-spacing: .01em; color: #183963; }
.landing-links { display: flex; align-items: center; gap: 5px; padding-left: 24px; border-left: 1px solid #dce3ed; }
.landing-links a { padding: 8px 13px; border-radius: 7px; color: #405a78; font-size: 15px; font-weight: 550; transition: color .25s, background .25s, transform .25s var(--landing-ease); }
.landing-links a:hover { transform: translateY(-1px); }
.landing-links a:hover, .landing-links a.active { color: #0667f5; background: #f1f6ff; }
.landing-login-button, .back-home-button { margin-left: auto; height: 36px; border-radius: 7px; }
.landing-login-button { min-width: 106px; }
.landing-hero, .landing-section, .landing-footer { width: min(1320px, calc(100% - 88px)); margin: 0 auto; }
.landing-hero { padding-top: 143px; }
.hero-intro { display: grid; grid-template-columns: minmax(0, 1fr) minmax(260px, .55fr); align-items: end; gap: 70px; }
.eyebrow { color: var(--landing-meta); font-size: 12px; font-weight: 600; letter-spacing: .11em; line-height: 1.5; }
.hero-copy > .eyebrow { color: #285e9b; font-weight: 760; }
.hero-copy h1 { margin: 23px 0 28px; color: #102a4d; font-size: clamp(38px, 4.15vw, 60px); font-weight: 760; letter-spacing: -.025em; line-height: 1.22; }
.hero-copy h1 span { display: inline-block; color: transparent; background: linear-gradient(105deg, #075fe1 8%, #008fb9 46%, #4d63de 78%, #075fe1 96%); background-size: 220% 100%; background-clip: text; -webkit-background-clip: text; animation: landing-title-shimmer 7s ease-in-out infinite; }
.hero-actions { display: flex; align-items: center; gap: 26px; }
.text-link { display: inline-flex; align-items: center; justify-content: center; gap: 9px; padding: 5px 0; border: 0; color: #536179; background: transparent; cursor: pointer; font-size: 15px; text-decoration: none; }
.text-link .el-icon { transition: transform .3s var(--landing-ease); }
.text-link:hover { color: #0667f5; }
.text-link:hover .el-icon { transform: translate(2px, -1px); }
.hero-aside { padding: 0 0 5px; }
.hero-lead { margin: 0 0 22px; color: var(--landing-muted); font-size: 17px; line-height: 1.9; }
.connection-status { display: inline-flex; align-items: center; gap: 7px; color: var(--landing-meta); font-size: 13px; }
.status-dot { width: 5px; height: 5px; flex-shrink: 0; border-radius: 50%; background: #3786ef; }
.status-dot.is-pending { background: #a8b7cb; }
.status-dot.is-error { background: #d9746a; }
.hero-demo { margin-top: 48px; scroll-margin-top: 100px; }
.hero-graph-card { border: 1px solid #dae5f4; border-radius: 12px; background: var(--landing-surface); box-shadow: 0 14px 48px rgba(46, 73, 112, .04); }
.hero-graph-card-head { min-height: 54px; display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 0 24px; border-bottom: 1px solid #e0e8f4; background: var(--landing-surface); }
.demo-title { flex-shrink: 0; display: flex; align-items: center; gap: 9px; }
.demo-title > .el-icon { font-size: 18px; color: #2175e9; }
.demo-title strong { font-size: 15px; font-weight: 600; }
.demo-title > span { margin-left: 10px; color: var(--landing-meta); font-size: 12px; letter-spacing: .08em; }
.graph-live-label { min-width: 0; color: var(--landing-meta); font-size: 12px; line-height: 1.5; }
.graph-workspace { display: grid; grid-template-columns: 245px minmax(0, 1fr); }
.graph-sidebar { display: flex; flex-direction: column; gap: 0; padding: 28px 22px 20px; border-right: 1px solid #e2eaf6; background: #fff9; }
.graph-sidebar-heading { display: flex; align-items: center; justify-content: space-between; color: var(--landing-meta); font-size: 13px; }
.graph-sidebar-heading .el-icon { color: #90a4bf; }
.sidebar-count { display: grid; gap: 8px; margin: 16px 0 34px; }
.sidebar-count strong { color: #1269e6; font-size: 48px; font-weight: 760; letter-spacing: -1px; line-height: 1; font-variant-numeric: tabular-nums; text-shadow: 0 6px 18px rgba(18, 105, 230, .16); }
.sidebar-count > span { color: var(--landing-meta); font-size: 12px; }
.sidebar-caption { margin-bottom: 10px; color: var(--landing-meta); font-size: 12px; }
.hero-featured-roles { display: grid; gap: 5px; }
.hero-featured-roles button { display: flex; align-items: center; justify-content: space-between; gap: 6px; min-width: 0; padding: 12px 0; border: 0; border-bottom: 1px solid #e9eef6; color: #55657c; background: transparent; cursor: pointer; text-align: left; transition: color .25s, padding .3s; }
.hero-featured-roles button:hover { color: #0667f5; padding-left: 4px; }
.hero-featured-roles button > span { min-width: 0; }
.hero-featured-roles strong { display: block; overflow: hidden; font-size: 14px; font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
.hero-featured-roles small { display: block; margin-top: 6px; color: var(--landing-meta); font-size: 12px; }
.hero-featured-roles .el-icon { flex-shrink: 0; font-size: 15px; opacity: .6; }
.sidebar-empty { color: var(--landing-meta); font-size: 13px; }
.graph-key { display: flex; align-items: center; flex-wrap: wrap; gap: 13px; margin-top: auto; padding-top: 28px; color: var(--landing-meta); font-size: 12px; }
.graph-key span { display: flex; align-items: center; gap: 5px; }
.graph-key i { width: 6px; height: 6px; border-radius: 50%; background: #6c9ff1; }
.graph-key span:nth-child(2) i { background: #e0ebfc; border: 1px solid #8eb2eb; }
.graph-key span:last-child { width: 100%; }
.graph-main { min-width: 0; padding: 0 24px 24px; background: linear-gradient(155deg, #fafdff, #edf4ff80 65%, #f7faff); }
.graph-toolbar { min-height: 48px; display: flex; align-items: center; justify-content: space-between; gap: 16px; color: var(--landing-meta); font-size: 12px; }
.graph-toolbar > span:first-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.graph-toolbar .text-link { font-size: 12px; }
.graph-hint { color: var(--landing-meta); font-size: 12px; }
.hero-graph-stage { position: relative; min-height: 346px; overflow: hidden; }
.hero-graph { position: absolute; inset: 0; width: 100%; height: 100%; }
.hero-graph-state { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; color: #526b8f; }
.hero-graph-state strong { font-size: 15px; font-weight: 500; }
.hero-graph-state > span:not(.graph-loader) { color: var(--landing-meta); font-size: 13px; }
.graph-loader { width: 24px; height: 24px; margin-bottom: 8px; border: 1px solid #d9e7fc; border-top-color: #3c82ed; border-radius: 50%; animation: loading-turn 1s linear infinite; }
.hero-graph-footer { position: relative; max-width: 630px; margin: 0 auto; }
.hero-graph-footer :deep(.el-input__wrapper) { min-height: 43px; box-shadow: inset 0 0 0 1px #dde7f6; border-radius: 8px 0 0 8px; background: #fffc; }
.hero-graph-footer :deep(.el-input__inner) { font-size: 16px; }
.hero-graph-footer :deep(.el-input-group__append) { border-radius: 0 8px 8px 0; color: #0868f4; background: #fff; box-shadow: inset 0 1px #dde7f6, inset 0 -1px #dde7f6, inset -1px 0 #dde7f6; }
.hero-search-suggestions { display: grid; gap: 6px; max-height: 164px; overflow: auto; margin-top: 10px; }
.hero-search-suggestions button { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 9px 12px; border: 1px solid #e1eafa; border-radius: 6px; color: #3f5b80; background: #fff; cursor: pointer; text-align: left; }
.hero-search-suggestions strong { font-size: 13px; font-weight: 500; }
.hero-search-suggestions span { color: var(--landing-meta); font-size: 12px; }
.demo-caption { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-top: 14px; color: var(--landing-meta); font-size: 12px; }
.demo-caption > span:last-child { display: flex; align-items: center; gap: 8px; }
.landing-section { padding: 98px 0; scroll-margin-top: 94px; }
.scale-section { padding: 62px 0 74px; }
.scale-heading { display: flex; align-items: center; justify-content: space-between; margin-bottom: 26px; }
.scale-heading p { color: var(--landing-muted); font-size: 13px; margin: 0; }
.scale-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); padding-bottom: 45px; border-bottom: 1px solid var(--landing-line); }
.scale-item { padding: 0 22px; border-right: 1px solid var(--landing-line); }
.scale-item:first-child { padding-left: 0; }
.scale-item:last-child { border: 0; }
.scale-item strong { display: block; color: #173b6d; font-size: 36px; font-weight: 760; letter-spacing: -1px; font-variant-numeric: tabular-nums; text-shadow: 0 5px 16px rgba(28, 91, 173, .11); animation: landing-number-glow 6s ease-in-out infinite; }
.scale-item:nth-child(2) strong { color: #006d9d; animation-delay: .45s; }
.scale-item:nth-child(3) strong { color: #3158c6; animation-delay: .9s; }
.scale-item:nth-child(4) strong { color: #007b9e; animation-delay: 1.35s; }
.scale-item:nth-child(5) strong { color: #4f5fc2; animation-delay: 1.8s; }
.scale-item:nth-child(6) strong { color: #2671c8; animation-delay: 2.25s; }
.scale-item > span { display: block; margin-top: 8px; color: var(--landing-meta); font-size: 13px; }
.scale-loading { padding: 24px 0; }
.inline-state { display: flex; align-items: center; gap: 12px; min-height: 100px; color: var(--landing-meta); font-size: 15px; }
.capability-section { padding-top: 25px; }
.section-heading { display: flex; align-items: flex-end; justify-content: space-between; gap: 40px; margin-bottom: 36px; }
.section-heading h2 { margin: 16px 0 0; font-size: clamp(26px, 2.6vw, 38px); font-weight: 720; letter-spacing: -.02em; line-height: 1.35; color: #18385f; }
.section-heading > p { margin: 0; color: var(--landing-muted); font-size: 15px; line-height: 1.8; }
.capability-grid { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 18px; }
.capability-card { --capability-accent: #3b82f6; --capability-accent-soft: rgba(59, 130, 246, .13); --capability-pointer-x: 50%; --capability-pointer-y: 50%; position: relative; min-width: 0; padding: 7px; border: 1px solid var(--landing-line); border-radius: 12px; background: #fff; isolation: isolate; transition: border-color .35s ease, box-shadow .45s ease, transform .45s var(--landing-ease); }
.capability-card::before { content: ''; position: absolute; inset: 0; z-index: -1; border-radius: inherit; background: radial-gradient(260px circle at var(--capability-pointer-x) var(--capability-pointer-y), var(--capability-accent-soft), transparent 72%); opacity: 0; transition: opacity .35s ease; pointer-events: none; }
.capability-card:hover, .capability-card:focus-within, .capability-card[data-capability-active='true'] { border-color: color-mix(in srgb, var(--capability-accent) 38%, #dce5f1); box-shadow: 0 18px 42px color-mix(in srgb, var(--capability-accent) 12%, transparent), 0 3px 12px rgba(39, 74, 128, .06); transform: translateY(-3px); }
.capability-card:hover::before, .capability-card:focus-within::before, .capability-card[data-capability-active='true']::before { opacity: 1; }
.capability-card-01 { --capability-accent: #2678ea; --capability-accent-soft: rgba(38, 120, 234, .14); }
.capability-card-02 { --capability-accent: #0b9fc6; --capability-accent-soft: rgba(11, 159, 198, .13); }
.capability-card-03 { --capability-accent: #4e72e8; --capability-accent-soft: rgba(78, 114, 232, .14); }
.capability-card-04 { --capability-accent: #218fbd; --capability-accent-soft: rgba(33, 143, 189, .13); }
.capability-card-01, .capability-card-04 { grid-column: span 7; }
.capability-card-02, .capability-card-03 { grid-column: span 5; }
.capability-preview { position: relative; min-height: 212px; display: grid; place-items: center; overflow: hidden; padding: 24px 28px; border: 1px solid #e1eaf6; border-radius: 7px; background: linear-gradient(145deg, #f5f8fd, #edf4fc); }
.capability-preview::before { content: ''; position: absolute; inset: -30%; background: radial-gradient(circle at 24% 18%, color-mix(in srgb, var(--capability-accent) 12%, transparent), transparent 30%), radial-gradient(circle at 84% 90%, rgba(255,255,255,.78), transparent 35%); opacity: .8; pointer-events: none; }
.capability-preview-grid { position: absolute; inset: 0; opacity: .42; background-image: linear-gradient(rgba(88, 133, 194, .08) 1px, transparent 1px), linear-gradient(90deg, rgba(88, 133, 194, .08) 1px, transparent 1px); background-size: 28px 28px; mask-image: linear-gradient(120deg, transparent 8%, #000 42%, transparent 96%); pointer-events: none; }
.capability-preview-beam { position: absolute; top: -24%; left: -18%; width: 42%; height: 150%; opacity: 0; background: linear-gradient(90deg, transparent, color-mix(in srgb, var(--capability-accent) 22%, transparent), transparent); transform: rotate(22deg) translateX(-130%); pointer-events: none; }
.capability-card:hover .capability-preview-beam, .capability-card:focus-within .capability-preview-beam { opacity: .75; animation: capability-beam 2.8s var(--landing-ease) infinite; }
.capability-preview > :not(.capability-preview-grid):not(.capability-preview-beam) { position: relative; z-index: 1; }
.capability-card-copy { padding: 23px 20px 18px; }
.capability-card-copy .eyebrow { font-size: 12px; color: var(--landing-meta); }
.capability-card-copy h3 { margin: 10px 0 9px; font-size: 21px; font-weight: 720; letter-spacing: -.015em; color: #18385f; }
.capability-card-copy p { margin: 0; color: var(--landing-muted); font-size: 15px; line-height: 1.8; }
.capability-model { margin-top: 6px; }
.capability-card-copy .text-link { margin-top: 17px; color: #5273a1; font-size: 13px; }
.preview-list { width: min(100%, 450px); display: grid; gap: 8px; transform: translateY(6px); transition: transform .6s var(--landing-ease); }
.capability-card:hover .preview-list { transform: translateY(0); }
.preview-role { display: flex; align-items: center; gap: 10px; min-width: 0; padding: 13px 14px; border: 1px solid #e3ebf7; border-radius: 7px; color: #405775; background: rgba(255,255,255,.88); box-shadow: 0 5px 14px rgba(54, 93, 148, .04); font-size: 14px; transition: border-color .3s ease, box-shadow .3s ease, transform .3s var(--landing-ease); }
.preview-role > .el-icon { color: var(--capability-accent); font-size: 16px; opacity: .72; }
.capability-card:hover .preview-role:nth-child(1) { transform: translateX(3px); transition-delay: 40ms; }
.capability-card:hover .preview-role:nth-child(2) { transform: translateX(6px); transition-delay: 90ms; }
.capability-card:hover .preview-role:nth-child(3) { transform: translateX(9px); transition-delay: 140ms; }
.preview-role > span { flex: 1; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.preview-role small { color: var(--landing-meta); font-size: 12px; }
.preview-list > p { color: var(--landing-meta); font-size: 15px; }
.preview-document { width: min(100%, 300px); padding: 22px 23px; border: 1px solid #dfe9f7; border-radius: 8px; background: rgba(255,255,255,.92); box-shadow: 0 10px 24px rgba(54, 93, 148, .07); transform: rotate(-2deg); transition: transform .55s var(--landing-ease), box-shadow .4s ease; }
.capability-card:hover .preview-document { transform: rotate(0deg) translateY(-5px); box-shadow: 0 15px 30px rgba(54, 93, 148, .12); }
.preview-document > div { display: flex; align-items: center; gap: 7px; color: var(--landing-meta); font-size: 12px; }
.preview-document > div .el-icon:last-child { margin-left: auto; }
.preview-document > strong { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; margin-top: 20px; font-size: 15px; font-weight: 500; line-height: 1.7; color: var(--landing-muted); }
.preview-document p { margin: 13px 0 0; color: var(--landing-meta); font-size: 12px; }
.preview-diagnosis { width: 100%; max-width: 340px; display: flex; align-items: center; justify-content: center; }
.diagnosis-file { display: grid; justify-items: center; gap: 10px; flex-shrink: 0; width: 85px; height: 105px; align-content: center; border: 1px solid #dce6f5; border-radius: 8px; color: var(--landing-meta); background: rgba(255,255,255,.9); box-shadow: 0 8px 20px rgba(54, 93, 148, .06); font-size: 12px; transition: transform .45s var(--landing-ease), box-shadow .4s ease; }
.diagnosis-file > .el-icon { font-size: 24px; color: var(--capability-accent); }
.capability-card:hover .diagnosis-file { transform: translateY(-4px) rotate(-2deg); box-shadow: 0 13px 25px rgba(54, 93, 148, .1); }
.preview-connector { position: relative; width: 30px; height: 1px; flex-shrink: 0; background: #cbdcf4; }
.preview-connector::after { content: ''; position: absolute; top: -2px; left: 0; width: 5px; height: 5px; border-radius: 50%; background: var(--capability-accent); opacity: 0; }
.capability-card:hover .preview-connector::after { opacity: .85; animation: capability-flow 1.5s ease-in-out infinite; }
.diagnosis-skills { display: grid; gap: 9px; }
.diagnosis-skills > span { display: flex; justify-content: space-between; gap: 14px; padding: 9px 12px; border: 1px solid #e4ebf6; border-radius: 5px; color: var(--landing-meta); background: rgba(255,255,255,.9); font-size: 12px; transition: transform .35s var(--landing-ease), border-color .3s ease; }
.diagnosis-skills > span:last-child { color: var(--capability-accent); border-color: color-mix(in srgb, var(--capability-accent) 22%, #d5e4fb); background: color-mix(in srgb, var(--capability-accent) 8%, #fff); }
.capability-card:hover .diagnosis-skills > span:nth-child(1) { transform: translateX(4px); transition-delay: 80ms; }
.capability-card:hover .diagnosis-skills > span:nth-child(2) { transform: translateX(8px); transition-delay: 140ms; }
.capability-card:hover .diagnosis-skills > span:nth-child(3) { transform: translateX(12px); transition-delay: 200ms; }
.preview-path { display: flex; align-items: center; width: 100%; max-width: 430px; }
.preview-path > div { display: grid; justify-items: center; gap: 16px; flex-shrink: 0; }
.preview-path > div > span { display: grid; place-items: center; width: 45px; height: 45px; border: 1px solid #d7e3f5; border-radius: 10px; color: var(--landing-meta); background: rgba(255,255,255,.9); box-shadow: 0 6px 14px rgba(54, 93, 148, .04); font-size: 15px; transition: transform .4s var(--landing-ease), box-shadow .4s ease, background .3s ease; }
.preview-path > div:last-child > span { border-color: var(--capability-accent); color: #fff; background: var(--capability-accent); box-shadow: 0 7px 18px color-mix(in srgb, var(--capability-accent) 28%, transparent); }
.capability-card:hover .preview-path > div:nth-of-type(1) > span { transform: translateY(-4px); transition-delay: 50ms; }
.capability-card:hover .preview-path > div:nth-of-type(2) > span { transform: translateY(-7px); transition-delay: 130ms; }
.capability-card:hover .preview-path > div:nth-of-type(3) > span { transform: translateY(-4px); transition-delay: 210ms; }
.preview-path strong { color: var(--landing-meta); font-size: 13px; font-weight: 400; }
.preview-path > i { flex: 1; height: 1px; margin: -30px 12px 0; background: #d4e0f2; }
.evidence-section { border-top: 1px solid var(--landing-line); padding-top: 112px; padding-bottom: 112px; }
.evidence-inner { display: grid; grid-template-columns: minmax(0, .85fr) minmax(0, 1.15fr); align-items: center; gap: 105px; }
.evidence-copy h2 { margin: 18px 0; font-size: clamp(32px, 3vw, 44px); line-height: 1.35; font-weight: 720; letter-spacing: -.02em; color: #18385f; }
.evidence-copy > p { margin: 0; color: var(--landing-muted); font-size: 15px; line-height: 1.9; }
.evidence-tabs { position: relative; display: grid; margin: 28px 0 20px; padding: 0; }
.evidence-tab-highlight { position: absolute; top: 0; left: 0; width: 100%; height: 64px; border: 1px solid #e3ecfa; border-radius: 7px; background: #f4f8ff; transition: transform .55s cubic-bezier(.16,1,.3,1); pointer-events: none; }
.evidence-tabs > button { position: relative; z-index: 1; width: 100%; height: 68px; display: flex; align-items: center; gap: 16px; padding: 0 16px; border: 0; color: var(--landing-meta); background: transparent; cursor: pointer; text-align: left; transition: color .3s; }
.evidence-tabs > button > span:first-child { font-size: 12px; }
.evidence-tabs > button > span:nth-child(2) { flex: 1; min-width: 0; }
.evidence-tabs strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 15px; font-weight: 500; }
.evidence-tabs small { display: block; margin-top: 5px; font-size: 12px; color: var(--landing-meta); }
.evidence-tabs > button.active { color: #366db4; }
.evidence-tabs > button .el-icon { opacity: 0; transform: translateX(-5px); transition: opacity .3s, transform .3s; }
.evidence-tabs > button.active .el-icon { opacity: 1; transform: translateX(0); }
.evidence-copy > .text-link { color: #5377a9; font-size: 13px; }
.evidence-console { overflow: hidden; min-width: 0; border: 1px solid #e0e8f4; border-radius: 10px; background: #fff; box-shadow: 0 20px 60px #294e8206; }
.evidence-console-head, .evidence-console-foot { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 15px; padding: 18px 24px; color: var(--landing-meta); font-size: 12px; }
.evidence-console-head { border-bottom: 1px solid #edf1f7; background: #fafcff; }
.evidence-console-head > span:first-child { display: flex; align-items: center; gap: 7px; color: var(--landing-meta); font-size: 13px; }
.evidence-console-foot { border-top: 1px solid #edf1f7; padding-top: 16px; padding-bottom: 16px; }
.evidence-detail { min-height: 335px; padding: 34px 34px 24px; outline-offset: -3px; }
.evidence-detail-meta { display: flex; align-items: center; justify-content: space-between; gap: 16px; color: var(--landing-meta); font-size: 12px; }
.evidence-detail-meta > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.evidence-detail-meta > time { flex-shrink: 0; }
.evidence-detail h3 { margin: 24px 0 20px; font-size: 21px; line-height: 1.7; font-weight: 680; color: #254a78; }
.evidence-detail blockquote { margin: 0; padding: 0 0 0 17px; border-left: 2px solid #c7dbf9; color: var(--landing-muted); font-size: 15px; line-height: 1.9; }
.evidence-detail-confidence { display: flex; align-items: center; justify-content: space-between; margin-top: 28px; padding-top: 17px; border-top: 1px solid #edf2f8; color: var(--landing-meta); font-size: 12px; }
.evidence-detail-confidence strong { color: #1466d2; font-size: 25px; font-weight: 760; font-variant-numeric: tabular-nums; text-shadow: 0 4px 13px rgba(20, 102, 210, .15); }
.evidence-detail-confidence small { margin-left: 2px; font-size: 13px; }
.evidence-stream-state { min-height: 335px; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 12px; padding: 32px; color: var(--landing-meta); font-size: 15px; }
.landing-cta { padding: 85px 24px 92px; text-align: center; border-top: 1px solid var(--landing-line); }
.landing-cta h2 { margin: 21px 0 14px; font-size: clamp(27px, 3vw, 42px); font-weight: 500; letter-spacing: -.025em; }
.landing-cta p { margin: 0 0 28px; color: var(--landing-muted); font-size: 15px; }
.landing-footer { min-height: 110px; display: flex; align-items: center; justify-content: space-between; gap: 20px; border-top: 1px solid var(--landing-line); color: var(--landing-meta); font-size: 12px; }
.landing-footer > strong { font-size: 16px; font-weight: 600; color: #526581; }
.landing-footer > strong > span { margin-left: 13px; font-size: 12px; font-weight: 400; color: var(--landing-meta); }
.landing-footer .text-link { font-size: 12px; color: var(--landing-meta); }
.surface-enter-active { transition: opacity .4s var(--landing-ease), transform .4s var(--landing-ease); }
.surface-leave-active { transition: opacity .18s ease, transform .18s ease; }
.surface-enter-from { opacity: 0; transform: translateY(12px); }
.surface-leave-to { opacity: 0; transform: translateY(-8px); }
.evidence-detail-enter-active { transition: opacity .35s var(--landing-ease), transform .35s var(--landing-ease); }
.evidence-detail-leave-active { transition: opacity .14s ease, transform .14s ease; }
.evidence-detail-enter-from { opacity: 0; transform: translateX(12px); }
.evidence-detail-leave-to { opacity: 0; transform: translateX(-8px); }
@keyframes loading-turn { to { transform: rotate(360deg); } }
@keyframes capability-beam { 0% { transform: rotate(22deg) translateX(-130%); } 100% { transform: rotate(22deg) translateX(390%); } }
@keyframes capability-flow { 0% { transform: translateX(0); } 100% { transform: translateX(25px); } }
@keyframes landing-title-shimmer { 0%, 100% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } }
@keyframes landing-number-glow { 0%, 100% { filter: brightness(1); transform: translateY(0); } 50% { filter: brightness(1.08); transform: translateY(-1px); } }

/* Authentication shares the same typography and restrained blue/white surfaces. */
.is-auth-page .landing-nav { position: absolute; width: min(1040px, calc(100% - 48px)); background: transparent; border-color: transparent; box-shadow: none; }
.auth-shell { width: min(1040px, calc(100% - 48px)); min-height: 100svh; margin: 0 auto; padding: 110px 0 54px; display: grid; grid-template-columns: minmax(0, 460px); justify-content: center; align-items: center; }
.auth-card-wrap { width: 100%; padding: 42px 48px 38px; border: 1px solid #e3e9f2; border-radius: 10px; background: #fff; }
.auth-card { width: 100%; }
.auth-card-heading h2 { margin: 0 0 9px; font-size: 29px; font-weight: 720; letter-spacing: -.02em; color: #18385f; }
.auth-card-heading p { margin: 0; color: var(--landing-muted); font-size: 15px; line-height: 1.8; }
.auth-type-switch { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px; margin: 26px 0 24px; padding: 4px; border: 1px solid #e6ecf5; border-radius: 7px; background: #f6f8fc; }
.auth-type-switch button { min-height: 40px; display: inline-flex; align-items: center; justify-content: center; gap: 7px; border: 0; border-radius: 4px; color: var(--landing-meta); background: transparent; cursor: pointer; font-size: 15px; transition: color .25s, background .25s; }
.auth-type-switch button.active { color: #0667f5; background: #fff; box-shadow: 0 1px 4px #263d5c08; }
.auth-error { margin: 20px 0 8px; }
.auth-form { margin-top: 24px; }
.auth-form :deep(.el-form-item) { margin-bottom: 21px; }
.auth-form :deep(.el-form-item__label) { padding-bottom: 7px; color: #64748b; font-size: 15px; font-weight: 500; }
.auth-form :deep(.el-input__inner) { font-size: 16px; color: #273c57; }
.auth-form :deep(.el-checkbox__label) { white-space: normal; line-height: 1.7; font-size: 13px; }
.auth-form :deep(.el-input__wrapper) { min-height: 45px; border-radius: 6px; box-shadow: 0 0 0 1px #dfe6f1 inset; transition: box-shadow .2s; }
.auth-form :deep(.el-input__wrapper.is-focus) { box-shadow: 0 0 0 1px #5796ef inset, 0 0 0 3px #0667f50a; }
.auth-form-options { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin: -2px 0 20px; }
.auth-form-options :deep(.el-checkbox__label) { font-size: 13px; color: var(--landing-muted); }
.auth-form-options button, .auth-card-footer button, .auth-form .el-checkbox button { padding: 0; border: 0; color: #437dc9; background: transparent; cursor: pointer; font-size: 13px; }
.auth-submit { width: 100%; min-height: 48px; font-size: 16px; }
.auth-password-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.auth-card-footer { display: flex; align-items: center; justify-content: center; gap: 7px; margin-top: 24px; padding-top: 21px; border-top: 1px solid #edf1f6; color: var(--landing-meta); font-size: 13px; text-align: center; }

@media (min-width: 1700px) { .landing-hero { padding-top: 165px; } .hero-intro { gap: 150px; } .hero-graph-stage { min-height: 420px; } }
@media (max-width: 1000px) {
  .landing-nav { width: calc(100% - 40px); }
  .landing-hero, .landing-section, .landing-footer { width: calc(100% - 56px); }
  .hero-intro { gap: 35px; grid-template-columns: minmax(0, 1fr) minmax(240px, .65fr); }
  .hero-copy h1 { font-size: 46px; }
  .hero-lead { font-size: 16px; }
  .graph-workspace { grid-template-columns: 205px minmax(0, 1fr); }
  .graph-sidebar { padding-left: 17px; padding-right: 17px; }
  .graph-main { padding-left: 12px; padding-right: 12px; }
  .graph-hint { display: none; }
  .evidence-inner { gap: 46px; }
  .capability-preview { padding: 24px 18px; }
  .preview-role small { display: none; }
  .evidence-detail { padding: 25px; }
}
@media (max-width: 760px) {
  .landing-nav { top: 10px; gap: 14px; min-height: 54px; }
  .landing-brand strong { font-size: 18px; }
  .landing-brand-mark { --brand-emblem-size: 29px; }
  .landing-links { gap: 0; padding-left: 8px; }
  .landing-links a { padding: 7px 8px; font-size: 13px; }
  .landing-links a:first-child { display: none; }
  .landing-login-button { min-width: 90px; padding: 0 13px; font-size: 15px; }
  .landing-hero { padding-top: 115px; }
  .hero-intro { grid-template-columns: minmax(0, 1fr); gap: 25px; }
  .hero-copy h1 { margin-top: 18px; font-size: 47px; }
  .hero-aside { display: flex; align-items: flex-end; justify-content: space-between; gap: 20px; }
  .hero-lead { margin: 0; }
  .connection-status { font-size: 12px; }
  .hero-demo { margin-top: 32px; }
  .hero-graph-card-head { padding: 0 15px; }
  .graph-live-label { max-width: 180px; text-align: right; font-size: 12px; line-height: 1.7; }
  .demo-title > span { display: none; }
  .graph-workspace { grid-template-columns: minmax(0, 1fr); }
  .graph-sidebar { display: none; }
  .hero-graph-stage { min-height: 340px; }
  .graph-main { padding: 0 16px 20px; }
  .graph-toolbar { min-height: 40px; }
  .scale-section { padding: 46px 0 54px; }
  .scale-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); row-gap: 26px; padding-bottom: 35px; }
  .scale-item:nth-child(3) { border: 0; }
  .scale-item:nth-child(4) { padding-left: 0; }
  .scale-item strong { font-size: 32px; }
  .scale-item > span { font-size: 12px; }
  .scale-heading p { font-size: 12px; }
  .section-heading { gap: 20px; }
  .section-heading > p { max-width: 230px; font-size: 14px; }
  .section-heading h2 { font-size: 29px; }
  .capability-card-01, .capability-card-02, .capability-card-03, .capability-card-04 { grid-column: span 6; }
  .capability-preview { min-height: 190px; padding: 16px; }
  .capability-card-copy { padding: 18px 12px 14px; }
  .capability-card-copy h3 { font-size: 20px; }
  .capability-card-copy p { font-size: 15px; }
  .preview-role { padding: 12px 9px; font-size: 12px; }
  .preview-document { padding: 18px; }
  .preview-diagnosis { transform: none; }
  .diagnosis-file { width: 68px; height: 98px; }
  .preview-connector { width: 13px; }
  .diagnosis-skills > span { padding: 8px; gap: 8px; font-size: 12px; }
  .preview-path > div > span { width: 34px; height: 34px; font-size: 12px; }
  .preview-path strong { font-size: 12px; }
  .preview-path > i { margin-left: 6px; margin-right: 6px; }
  .landing-section { padding-top: 60px; padding-bottom: 60px; }
  .capability-section { padding-top: 15px; }
  .evidence-inner { grid-template-columns: minmax(0, 1fr); gap: 28px; }
  .evidence-copy h2 br { display: none; }
  .evidence-copy h2 { font-size: 33px; }
  .evidence-tabs { margin: 22px 0 14px; }
  .evidence-detail { min-height: 295px; }
  .landing-footer > strong > span { display: none; }
}
@media (max-width: 480px) {
  .landing-nav { width: calc(100% - 28px); padding-right: 0; gap: 8px; }
  .is-scrolled .landing-nav { width: calc(100% - 20px); padding: 0 9px; }
  .landing-links { display: none; }
  .landing-hero, .landing-section, .landing-footer { width: calc(100% - 36px); }
  .landing-hero { padding-top: 108px; }
  .hero-copy > .eyebrow { font-size: 12px; }
  .hero-copy h1 { font-size: clamp(34px, 10vw, 44px); }
  .hero-actions { gap: 22px; }
  .hero-actions > .text-link { font-size: 13px; }
  .hero-actions :deep(.el-button--large) { height: 42px; padding: 0 18px; font-size: 15px; }
  .hero-aside { display: block; }
  .hero-lead { font-size: 16px; line-height: 1.8; }
  .connection-status { margin-top: 13px; }
  .hero-demo { margin-top: 25px; }
  .hero-graph-card-head { gap: 10px; min-height: 48px; padding: 0 11px; }
  .demo-title { gap: 6px; }
  .demo-title strong { font-size: 12px; }
  .demo-title > .el-icon { font-size: 16px; }
  .graph-live-label { max-width: 147px; font-size: 11px; }
  .graph-main { padding: 0 10px 14px; }
  .hero-graph-stage { min-height: 235px; }
  .hero-graph-footer :deep(.el-input__wrapper) { padding: 1px 9px; min-height: 38px; }
  .hero-graph-footer :deep(.el-input__inner) { font-size: 14px; }
  .hero-graph-footer :deep(.el-input-group__append) { padding: 0 12px; }
  .hero-graph-footer :deep(.el-input-group__append .el-button) { font-size: 14px; }
  .hero-search-suggestions button { display: grid; }
  .demo-caption { margin-top: 10px; font-size: 12px; line-height: 1.7; }
  .demo-caption > span:last-child { display: none; }
  .scale-section { padding-top: 36px; padding-bottom: 32px; }
  .scale-heading { display: block; margin-bottom: 24px; }
  .scale-heading .eyebrow { font-size: 12px; }
  .scale-heading p { margin-top: 9px; }
  .scale-item { padding: 0 14px; }
  .scale-item strong { font-size: 29px; }
  .section-heading { display: block; margin-bottom: 25px; }
  .section-heading h2 { margin-top: 12px; font-size: 26px; }
  .section-heading > p { max-width: none; margin-top: 16px; font-size: 15px; }
  .section-heading > p br { display: none; }
  .capability-grid { grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .capability-card-01, .capability-card-02, .capability-card-03, .capability-card-04 { grid-column: auto; }
  .capability-preview { min-height: 200px; padding: 23px; }
  .capability-card-copy { padding: 20px 16px 17px; }
  .capability-card-copy h3 { font-size: 20px; }
  .preview-role { font-size: 14px; }
  .preview-role small { display: block; font-size: 12px; }
  .preview-document { max-width: 250px; }
  .preview-diagnosis { transform: none; max-width: 280px; }
  .diagnosis-file { width: 72px; height: 105px; }
  .preview-connector { width: 18px; }
  .diagnosis-skills > span { padding: 9px 8px; gap: 8px; font-size: 13px; }
  .preview-path > div > span { width: 42px; height: 42px; }
  .preview-path strong { font-size: 12px; }
  .evidence-section { padding-top: 58px; }
  .evidence-console-head, .evidence-console-foot { padding-left: 17px; padding-right: 17px; font-size: 12px; }
  .evidence-detail { padding: 25px 20px; }
  .evidence-detail h3 { font-size: 16px; }
  .evidence-detail blockquote { font-size: 15px; }
  .evidence-detail-meta { gap: 8px; font-size: 12px; }
  .landing-cta { padding-left: 0; padding-right: 0; }
  .landing-cta h2 { font-size: 26px; }
  .landing-footer { flex-wrap: wrap; gap: 14px; padding: 26px 0; }
  .landing-footer > span { display: none; }
  .auth-shell { width: calc(100% - 32px); padding-top: 96px; padding-bottom: 32px; }
  .auth-card-wrap { padding: 30px 23px 26px; }
  .is-auth-page .landing-nav { width: calc(100% - 32px); }
  .auth-password-grid { grid-template-columns: minmax(0, 1fr); gap: 0; }
  .auth-card-footer { flex-wrap: wrap; line-height: 1.7; }
}
@media (prefers-reduced-motion: reduce) {
  .landing-page *, .landing-page *::before, .landing-page *::after { animation: none !important; transition: none !important; }
  .surface-enter-from, .surface-leave-to, .evidence-detail-enter-from, .evidence-detail-leave-to { opacity: 1; transform: none; }
  .preview-list, .preview-document { transform: none; }
}
</style>
