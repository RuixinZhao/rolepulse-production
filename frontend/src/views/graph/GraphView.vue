<script setup lang="ts">
import { taskProgressLabel } from '@/utils/modelBrand'
import { useBackgroundTask, useTaskSubmission } from '@/composables/useBackgroundTask'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute } from 'vue-router'
import DataState from '@/components/DataState.vue'
import GraphSkillWeights from '../skill-weights/GraphSkillWeights.vue'
import ClassicGraphView from '@/components/graph/ClassicGraphView.vue'
import { useBackgroundTaskStore, taskIsActive } from '@/stores/backgroundTasks'
import {
  createKnowledgeGraphSyncTask,
  deleteKnowledgeGraphNode,
  getKnowledgeGraph,
  getKnowledgeGraphPanorama,
  getSkillTimeline,
  type SkillTimeline,
  listKnowledgeGraphs,
  listKnowledgeGraphVersions,
  rollbackKnowledgeGraph,
  searchKnowledgeGraph,
  updateKnowledgeGraphNode,
} from '@/api/graph'
import { useAsync } from '@/composables/useAsync'
import { useAppStore } from '@/stores/app'
import type {
  JobKnowledgeGraph,
  KnowledgeGraphMutationResult,
  KnowledgeGraphNodeUpdate,
  KnowledgeGraphSummary,
  KnowledgeGraphSearchMatch,
  ResponsibilityNode,
  SkillCategory,
} from '@/types/knowledgeGraph'
import type { NebulaTheme } from '@/components/graph/nebulaLayout'
import {
  aggregateKnowledgeGraphs,
  filterUnifiedKnowledgeGraph,
  getUnifiedHighlightScope,
  omitResponsibilitiesFromGraph,
  projectIndexedKnowledgeGraph,
  projectKnowledgeGraphCatalog,
  projectClassicOverviewGraph,
  type UnifiedEdgeKind,
  type UnifiedKnowledgeGraphNode,
  type UnifiedNodeKind,
} from './unifiedKnowledgeGraph'

const Nebula3DGraph = defineAsyncComponent(() => import('@/components/graph/Nebula3DGraph.vue'))

type RelationKind = Extract<UnifiedEdgeKind, 'requirement' | 'prerequisite' | 'related_role'>
type SearchEntityKind = Extract<UnifiedNodeKind, 'role' | 'responsibility' | 'skill'>
type GraphViewMode = 'nebula' | 'classic'

interface NodeEditForm {
  name: string
  definition: string
  description: string
  aliasesText: string
  category: SkillCategory
  experienceYearsMin: number | null
  experienceYearsMax: number | null
  educationMin: JobKnowledgeGraph['role']['education_min']
  industriesText: string
}

interface GraphCanvasHandle {
  fitView: () => Promise<void> | void
  applySelectionHighlight: (nodeId?: string) => Promise<void> | void
}

interface GraphSearchOption {
  value: string
  label: string
  kind: SearchEntityKind
  graphId?: string
  graphIds: string[]
  meta: string
  keywords: string
}

const CATALOG_PAGE_SIZE = 12

const route = useRoute()
const appStore = useAppStore()
const graphCatalog = ref<KnowledgeGraphSummary[]>([])
const graphCache = ref<Record<string, JobKnowledgeGraph>>({})
const panoramaGraph = ref(projectKnowledgeGraphCatalog([]))
const allPanoramaGraph = ref(projectKnowledgeGraphCatalog([]))
const searchedGraph = ref<ReturnType<typeof projectIndexedKnowledgeGraph> | null>(null)
const searchedDetailGraph = ref<ReturnType<typeof projectIndexedKnowledgeGraph> | null>(null)
const searchMatches = ref<KnowledgeGraphSearchMatch[]>([])
const searchLoading = ref(false)
const catalogPage = ref(1)
const selectedGraphId = ref('')
const selectedNodeId = ref('')
const searchSelection = ref('')
const searchQuery = ref('')
const selectedNode = ref<UnifiedKnowledgeGraphNode | null>(null)
const background = useBackgroundTaskStore()
const submitTask = useTaskSubmission()
const syncTask = useBackgroundTask('graph')
const syncing = computed(() => Boolean(background.submitting.graph) || Boolean(syncTask.value && taskIsActive(syncTask.value.status)))
const detailLoading = ref(false)
const detailError = ref('')
const skillTimeline = ref<SkillTimeline | null>(null)
const skillTimelineLoading = ref(false)
const skillTimelineError = ref('')
let skillTimelineRequestVersion = 0
const showAllLabels = ref(false)
const showEvidence = ref(false)
const graphViewMode = ref<GraphViewMode>('nebula')
const nebulaTheme = ref<NebulaTheme>(
  window.localStorage.getItem('jobgraph-nebula-theme') === 'light' ? 'light' : 'dark',
)
const mutationGraphId = ref('')
const nodeEditorVisible = ref(false)
const mutationLoading = ref(false)
const editingNodeId = ref('')
const editingNodeKind = ref<SearchEntityKind>('role')
const nodeEditForm = ref<NodeEditForm>({
  name: '',
  definition: '',
  description: '',
  aliasesText: '',
  category: 'tool',
  experienceYearsMin: null,
  experienceYearsMax: null,
  educationMin: null,
  industriesText: '',
})
const graphVersions = ref<KnowledgeGraphSummary[]>([])
const rollbackTargetGraphId = ref('')
const versionHistoryLoading = ref(false)
const rollbackLoading = ref(false)
const coreRelationKinds: RelationKind[] = [
  'requirement',
  'related_role',
]
const activeRelationKinds = ref<RelationKind[]>([...coreRelationKinds])
const graphCanvas = ref<GraphCanvasHandle | null>(null)
const { status, errorText, run } = useAsync()
const viewportHeight = ref(window.innerHeight)
let detailRequestVersion = 0
let searchRequestVersion = 0
let focusRequestVersion = 0
let versionHistoryRequestVersion = 0
let searchTimer: number | undefined

const canSynchronizeGraphs = computed(() => (
  appStore.activeRole === 'admin'
))
const canManageGraphNodes = computed(() => appStore.activeRole === 'admin')

const relationOptions: Array<{ value: RelationKind; label: string; color: string }> = [
  { value: 'requirement', label: '岗位要求', color: '#16c784' },
  { value: 'prerequisite', label: '技能前置', color: '#f59e0b' },
  { value: 'related_role', label: '相邻岗位', color: '#22d3ee' },
]

const nodeOptions: Array<{ kind: UnifiedNodeKind; label: string; color: string }> = [
  { kind: 'role', label: '岗位', color: '#16c784' },
  { kind: 'responsibility', label: '岗位职责', color: '#9b6cff' },
  { kind: 'skill', label: '专业技能', color: '#35bdf2' },
]

const skillCategoryLabels: Record<SkillCategory, string> = {
  programming_language: '编程语言',
  framework: '框架',
  tool: '工具',
  foundation: '基础知识',
  domain: '领域知识',
  soft_skill: '软技能',
}

const educationLabels = {
  none: '不限学历',
  associate: '大专',
  bachelor: '本科',
  master: '硕士',
  phd: '博士',
} as const

const nodeKindLabels: Record<UnifiedNodeKind, string> = {
  role: '岗位',
  responsibility: '职责',
  skill: '技能',
  evidence: '证据',
}

const catalogPageItems = computed(() => {
  const start = (catalogPage.value - 1) * CATALOG_PAGE_SIZE
  return graphCatalog.value.slice(start, start + CATALOG_PAGE_SIZE)
})

const selectedSummary = computed(() => graphCatalog.value.find(
  (item) => item.graph_id === selectedGraphId.value,
) ?? null)

const selectedGraph = computed(() => graphCache.value[selectedGraphId.value] ?? null)
const trendFocus = ref<{graphId: string; skillId: string; name: string} | null>(null)
const trendArea = ref<HTMLElement>()
const weightRoles = computed(() => {
  if (selectedNode.value?.kind === 'skill' && !trendFocus.value) {
    const ids = new Set(selectedNode.value.graphIds)
    const items = graphCatalog.value.filter(item => ids.has(item.graph_id))
    return Array.from(new Map(items.map(item => [item.role_id, item])).values())
  }
  return selectedSummary.value ? [selectedSummary.value] : []
})
const trendName = computed(() => trendFocus.value?.name || (selectedNode.value?.kind === 'skill' ? selectedNode.value.label : ''))
function showRoleSkill(skillId: string) {
  const graph = selectedGraph.value
  const skill = graph?.skills.find(item => item.id === skillId)
  if (!graph || !skill) return
  trendFocus.value = {graphId: graph.graph_id, skillId, name: skill.name}
  void nextTick(() => trendArea.value?.scrollIntoView?.({block: 'nearest'}))
}
watch([selectedNodeId, selectedGraphId], () => {trendFocus.value = null})
const rollbackVersionOptions = computed(() => graphVersions.value.filter(
  (item) => item.graph_id !== selectedGraphId.value,
))
const classicOverviewGraph = computed(() => projectClassicOverviewGraph(panoramaGraph.value))

const unifiedGraph = computed(() => (
  searchedDetailGraph.value ?? searchedGraph.value ?? classicOverviewGraph.value
))
const visibleGraph = computed(() => searchedGraph.value ?? filterUnifiedKnowledgeGraph(
  unifiedGraph.value,
  new Set<UnifiedEdgeKind>(activeRelationKinds.value),
  showEvidence.value,
))
const displayedGraph = computed(() => (
  graphViewMode.value === 'nebula' ? allPanoramaGraph.value : visibleGraph.value
))
const canvasSelectedNodeId = computed(() => {
  if (displayedGraph.value.nodes.some((node) => node.id === selectedNodeId.value)) {
    return selectedNodeId.value
  }
  if (selectedNode.value?.kind !== 'responsibility') return ''
  for (const graphId of selectedNode.value.graphIds) {
    const roleNodeId = displayedGraph.value.roleNodeIdByGraphId[graphId]
    if (roleNodeId) return roleNodeId
  }
  return ''
})

const searchOptions = computed<GraphSearchOption[]>(() => {
  const kindOrder: Record<SearchEntityKind, number> = {
    role: 0,
    responsibility: 1,
    skill: 2,
  }

  const roleOptions = graphCatalog.value.map((item): GraphSearchOption => ({
    value: `role:${encodeURIComponent(item.graph_id)}`,
    label: item.role_name,
    kind: 'role',
    graphId: item.graph_id,
    graphIds: [item.graph_id],
    meta: `${item.status === 'published' ? '已发布' : '草稿'} · ${item.skill_count} 项技能`,
    keywords: item.role_name.toLocaleLowerCase('zh-CN'),
  }))
  const indexedOptions = searchMatches.value.map((item): GraphSearchOption => ({
    value: item.node_id,
    label: item.label,
    kind: item.kind,
    graphId: item.kind === 'role' ? item.graph_ids[0] : undefined,
    graphIds: [...item.graph_ids],
    meta: item.meta,
    keywords: item.label.toLocaleLowerCase('zh-CN'),
  }))
  const options = new Map<string, GraphSearchOption>()
  ;[...roleOptions, ...indexedOptions].forEach((item) => options.set(item.value, item))
  return [...options.values()].sort((left, right) => (
    kindOrder[left.kind] - kindOrder[right.kind]
    || left.label.localeCompare(right.label, 'zh-CN')
  ))
})

const searchGroups = computed(() => {
  const query = searchQuery.value.trim().toLocaleLowerCase('zh-CN')
  const filtered = query
    ? searchOptions.value.filter((item) => item.keywords.includes(query))
    : searchOptions.value
  const groups: Array<{ kind: SearchEntityKind; label: string }> = [
    { kind: 'role', label: '岗位' },
    { kind: 'responsibility', label: '职责' },
    { kind: 'skill', label: '技能' },
  ]
  return groups.map((group) => ({
    ...group,
    options: filtered.filter((item) => item.kind === group.kind),
  })).filter((group) => group.options.length > 0)
})

const selectedHighlightScope = computed(() => (
  selectedNodeId.value
    ? getUnifiedHighlightScope(unifiedGraph.value, selectedNodeId.value)
    : null
))

const selectedRelatedNodes = computed(() => {
  const scope = selectedHighlightScope.value
  if (!scope) return []
  return unifiedGraph.value.nodes.filter((node) => scope.nodeIds.has(node.id))
})

const selectedRelatedResponsibilities = computed(() => selectedRelatedNodes.value.filter(
  (node) => node.kind === 'responsibility' && node.id !== selectedNodeId.value,
))

const selectedGraphResponsibilities = computed(() => {
  const graph = selectedGraph.value
  if (!graph) return []
  const skillById = new Map(graph.skills.map(skill => [skill.id, skill]))
  return graph.responsibilities.map(responsibility => ({
    ...responsibility,
    skills: graph.responsibility_skills
      .filter(relation => relation.responsibility_id === responsibility.id)
      .flatMap(relation => skillById.get(relation.skill_id) ?? []),
  }))
})

const selectedSkillResponsibilities = computed(() => selectedRelatedResponsibilities.value.flatMap(
  (node) => {
    const responsibility = node.records.find(
      (record): record is ResponsibilityNode => 'description' in record,
    )
    const description = responsibility?.description
      ?? (typeof node.properties?.description === 'string'
        ? node.properties.description
        : '')
    const roleNames = graphCatalog.value
      .filter((item) => node.graphIds.includes(item.graph_id))
      .map((item) => item.role_name)
    return [{
      id: node.id,
      name: responsibility?.name ?? node.label,
      description,
      roleNames,
    }]
  },
))

const aggregateCounts = computed(() => [
  { label: '岗位总数', value: graphCatalog.value.length },
  { label: '当前页岗位', value: catalogPageItems.value.length },
  {
    label: '已发布',
    value: graphCatalog.value.filter((item) => item.status === 'published').length,
  },
  {
    label: '草稿',
    value: graphCatalog.value.filter((item) => item.status === 'draft').length,
  },
])

const graphCounts = computed(() => {
  const graph = selectedGraph.value
  if (!graph) return aggregateCounts.value
  return [
    { label: '职责', value: graph.responsibilities.length },
    { label: '技能', value: graph.skills.length },
    { label: '岗位要求', value: graph.requirements.length },
    { label: '证据', value: graph.evidences.length },
  ]
})

const skillStats = computed(() => {
  const counts = new Map<SkillCategory, number>()
  selectedGraph.value?.skills.forEach((skill) => {
    counts.set(skill.category, (counts.get(skill.category) ?? 0) + 1)
  })
  return Array.from(counts, ([category, count]) => ({
    category,
    label: skillCategoryLabels[category],
    count,
  }))
})

const experienceLabel = computed(() => {
  const role = selectedGraph.value?.role
  if (!role) return '不限'
  const minimum = role.experience_years_min
  const maximum = role.experience_years_max
  if (minimum === null && maximum === null) return '不限'
  if (minimum !== null && maximum !== null) return `${minimum}–${maximum} 年`
  if (minimum !== null) return `${minimum} 年以上`
  return `${maximum} 年以内`
})

const selectedNodeRoles = computed(() => {
  const graphIds = new Set(
    selectedRelatedNodes.value
      .filter((node) => node.kind === 'role' && !node.external)
      .flatMap((node) => node.graphIds),
  )
  return graphCatalog.value.filter((item) => graphIds.has(item.graph_id))
})

const mutationGraphOptions = computed(() => {
  if (!selectedNode.value || selectedNode.value.kind === 'evidence') return []
  const graphIds = new Set(selectedNode.value.graphIds)
  return graphCatalog.value.filter((item) => graphIds.has(item.graph_id))
})

const mutationGraphSummary = computed(() => mutationGraphOptions.value.find(
  (item) => item.graph_id === mutationGraphId.value,
) ?? null)

const visibleNodeOptions = computed(() => nodeOptions.filter((item) => (
  displayedGraph.value.nodes.some((node) => node.kind === item.kind)
)))

const stageTitle = computed(() => {
  if (graphViewMode.value === 'nebula') {
    return selectedNode.value
      ? `全量三维星云中高亮“${selectedNode.value.label}”`
      : '全量岗位能力三维星云'
  }
  if (selectedNode.value?.kind === 'skill') {
    return `技能“${selectedNode.value.label}”的两级关系`
  }
  if (selectedNode.value?.kind === 'responsibility') {
    return `职责“${selectedNode.value.label}”的两级关系`
  }
  if (selectedNode.value?.kind === 'role') {
    return `岗位“${selectedNode.value.label}”的两级关系`
  }
  if (detailLoading.value && selectedSummary.value) return `正在加载${selectedSummary.value.role_name}`
  return '真实岗位能力星图'
})

const stageHint = computed(() => {
  if (graphViewMode.value === 'nebula') {
    return `默认只展示全部 ${allPanoramaGraph.value.nodes.length} 个球形节点；点击后才显示两级真实连线与高亮节点名称`
  }
  if (selectedNode.value?.kind === 'responsibility') {
    return '职责作为搜索条件并在右侧展示详情；画布仅呈现两级范围内的岗位、专业技能和真实连线'
  }
  if (selectedNode.value) return '展示两级范围内的岗位、专业技能，以及这些节点之间的全部真实连线'
  return `岗位三环与技能三环共展示 ${classicOverviewGraph.value.nodes.length} 个高关联节点；搜索后展开两级真实关系`
})

const selectedEvidence = computed(() => {
  if (selectedNode.value?.kind !== 'evidence') return null
  const record = selectedNode.value.records[0]
  return record && 'source_ref' in record ? record : null
})

const graphCanvasHeight = computed(() => {
  const available = viewportHeight.value - 440
  return Math.max(520, Math.min(selectedNode.value ? 700 : 680, available))
})

function percent(value: number) {
  return `${Math.round(value * 100)}%`
}

function updateViewportHeight() {
  viewportHeight.value = window.innerHeight
}

function splitListInput(value: string) {
  return [...new Set(
    value
      .split(/[，,\n]/)
      .map((item) => item.trim())
      .filter(Boolean),
  )]
}

function canonicalNodeForGraph(
  graph: JobKnowledgeGraph,
  node: UnifiedKnowledgeGraphNode,
) {
  if (node.kind === 'role') return graph.role
  if (node.kind === 'responsibility') {
    return graph.responsibilities.find((item) => node.sourceIds.includes(item.id))
      ?? graph.responsibilities.find((item) => item.name === node.label)
      ?? null
  }
  if (node.kind === 'skill') {
    return graph.skills.find((item) => node.sourceIds.includes(item.id))
      ?? graph.skills.find((item) => item.name === node.label)
      ?? null
  }
  return null
}

async function getGraphForMutation(graphId: string) {
  const cached = graphCache.value[graphId]
  if (cached) return cached
  const graph = await getKnowledgeGraph(graphId)
  graphCache.value = { ...graphCache.value, [graphId]: graph }
  return graph
}

function changeNebulaTheme(theme: NebulaTheme) {
  if (nebulaTheme.value === theme) return
  nebulaTheme.value = theme
  window.localStorage.setItem('jobgraph-nebula-theme', theme)
}

async function prepareNodeEditor(graphId = mutationGraphId.value): Promise<boolean> {
  const node = selectedNode.value
  if (!node || node.kind === 'evidence' || !graphId) return false
  mutationLoading.value = true
  try {
    const graph = await getGraphForMutation(graphId)
    const canonical = canonicalNodeForGraph(graph, node)
    if (!canonical) throw new Error('未能在所选岗位版本中定位该节点')
    mutationGraphId.value = graphId
    editingNodeId.value = canonical.id
    editingNodeKind.value = node.kind
    nodeEditForm.value = {
      name: canonical.name,
      definition: 'definition' in canonical ? canonical.definition : '',
      description: 'description' in canonical ? canonical.description : '',
      aliasesText: 'aliases' in canonical ? canonical.aliases.join('、') : '',
      category: 'category' in canonical ? canonical.category : 'tool',
      experienceYearsMin: 'experience_years_min' in canonical
        ? canonical.experience_years_min
        : null,
      experienceYearsMax: 'experience_years_max' in canonical
        ? canonical.experience_years_max
        : null,
      educationMin: 'education_min' in canonical ? canonical.education_min : null,
      industriesText: 'industries' in canonical ? canonical.industries.join('、') : '',
    }
    return true
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '节点信息加载失败')
    nodeEditorVisible.value = false
    return false
  } finally {
    mutationLoading.value = false
  }
}

async function openNodeEditor() {
  if (!mutationGraphId.value) return
  if (await prepareNodeEditor()) nodeEditorVisible.value = true
}

async function submitNodeUpdate() {
  if (!editingNodeId.value || !mutationGraphId.value) return
  const name = nodeEditForm.value.name.trim()
  if (!name) {
    ElMessage.warning('节点名称不能为空')
    return
  }
  let payload: KnowledgeGraphNodeUpdate
  if (editingNodeKind.value === 'role') {
    const definition = nodeEditForm.value.definition.trim()
    if (!definition) {
      ElMessage.warning('岗位定义不能为空')
      return
    }
    payload = {
      name,
      definition,
      experience_years_min: nodeEditForm.value.experienceYearsMin,
      experience_years_max: nodeEditForm.value.experienceYearsMax,
      education_min: nodeEditForm.value.educationMin,
      industries: splitListInput(nodeEditForm.value.industriesText),
    }
  } else if (editingNodeKind.value === 'responsibility') {
    const description = nodeEditForm.value.description.trim()
    if (!description) {
      ElMessage.warning('职责说明不能为空')
      return
    }
    payload = { name, description }
  } else {
    payload = {
      name,
      aliases: splitListInput(nodeEditForm.value.aliasesText),
      category: nodeEditForm.value.category,
    }
  }

  mutationLoading.value = true
  try {
    const result = await updateKnowledgeGraphNode(
      mutationGraphId.value,
      editingNodeId.value,
      payload,
    )
    nodeEditorVisible.value = false
    await refreshAfterMutation(result)
    ElMessage.success(`已生成草稿版本 v${result.content_version}`)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '节点修改失败')
  } finally {
    mutationLoading.value = false
  }
}

async function refreshAfterMutation(result: KnowledgeGraphMutationResult) {
  graphCache.value = { [result.graph_id]: result.graph }
  searchMatches.value = []
  searchedGraph.value = null
  searchedDetailGraph.value = null
  selectedNode.value = null
  selectedNodeId.value = ''
  searchSelection.value = ''
  selectedGraphId.value = ''
  await loadCatalog()
  if (result.action === 'deleted' && result.node_kind === 'role') {
    await returnToCatalog()
  } else if (graphCatalog.value.some((item) => item.graph_id === result.graph_id)) {
    await selectRole(result.graph_id)
  } else {
    await returnToCatalog()
  }
  if (result.warnings.length) {
    ElMessage.warning(`新版本通过校验，另有 ${result.warnings.length} 项审计提醒`)
  }
}

async function deleteSelectedNode() {
  const node = selectedNode.value
  if (
    !node
    || node.kind === 'evidence'
    || node.kind === 'role'
    || !mutationGraphId.value
  ) return
  mutationLoading.value = true
  try {
    const graph = await getGraphForMutation(mutationGraphId.value)
    const canonical = canonicalNodeForGraph(graph, node)
    if (!canonical) throw new Error('未能在所选岗位版本中定位该节点')
    const description = '该节点及其关联关系会从新草稿版本中移除，旧版本仍保留。'
    await ElMessageBox.confirm(
      `确认删除“${canonical.name}”？${description}`,
      '删除图谱节点',
      {
        type: 'warning',
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
        confirmButtonClass: 'el-button--danger',
      },
    )
    const result = await deleteKnowledgeGraphNode(
      mutationGraphId.value,
      canonical.id,
    )
    await refreshAfterMutation(result)
    ElMessage.success(
      `已删除节点并生成 v${result.content_version} 草稿，清理 ${result.affected_relation_count} 条关联`,
    )
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(error instanceof Error ? error.message : '节点删除失败')
  } finally {
    mutationLoading.value = false
  }
}

function changeGraphViewMode(mode: GraphViewMode) {
  graphViewMode.value = mode
}

function updateSearchQuery(query: string) {
  searchQuery.value = query
  window.clearTimeout(searchTimer)
  const normalized = query.trim()
  if (!normalized) {
    searchRequestVersion += 1
    searchMatches.value = []
    searchLoading.value = false
    return
  }
  const version = ++searchRequestVersion
  searchLoading.value = true
  searchTimer = window.setTimeout(async () => {
    try {
      const result = await searchKnowledgeGraph(normalized)
      if (version !== searchRequestVersion) return
      searchMatches.value = result.matches
    } catch (error) {
      if (version === searchRequestVersion) {
        ElMessage.error(error instanceof Error ? error.message : '图谱搜索失败')
      }
    } finally {
      if (version === searchRequestVersion) searchLoading.value = false
    }
  }, 260)
}

async function focusSearchNode(nodeId: string) {
  const version = ++focusRequestVersion
  searchLoading.value = true
  try {
    const result = await searchKnowledgeGraph('', nodeId, 2)
    if (version !== focusRequestVersion || !result.graph) return
    const graph = projectIndexedKnowledgeGraph(result.graph)
    searchedDetailGraph.value = graph
    searchedGraph.value = omitResponsibilitiesFromGraph(graph)
    selectedNodeId.value = nodeId
    selectedNode.value = graph.nodes.find((node) => node.id === nodeId) ?? null
    await nextTick()
    await graphCanvas.value?.fitView()
  } catch (error) {
    if (version === focusRequestVersion) {
      ElMessage.error(error instanceof Error ? error.message : '两级关系加载失败')
    }
  } finally {
    if (version === focusRequestVersion) searchLoading.value = false
  }
}

async function highlightNebulaSearchNode(nodeId: string) {
  const version = ++focusRequestVersion
  searchLoading.value = true
  try {
    const result = await searchKnowledgeGraph('', nodeId, 2)
    if (version !== focusRequestVersion || !result.graph) return
    const detailGraph = projectIndexedKnowledgeGraph(result.graph)
    const target = detailGraph.nodes.find((node) => node.id === nodeId) ?? null
    searchedDetailGraph.value = detailGraph
    selectedNode.value = target
    selectedNodeId.value = nodeId
    if (target?.kind === 'role' && target.graphIds[0]) await loadRoleDetail(target.graphIds[0])
    else if (!target?.graphIds.includes(selectedGraphId.value)) selectedGraphId.value = ''

    if (target?.kind === 'responsibility') {
      selectedNodeId.value = target.graphIds
        .map((graphId) => allPanoramaGraph.value.roleNodeIdByGraphId[graphId])
        .find(Boolean) ?? ''
    }
    await nextTick()
    await graphCanvas.value?.applySelectionHighlight(selectedNodeId.value)
  } catch (error) {
    if (version === focusRequestVersion) {
      ElMessage.error(error instanceof Error ? error.message : '星云高亮加载失败')
    }
  } finally {
    if (version === focusRequestVersion) searchLoading.value = false
  }
}

async function handleSearchSelection(nodeId: string) {
  searchQuery.value = ''
  if (!nodeId) {
    await returnToCatalog()
    return
  }

  const option = searchOptions.value.find((item) => item.value === nodeId)
  if (!option) return
  searchSelection.value = option.value
  selectedNode.value = null
  selectedNodeId.value = ''
  mutationGraphId.value = ''
  if (graphViewMode.value === 'nebula') {
    await highlightNebulaSearchNode(option.value)
    return
  }
  await focusSearchNode(option.value)
  const graphId = option.graphId ?? (option.graphIds.length === 1 ? option.graphIds[0] : '')
  if (graphId) {
    await loadRoleDetail(graphId)
  } else if (!option.graphIds.includes(selectedGraphId.value)) {
    selectedGraphId.value = ''
  }
}

function handleNodeSelect(node: UnifiedKnowledgeGraphNode | null) {
  if (graphViewMode.value === 'nebula') {
    selectedNode.value = node
    selectedNodeId.value = node?.id ?? ''
    searchSelection.value = node?.id ?? ''
    if (node?.kind === 'role' && node.graphIds[0]) void loadRoleDetail(node.graphIds[0])
    else if (!node?.graphIds.includes(selectedGraphId.value)) selectedGraphId.value = ''
    searchedDetailGraph.value = null
    return
  }
  if (!node) return
  if (node.kind === 'role') return
  searchSelection.value = node.id
  void focusSearchNode(node.id)
}

async function loadVersionHistory(graphId: string) {
  const version = ++versionHistoryRequestVersion
  versionHistoryLoading.value = true
  try {
    const result = await listKnowledgeGraphVersions(graphId)
    if (version !== versionHistoryRequestVersion) return
    graphVersions.value = result.items
    rollbackTargetGraphId.value = result.items.find(
      (item) => item.graph_id !== graphId,
    )?.graph_id ?? ''
  } catch (error) {
    if (version === versionHistoryRequestVersion) {
      graphVersions.value = []
      ElMessage.error(error instanceof Error ? error.message : '版本历史加载失败')
    }
  } finally {
    if (version === versionHistoryRequestVersion) versionHistoryLoading.value = false
  }
}

async function rollbackSelectedGraph() {
  const graph = selectedGraph.value
  if (!graph || !rollbackTargetGraphId.value) return
  const target = graphVersions.value.find(
    (item) => item.graph_id === rollbackTargetGraphId.value,
  )
  if (!target) return
  try {
    await ElMessageBox.confirm(
      `确认将当前岗位内容恢复到 v${target.content_version}？系统会新建一个草稿版本，当前版本不会被删除。`,
      '回退图谱版本',
      {
        type: 'warning',
        confirmButtonText: '创建回退版本',
        cancelButtonText: '取消',
      },
    )
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(error instanceof Error ? error.message : '版本回退确认失败')
    return
  }

  rollbackLoading.value = true
  try {
    const result = await rollbackKnowledgeGraph(
      graph.graph_id,
      rollbackTargetGraphId.value,
    )
    graphCache.value = { [result.graph_id]: result.graph }
    searchMatches.value = []
    searchedGraph.value = null
    searchedDetailGraph.value = null
    selectedNode.value = null
    selectedNodeId.value = ''
    searchSelection.value = ''
    selectedGraphId.value = ''
    await loadCatalog()
    if (graphCatalog.value.some((item) => item.graph_id === result.graph_id)) {
      await selectRole(result.graph_id)
    } else {
      await returnToCatalog()
    }
    ElMessage.success(
      `已基于 v${target.content_version} 创建 v${result.content_version} 回退草稿`,
    )
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '图谱版本回退失败')
  } finally {
    rollbackLoading.value = false
  }
}

async function loadRoleDetail(graphId: string) {
  if (!graphId || !graphCatalog.value.some((item) => item.graph_id === graphId)) return
  selectedGraphId.value = graphId
  detailError.value = ''

  if (graphCache.value[graphId]) {
    if (canManageGraphNodes.value) void loadVersionHistory(graphId)
    return
  }

  const requestVersion = ++detailRequestVersion
  detailLoading.value = true
  try {
    const graph = await getKnowledgeGraph(graphId)
    if (requestVersion !== detailRequestVersion || selectedGraphId.value !== graphId) return
    graphCache.value = { ...graphCache.value, [graphId]: graph }
    if (canManageGraphNodes.value) void loadVersionHistory(graphId)
  } catch (error) {
    if (requestVersion !== detailRequestVersion) return
    detailError.value = error instanceof Error ? error.message : '岗位图谱加载失败'
  } finally {
    if (requestVersion === detailRequestVersion) detailLoading.value = false
  }
}

async function selectRole(graphId: string) {
  if (!graphId || !graphCatalog.value.some((item) => item.graph_id === graphId)) return
  const roleNodeId = `role:${encodeURIComponent(graphId)}`
  searchSelection.value = roleNodeId
  await Promise.all([
    loadRoleDetail(graphId),
    focusSearchNode(roleNodeId),
  ])
}

async function returnToCatalog() {
  detailRequestVersion += 1
  focusRequestVersion += 1
  versionHistoryRequestVersion += 1
  detailLoading.value = false
  detailError.value = ''
  const previousIndex = graphCatalog.value.findIndex(
    (item) => item.graph_id === selectedGraphId.value,
  )
  if (previousIndex >= 0) catalogPage.value = Math.floor(previousIndex / CATALOG_PAGE_SIZE) + 1
  selectedGraphId.value = ''
  searchedGraph.value = null
  searchedDetailGraph.value = null
  searchSelection.value = ''
  selectedNodeId.value = ''
  selectedNode.value = null
  graphVersions.value = []
  rollbackTargetGraphId.value = ''
  showEvidence.value = false
  await nextTick()
  await graphCanvas.value?.fitView()
}

async function showSelectedGraph() {
  const graph = selectedGraph.value
  if (!graph) return
  activeRelationKinds.value = [...coreRelationKinds]
  const detailedGraph = aggregateKnowledgeGraphs([graph])
  searchedDetailGraph.value = detailedGraph
  searchedGraph.value = filterUnifiedKnowledgeGraph(
    detailedGraph,
    new Set<UnifiedEdgeKind>(coreRelationKinds),
    false,
  )
  const roleNodeId = searchedGraph.value.roleNodeIdByGraphId[graph.graph_id] ?? ''
  selectedNodeId.value = roleNodeId
  selectedNode.value = searchedGraph.value.nodes.find((node) => node.id === roleNodeId) ?? null
  await nextTick()
  await graphCanvas.value?.fitView()
}

async function changeCatalogPage(page: number) {
  catalogPage.value = page
  await nextTick()
  await graphCanvas.value?.fitView()
}

async function loadCatalog() {
  const loaded = await run(async () => Promise.all([
    listKnowledgeGraphs(),
    getKnowledgeGraphPanorama('all'),
  ]))
  if (!loaded) return
  // Warm the optional renderer once the panorama data has arrived.
  void import('@/components/graph/UnifiedG6Graph.vue').catch(() => {})
  const [catalog, allPanorama] = loaded
  const projected = projectIndexedKnowledgeGraph(allPanorama)
  panoramaGraph.value = projected
  allPanoramaGraph.value = projected
  graphCatalog.value = [...catalog.items].sort((left, right) => (
    Number(right.status === 'published') - Number(left.status === 'published')
    || right.created_at.localeCompare(left.created_at)
    || left.role_name.localeCompare(right.role_name, 'zh-CN')
  ))
  catalogPage.value = Math.min(
    catalogPage.value,
    Math.max(1, Math.ceil(graphCatalog.value.length / CATALOG_PAGE_SIZE)),
  )
  if (graphCatalog.value.length === 0) status.value = 'empty'
}

async function synchronizeGraphs() {
  if (!canSynchronizeGraphs.value || syncing.value) return
  try {
    await submitTask('graph', () => createKnowledgeGraphSyncTask())
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '图谱同步失败')
  }
}

watch(syncTask, async (task, previous) => {
  if (!canSynchronizeGraphs.value || !task || taskIsActive(task.status) || !previous || !taskIsActive(previous.status)) return
  if (task.status === 'failed') { ElMessage.error(task.message); return }
  if (task.status === 'partial') ElMessage.warning(task.message)
  else ElMessage.success(task.message)
  const preferredGraphId = selectedGraphId.value
  graphCache.value = {}
  await loadCatalog()
  if (preferredGraphId && graphCatalog.value.some(item => item.graph_id === preferredGraphId)) {
    await selectRole(preferredGraphId)
  }
})

async function applyRouteQuery() {
  const query = String(route.query.q ?? '').trim()
  if (!query || graphCatalog.value.length === 0) return
  const normalized = query.toLocaleLowerCase('zh-CN')
  const role = graphCatalog.value.find(
    (item) => item.role_name.toLocaleLowerCase('zh-CN') === normalized,
  ) ?? graphCatalog.value.find(
    (item) => item.role_name.toLocaleLowerCase('zh-CN').includes(normalized),
  )
  if (role) {
    await selectRole(role.graph_id)
    return
  }
  const skill = selectedGraph.value
    ? searchOptions.value.find((item) => item.kind === 'skill' && item.keywords.includes(normalized))
    : undefined
  if (skill) {
    await handleSearchSelection(skill.value)
    return
  }
  const result = await searchKnowledgeGraph(query)
  const match = result.matches[0]
  if (match) {
    searchMatches.value = result.matches
    await handleSearchSelection(match.node_id)
  }
}

watch(
  () => route.query.q,
  () => void applyRouteQuery(),
)

watch(
  () => canManageGraphNodes.value && selectedNode.value?.kind === 'skill' ? selectedNode.value.id : '',
  async (nodeId) => {
    const version = ++skillTimelineRequestVersion
    skillTimeline.value = null
    skillTimelineError.value = ''
    if (!nodeId) {
      skillTimelineLoading.value = false
      return
    }
    skillTimelineLoading.value = true
    try {
      const result = await getSkillTimeline(nodeId)
      if (version === skillTimelineRequestVersion) skillTimeline.value = result
    } catch (error) {
      if (version === skillTimelineRequestVersion) {
        skillTimelineError.value = error instanceof Error ? error.message : '能力时间信息加载失败'
      }
    } finally {
      if (version === skillTimelineRequestVersion) skillTimelineLoading.value = false
    }
  },
)

watch(
  [selectedNode, selectedGraphId],
  ([node, graphId]) => {
    if (!node || node.kind === 'evidence') {
      mutationGraphId.value = ''
      return
    }
    mutationGraphId.value = node.graphIds.includes(graphId)
      ? graphId
      : node.graphIds.find((item) => graphCatalog.value.some(
        (summary) => summary.graph_id === item,
      )) ?? ''
  },
)

onMounted(async () => {
  updateViewportHeight()
  window.addEventListener('resize', updateViewportHeight, { passive: true })
  await loadCatalog()
  await applyRouteQuery()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', updateViewportHeight)
  searchRequestVersion += 1
  focusRequestVersion += 1
  skillTimelineRequestVersion += 1
  window.clearTimeout(searchTimer)
})
</script>

<template>
  <div class="page-grid">
    <section class="panel panorama-header">
      <div class="panel-header">
        <div>
          <p class="eyebrow">LOCAL GRAPH INDEX · TWO-HOP SEARCH</p>
          <h2 class="panel-title">岗位知识图谱</h2>
          <p class="page-lead">
            经典模式用岗位三环和技能三环展示高关联节点，星云模式加载全量节点；可搜索岗位、职责或技能展开两级真实关系。
          </p>
        </div>
        <div class="version-badges">
          <el-tag type="success" effect="dark">{{ graphCatalog.length }} 个岗位</el-tag>
          <el-tag v-if="selectedSummary" effect="plain">
            {{ selectedSummary.status === 'published' ? '已发布' : '草稿' }}
          </el-tag>
        </div>
      </div>

      <div class="graph-source-controls">
        <div class="graph-selector">
          <span class="muted">搜索岗位、职责或专业技能</span>
          <el-select
            v-model="searchSelection"
            clearable
            filterable
            remote
            reserve-keyword
            placeholder="输入岗位、职责或专业技能"
            :remote-method="updateSearchQuery"
            :loading="searchLoading"
            :disabled="searchOptions.length === 0 || syncing"
            data-testid="knowledge-graph-selector"
            @change="handleSearchSelection"
          >
            <el-option-group
              v-for="group in searchGroups"
              :key="group.kind"
              :label="group.label"
            >
              <el-option
                v-for="item in group.options"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              >
                <span class="graph-option-kind" :class="`is-${item.kind}`">
                  {{ nodeKindLabels[item.kind] }}
                </span>
                <span>{{ item.label }}</span>
                <span class="graph-option-meta">{{ item.meta }}</span>
              </el-option>
            </el-option-group>
          </el-select>
        </div>
        <div class="header-actions">
          <el-button
            v-if="searchedGraph && graphViewMode === 'classic'"
            data-testid="graph-back-catalog"
            @click="returnToCatalog"
          >
            返回全部岗位
          </el-button>
          <el-button
            v-if="selectedGraph && graphViewMode === 'classic'"
            data-testid="graph-show-all"
            @click="showSelectedGraph"
          >
            显示完整岗位图
          </el-button>
          <el-button @click="graphCanvas?.fitView()">居中当前视图</el-button>
          <el-popconfirm
            v-if="canSynchronizeGraphs"
            title="检查治理数据并为需要处理的岗位生成草稿？"
            confirm-button-text="继续同步"
            cancel-button-text="取消"
            @confirm="synchronizeGraphs"
          >
            <template #reference>
              <el-button
                type="primary"
                :loading="syncing"
                data-testid="knowledge-graph-sync"
              >
                {{ syncing ? '正在同步' : '检查图谱更新' }}
              </el-button>
            </template>
          </el-popconfirm>
        </div>
      </div>

      <p class="catalog-note" data-testid="graph-loading-mode">
        <template v-if="graphViewMode === 'nebula'">
          三维星云已加载全部 {{ allPanoramaGraph.nodes.length }} 个可视节点；职责保留在搜索与右侧详情中，不绘制为画布节点。
        </template>
        <template v-else-if="selectedGraph">
          右侧已按需加载“{{ selectedGraph.role.name }}”的原始 v2.0 详情；画布来自本地索引的两级关系投影。
        </template>
        <template v-else-if="graphViewMode === 'classic'">
          平面首屏已将 {{ classicOverviewGraph.nodes.length }} 个节点排成岗位三环和技能三环，六圈全部位于画布内；搜索后继续展开两级子图。
        </template>
      </p>

      <div
        v-if="canSynchronizeGraphs && syncTask"
        class="sync-status"
        data-testid="knowledge-graph-sync-status"
      >
        <div>
          <strong>{{ taskProgressLabel(syncTask.message) }}</strong>
          <span v-if="syncTask.current_role">当前岗位：{{ syncTask.current_role }}</span>
        </div>
        <el-progress
          :percentage="syncTask.progress"
          :status="syncTask.status === 'failed' ? 'exception' : syncTask.progress === 100 ? 'success' : undefined"
        />
        <span class="muted">
          候选 {{ syncTask.candidate_role_count }} · 新版本 {{ syncTask.generated_count }} ·
          <template v-if="syncTask.skipped_count != null && syncTask.compared_unchanged_count != null">输入未变，已跳过 {{ syncTask.skipped_count }} · 重新生成后内容相同 {{ syncTask.compared_unchanged_count }}</template>
          <template v-else>与上版内容相同 {{ syncTask.unchanged_count }}</template> · 排除记录 {{ syncTask.excluded_record_count }}
        </span>
      </div>

      <details v-if="selectedGraph" class="graph-display-settings" data-testid="graph-display-settings">
        <summary>显示设置</summary>
        <div class="graph-controls">
          <el-switch
            v-model="showAllLabels"
            active-text="全部标签"
            inactive-text="重点标签"
            data-testid="graph-label-toggle"
          />
          <el-switch
            v-model="showEvidence"
            active-text="显示证据层"
            inactive-text="隐藏证据层"
            data-testid="graph-evidence-toggle"
          />
        </div>
        <el-checkbox-group
          v-model="activeRelationKinds"
          class="relation-filter"
          data-testid="graph-relation-filter"
        >
          <el-checkbox-button
            v-for="item in relationOptions"
            :key="item.value"
            :value="item.value"
          >
            <span class="relation-dot" :style="{ background: item.color }" />
            {{ item.label }}
          </el-checkbox-button>
        </el-checkbox-group>
      </details>

      <div class="graph-guide">
        <div class="node-legend">
          <span v-for="item in visibleNodeOptions" :key="item.kind">
            <i :style="{ background: item.color }" />{{ item.label }}
          </span>
        </div>
        <span class="muted" data-testid="graph-visible-count">
          当前 {{ displayedGraph.nodes.length }} 个节点 · {{ displayedGraph.edges.length }} 条关系
        </span>
      </div>
    </section>

    <DataState
      :status="status"
      :error-text="errorText"
      empty-text="当前没有可展示的岗位图谱"
    >
      <div v-if="graphCatalog.length" v-loading="detailLoading" class="graph-workspace">
        <section
          class="panel graph-stage"
          :class="{
            'is-nebula': graphViewMode === 'nebula',
            'is-nebula-light': graphViewMode === 'nebula' && nebulaTheme === 'light',
          }"
        >
          <div class="graph-stage__title">
            <div>
              <p class="eyebrow">
                {{ graphViewMode === 'nebula'
                  ? 'IMMERSIVE GRAPH NEBULA'
                  : selectedNode ? 'TWO-HOP SUBGRAPH' : 'FULL ROLE PANORAMA' }}
              </p>
              <h3>{{ stageTitle }}</h3>
            </div>
            <div class="graph-stage__actions">
              <div
                class="graph-mode-switch"
                role="group"
                aria-label="图谱显示模式"
                data-testid="graph-mode-switch"
              >
                <button
                  type="button"
                  :class="{ active: graphViewMode === 'nebula' }"
                  data-testid="graph-mode-nebula"
                  @click="changeGraphViewMode('nebula')"
                >
                  星云模式
                </button>
                <button
                  type="button"
                  :class="{ active: graphViewMode === 'classic' }"
                  data-testid="graph-mode-classic"
                  @click="changeGraphViewMode('classic')"
                >
                  经典模式
                </button>
              </div>
              <div
                v-if="graphViewMode === 'nebula'"
                class="graph-theme-switch"
                role="group"
                aria-label="星云配色主题"
                data-testid="nebula-theme-switch"
              >
                <button
                  type="button"
                  :class="{ active: nebulaTheme === 'dark' }"
                  data-testid="nebula-theme-dark"
                  @click="changeNebulaTheme('dark')"
                >
                  暗黑星云
                </button>
                <button
                  type="button"
                  :class="{ active: nebulaTheme === 'light' }"
                  data-testid="nebula-theme-light"
                  @click="changeNebulaTheme('light')"
                >
                  白昼星云
                </button>
              </div>
              <el-button
                v-if="graphViewMode === 'nebula'"
                size="small"
                plain
                class="nebula-fallback"
                data-testid="graph-nebula-fallback"
                @click="changeGraphViewMode('classic')"
              >
                3D 无法显示？切换兼容视图
              </el-button>
              <span class="muted">{{ stageHint }}</span>
            </div>
          </div>
          <el-alert
            v-if="detailError"
            class="detail-error"
            type="error"
            :title="detailError"
            show-icon
            :closable="false"
          >
            <el-button size="small" @click="selectRole(selectedGraphId)">重新加载</el-button>
          </el-alert>
          <KeepAlive>
            <Nebula3DGraph
              v-if="graphViewMode === 'nebula'"
              ref="graphCanvas"
              :graph-data="displayedGraph"
              :selected-node-id="canvasSelectedNodeId"
              :show-all-labels="showAllLabels"
              :theme="nebulaTheme"
              :height="graphCanvasHeight"
              @node-select="handleNodeSelect"
            />
            <ClassicGraphView
              v-else
              ref="graphCanvas"
              :graph-data="displayedGraph"
              :selected-node-id="canvasSelectedNodeId"
              :show-all-labels="showAllLabels"
              :height="graphCanvasHeight"
              @role-select="selectRole"
              @node-select="handleNodeSelect"
            />
          </KeepAlive>
        </section>

        <aside class="panel graph-overview">
          <div v-if="selectedGraph || selectedNode?.kind === 'skill'" ref="trendArea">
            <GraphSkillWeights :roles="weightRoles" :preferred-role="selectedSummary?.role_id ?? ''"
              :skill-id="trendFocus?.skillId" :skill-name="trendName" />
          </div>
          <el-skeleton v-if="detailLoading && !selectedGraph" :rows="8" animated />
          <template v-else-if="selectedGraph">
            <div>
              <p class="eyebrow">当前岗位</p>
              <div class="selected-role-title">
                <h2 class="panel-title">{{ selectedGraph.role.name }}</h2>
                <el-tag
                  size="small"
                  :type="selectedGraph.version_meta.status === 'published' ? 'success' : 'info'"
                >
                  {{ selectedGraph.version_meta.status === 'published' ? '已发布' : '草稿' }}
                </el-tag>
              </div>
              <p class="role-definition">{{ selectedGraph.role.definition }}</p>
            </div>

            <dl class="metadata-grid role-facts">
              <div><dt>经验要求</dt><dd>{{ experienceLabel }}</dd></div>
              <div>
                <dt>最低学历</dt>
                <dd>{{ selectedGraph.role.education_min ? educationLabels[selectedGraph.role.education_min] : '不限' }}</dd>
              </div>
            </dl>

            <div class="industry-row">
              <span class="muted">适用行业</span>
              <div>
                <el-tag
                  v-for="industry in selectedGraph.role.industries"
                  :key="industry"
                  size="small"
                  effect="plain"
                >
                  {{ industry }}
                </el-tag>
                <span v-if="selectedGraph.role.industries.length === 0">未限定</span>
              </div>
            </div>

            <section class="responsibility-details" data-testid="graph-responsibility-details">
              <div class="detail-section-title">
                <div>
                  <p class="eyebrow">岗位详情</p>
                  <h3>核心职责</h3>
                </div>
                <el-tag size="small" effect="plain">
                  {{ selectedGraphResponsibilities.length }} 项
                </el-tag>
              </div>
              <div v-if="selectedGraphResponsibilities.length" class="responsibility-list">
                <article
                  v-for="item in selectedGraphResponsibilities"
                  :key="item.id"
                  class="responsibility-card"
                >
                  <strong>{{ item.name }}</strong>
                  <p>{{ item.description }}</p>
                  <div v-if="item.skills.length" class="responsibility-skills">
                    <button v-for="skill in item.skills" :key="skill.id" type="button" :data-testid="'role-trend-'+skill.id"
                      @click="showRoleSkill(skill.id)">{{ skill.name }}</button>
                  </div>
                  <small>证据 {{ item.evidence_ids.length }} 条</small>
                </article>
              </div>
              <p v-else class="muted">该岗位暂无经过证据确认的职责。</p>
            </section>

            <details class="technical-details">
              <summary>技术与审计信息</summary>
              <dl class="metadata-grid">
                <div><dt>Schema</dt><dd>{{ selectedGraph.schema_version }}</dd></div>
                <div><dt>内容版本</dt><dd>v{{ selectedGraph.version_meta.content_version }}</dd></div>
                <div><dt>创建日期</dt><dd>{{ selectedGraph.version_meta.created_at }}</dd></div>
                <div><dt>Graph ID</dt><dd>{{ selectedGraph.graph_id }}</dd></div>
              </dl>
              <section
                v-if="canManageGraphNodes"
                v-loading="versionHistoryLoading"
                class="version-history"
                data-testid="graph-version-history"
              >
                <div class="version-history__title">
                  <strong>不可变版本历史</strong>
                  <span>{{ graphVersions.length }} 个版本</span>
                </div>
                <p>
                  每次编辑、删除或回退都会保存为新版本，已有版本不会覆盖。
                </p>
                <div v-if="rollbackVersionOptions.length" class="version-rollback">
                  <el-select
                    v-model="rollbackTargetGraphId"
                    size="small"
                    data-testid="graph-rollback-version"
                  >
                    <el-option
                      v-for="item in rollbackVersionOptions"
                      :key="item.graph_id"
                      :label="`v${item.content_version} · ${item.created_at} · ${item.status === 'draft' ? '草稿' : '已发布'}`"
                      :value="item.graph_id"
                    />
                  </el-select>
                  <el-button
                    size="small"
                    type="warning"
                    plain
                    :loading="rollbackLoading"
                    data-testid="graph-rollback-submit"
                    @click="rollbackSelectedGraph"
                  >
                    回退为新草稿
                  </el-button>
                </div>
                <div class="version-history__list">
                  <span
                    v-for="item in graphVersions"
                    :key="item.graph_id"
                    :class="{ current: item.graph_id === selectedGraph.graph_id }"
                  >
                    v{{ item.content_version }}
                    <small>{{ item.created_at }}</small>
                  </span>
                </div>
              </section>
            </details>
          </template>

          <template v-else>
            <div>
              <p class="eyebrow">本地图谱索引</p>
              <h2 class="panel-title">全景岗位目录</h2>
              <p class="role-definition">
                经典模式按真实关联优先选取岗位和专业技能，岗位与技能各自排成三个紧密相邻的同心圈；搜索后再展开相关两级子图。下方目录仍可查看岗位详情。
              </p>
            </div>
            <div class="role-list" data-testid="unified-role-list">
              <button
                v-for="item in catalogPageItems"
                :key="item.graph_id"
                type="button"
                @click="selectRole(item.graph_id)"
              >
                <span>
                  <strong>{{ item.role_name }}</strong>
                  <small>{{ item.status === 'published' ? '已发布' : '草稿' }}</small>
                </span>
                <small>{{ item.skill_count }} 项技能</small>
              </button>
            </div>
            <el-pagination
              v-if="graphCatalog.length > CATALOG_PAGE_SIZE"
              class="catalog-pagination"
              background
              layout="prev, pager, next"
              :page-size="CATALOG_PAGE_SIZE"
              :total="graphCatalog.length"
              :current-page="catalogPage"
              data-testid="graph-catalog-pagination"
              @current-change="changeCatalogPage"
            />
          </template>

          <div class="count-grid">
            <div v-for="item in graphCounts" :key="item.label" class="count-card">
              <strong>{{ item.value }}</strong>
              <span>{{ item.label }}</span>
            </div>
          </div>

          <section
            v-if="selectedNode?.kind === 'skill'"
            class="search-impact"
            data-testid="graph-search-impact"
          >
            <p class="eyebrow">
              技能就业匹配
            </p>
            <h3>{{ selectedNode.label }}</h3>
            <p class="muted">
              当前岗位中关联 {{ selectedSkillResponsibilities.length }} 项职责；
              为保持画布清晰，职责内容统一在右侧展示。
            </p>
            <div
              v-if="selectedSkillResponsibilities.length"
              class="impact-group"
            >
              <span class="muted">相关职责</span>
              <div class="responsibility-list is-compact">
                <article
                  v-for="item in selectedSkillResponsibilities"
                  :key="item.id"
                  class="responsibility-card"
                >
                  <strong>{{ item.name }}</strong>
                  <p>{{ item.description }}</p>
                  <small>{{ item.roleNames.join('、') }}</small>
                </article>
              </div>
            </div>
          </section>

          <div v-if="selectedGraph">
            <h3>技能分类</h3>
            <div class="stats-list">
              <div v-for="item in skillStats" :key="item.category" class="stat-line">
                <span>{{ item.label }}</span>
                <strong>{{ item.count }}</strong>
              </div>
              <span v-if="skillStats.length === 0" class="muted">暂无技能</span>
            </div>
          </div>

          <section class="node-inspector" data-testid="graph-node-inspector">
            <p class="eyebrow">节点详情</p>
            <template v-if="selectedNode">
              <div class="inspector-title">
                <h3>{{ selectedNode.label }}</h3>
                <el-tag size="small" effect="plain">
                  {{ nodeKindLabels[selectedNode.kind] }}
                </el-tag>
              </div>
              <div
                v-if="canManageGraphNodes && selectedNode.kind !== 'evidence' && mutationGraphOptions.length"
                class="node-management"
                data-testid="graph-node-management"
              >
                <span class="muted">编辑作用范围</span>
                <el-select
                  v-model="mutationGraphId"
                  size="small"
                  data-testid="graph-node-target-version"
                >
                  <el-option
                    v-for="item in mutationGraphOptions"
                    :key="item.graph_id"
                    :label="`${item.role_name} · v${item.content_version}`"
                    :value="item.graph_id"
                  />
                </el-select>
                <div class="node-management__actions">
                  <el-button
                    size="small"
                    type="primary"
                    plain
                    :loading="mutationLoading"
                    data-testid="graph-node-edit"
                    @click="openNodeEditor"
                  >
                    编辑节点
                  </el-button>
                  <el-button
                    v-if="selectedNode.kind !== 'role'"
                    size="small"
                    type="danger"
                    plain
                    :loading="mutationLoading"
                    data-testid="graph-node-delete"
                    @click="deleteSelectedNode"
                  >
                    删除节点
                  </el-button>
                </div>
                <small>
                  操作会生成新的 v2.0 草稿版本，历史版本不会被覆盖。
                </small>
              </div>
              <section v-if="canManageGraphNodes && selectedNode.kind === 'skill'" class="skill-timeline" data-testid="skill-timeline">
                <h4>能力时间信息</h4>
                <p v-if="skillTimelineLoading" class="muted">正在加载证据日期和版本记录…</p>
                <p v-else-if="skillTimelineError" class="muted">加载失败：{{ skillTimelineError }}</p>
                <template v-else-if="skillTimeline">
                  <p class="muted">{{ skillTimeline.date_note }}</p>
                  <p v-if="skillTimeline.first_evidence_date">
                    证据日期范围：{{ skillTimeline.first_evidence_date }} 至 {{ skillTimeline.last_evidence_date }}
                    · {{ skillTimeline.evidence_date_count }} 个不同日期
                  </p>
                  <p v-else class="muted">暂无该能力关联的证据日期。</p>
                  <p v-if="skillTimeline.future_evidence_date_count" class="skill-timeline-warning">
                    其中 {{ skillTimeline.future_evidence_date_count }} 个日期晚于今天，原样保留并标记待核实。
                  </p>
                  <details v-for="version in skillTimeline.versions" :key="version.graph_id + version.skill_ids.join(',')" class="skill-timeline-version">
                    <summary>{{ version.role_name }} · v{{ version.content_version }} · {{ version.status === 'published' ? '已发布' : '草稿' }} · 版本创建 {{ version.version_created_at }}</summary>
                    <small>图谱 {{ version.graph_id }} · 能力 {{ version.skill_ids.join('、') }}</small>
                    <p v-if="!version.evidences.length" class="muted">此版本没有关联到该能力的证据日期。</p>
                    <ul v-else>
                      <li v-for="item in version.evidences" :key="item.id">
                        <strong>{{ item.observed_at }}</strong><span v-if="item.is_future" class="skill-timeline-warning">（晚于今天，待核实）</span> · {{ item.company || '企业未注明' }} · {{ item.source_ref }}
                        <p>{{ item.excerpt }}</p>
                      </li>
                    </ul>
                    <p v-for="observation in version.market_observations" :key="observation.candidate_id">
                      市场观测窗口：{{ observation.previous_start }} 至 {{ observation.previous_end }} →
                      {{ observation.current_start }} 至 {{ observation.current_end }}；
                      指标 {{ percent(observation.score_before) }} → {{ percent(observation.score_after) }}
                    </p>
                  </details>
                </template>
              </section>
              <div v-if="selectedNodeRoles.length" class="linked-roles">
                <span class="muted">关联岗位</span>
                <button
                  v-for="item in selectedNodeRoles"
                  :key="item.graph_id"
                  type="button"
                  @click="selectRole(item.graph_id)"
                >
                  {{ item.role_name }}
                </button>
              </div>
              <article v-if="selectedEvidence" class="evidence-card">
                <strong>{{ selectedEvidence.source_ref }}</strong>
                <p>{{ selectedEvidence.excerpt }}</p>
                <span class="muted">
                  {{ selectedEvidence.company ?? '企业未注明' }} · {{ selectedEvidence.observed_at }} ·
                  置信度 {{ percent(selectedEvidence.confidence) }}
                </span>
              </article>
            </template>
            <p v-else class="muted">
              {{ graphViewMode === 'nebula'
                ? '点击任意岗位或技能节点，只在三维星云中高亮它的真实关联。'
                : '点击技能或证据节点查看其与当前岗位的关系。' }}
            </p>
          </section>
        </aside>
      </div>
    </DataState>

    <div v-if="status === 'error'" class="retry-row">
      <el-button type="primary" data-testid="graph-retry" @click="loadCatalog()">
        重新加载
      </el-button>
    </div>

    <el-dialog
      v-model="nodeEditorVisible"
      width="min(580px, 92vw)"
      destroy-on-close
      title="编辑图谱节点"
      data-testid="graph-node-editor"
    >
      <el-alert
        type="info"
        :closable="false"
        show-icon
        :title="`修改将基于“${mutationGraphSummary?.role_name ?? '当前岗位'}”生成新的草稿版本`"
      />
      <el-form
        class="node-edit-form"
        label-position="top"
        @submit.prevent="submitNodeUpdate"
      >
        <el-form-item label="节点名称" required>
          <el-input
            v-model="nodeEditForm.name"
            maxlength="120"
            show-word-limit
            data-testid="graph-node-name-input"
          />
        </el-form-item>

        <template v-if="editingNodeKind === 'role'">
          <el-form-item label="岗位定义" required>
            <el-input
              v-model="nodeEditForm.definition"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
            />
          </el-form-item>
          <div class="node-edit-form__row">
            <el-form-item label="最低经验年限">
              <el-input-number v-model="nodeEditForm.experienceYearsMin" :min="0" :max="50" />
            </el-form-item>
            <el-form-item label="最高经验年限">
              <el-input-number v-model="nodeEditForm.experienceYearsMax" :min="0" :max="50" />
            </el-form-item>
          </div>
          <el-form-item label="最低学历">
            <el-select v-model="nodeEditForm.educationMin" clearable placeholder="不限">
              <el-option
                v-for="(label, value) in educationLabels"
                :key="value"
                :label="label"
                :value="value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="适用行业">
            <el-input
              v-model="nodeEditForm.industriesText"
              type="textarea"
              :rows="2"
              placeholder="使用逗号或换行分隔"
            />
          </el-form-item>
        </template>

        <template v-else-if="editingNodeKind === 'responsibility'">
          <el-form-item label="职责说明" required>
            <el-input
              v-model="nodeEditForm.description"
              type="textarea"
              :rows="4"
              maxlength="2000"
              show-word-limit
            />
          </el-form-item>
        </template>

        <template v-else>
          <el-form-item label="技能分类">
            <el-select v-model="nodeEditForm.category">
              <el-option
                v-for="(label, value) in skillCategoryLabels"
                :key="value"
                :label="label"
                :value="value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="技能别名">
            <el-input
              v-model="nodeEditForm.aliasesText"
              type="textarea"
              :rows="3"
              placeholder="使用逗号或换行分隔"
            />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="nodeEditorVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="mutationLoading"
          data-testid="graph-node-save"
          @click="submitNodeUpdate"
        >
          保存为新版本
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.panorama-header,
.graph-overview,
.graph-stage {
  min-width: 0;
}

.eyebrow {
  margin: 0 0 6px;
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: .12em;
}

.version-badges,
.graph-source-controls,
.graph-selector,
.header-actions,
.graph-controls,
.relation-filter,
.graph-guide,
.node-legend,
.industry-row,
.industry-row > div,
.selected-role-title,
.inspector-title,
.linked-roles {
  display: flex;
  align-items: center;
}

.version-badges,
.graph-source-controls,
.header-actions,
.graph-controls,
.relation-filter,
.node-legend,
.industry-row > div,
.linked-roles {
  flex-wrap: wrap;
  gap: 10px;
}

.graph-source-controls {
  justify-content: space-between;
  gap: 16px;
  margin-top: 14px;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: rgba(56, 189, 248, .035);
}

.graph-selector {
  gap: 12px;
}

.graph-selector .el-select {
  width: min(430px, 55vw);
}

.graph-option-meta {
  margin-left: 18px;
  color: var(--color-text-muted);
  font-size: 12px;
}

.graph-option-kind {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 34px;
  margin-right: 8px;
  padding: 1px 6px;
  border: 1px solid currentColor;
  border-radius: 999px;
  font-size: 10px;
  line-height: 18px;
}

.graph-option-kind.is-role { color: #16c784; }
.graph-option-kind.is-skill { color: #35bdf2; }
.graph-option-kind.is-responsibility { color: #9b6cff; }

.sync-status {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding: 12px 14px;
  border: 1px solid rgba(22, 199, 132, .25);
  border-radius: 10px;
  background: rgba(22, 199, 132, .035);
}

.sync-status > div {
  display: flex;
  justify-content: space-between;
  gap: 12px;
}

.sync-status span {
  font-size: 12px;
}

.catalog-note {
  margin: 10px 2px 0;
  color: var(--color-text-muted);
  font-size: 12px;
  line-height: 1.6;
}

.graph-display-settings,
.technical-details {
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: rgba(255, 255, 255, .02);
}

.graph-display-settings {
  margin-top: 12px;
  padding: 9px 12px;
}

.graph-display-settings summary,
.technical-details summary {
  color: var(--color-text-secondary);
  font-size: 12px;
  font-weight: 650;
  cursor: pointer;
}

.graph-controls {
  justify-content: flex-start;
  margin-top: 12px;
}

.relation-filter {
  margin-top: 12px;
}

.relation-dot,
.node-legend i {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 5px;
  border-radius: 50%;
  box-shadow: 0 0 8px currentColor;
}

.graph-guide {
  justify-content: space-between;
  gap: 16px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
  font-size: 12px;
}

.node-legend span {
  white-space: nowrap;
}

.graph-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(300px, 350px);
  align-items: start;
  gap: 16px;
  min-width: 0;
}

.graph-stage {
  padding: 14px;
  overflow: hidden;
}

.graph-stage.is-nebula {
  border-color: rgba(45, 194, 238, .22);
  background:
    linear-gradient(180deg, rgba(5, 25, 42, .98), rgba(3, 16, 29, .98));
  box-shadow: 0 18px 48px rgba(10, 37, 60, .16);
}

.graph-stage__title {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 18px;
  padding: 2px 4px 14px;
  min-width: 0;
}

.graph-stage__title > div {
  min-width: 0;
}

.graph-stage__title .muted {
  overflow-wrap: anywhere;
}

.graph-stage__actions {
  display: grid;
  justify-items: end;
  gap: 8px;
  max-width: 560px;
  text-align: right;
}

.graph-mode-switch,
.graph-theme-switch {
  display: inline-flex;
  padding: 3px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #f5f7fa;
}

.graph-mode-switch button,
.graph-theme-switch button {
  min-height: 30px;
  padding: 0 12px;
  border: 0;
  border-radius: 6px;
  color: var(--color-text-secondary);
  font-size: 11px;
  background: transparent;
  cursor: pointer;
}

.graph-mode-switch button.active,
.graph-theme-switch button.active {
  color: #ffffff;
  background: linear-gradient(135deg, #0077ff, #7357ff);
  box-shadow: 0 5px 14px rgba(58, 99, 210, .24);
}

.graph-stage.is-nebula .graph-stage__title h3 {
  color: #ecfbff;
}

.graph-stage.is-nebula .graph-stage__title .eyebrow {
  color: #43dcff;
}

.graph-stage.is-nebula .graph-stage__actions > .muted {
  color: #789bb0;
}

.graph-stage.is-nebula .graph-mode-switch {
  border-color: rgba(69, 200, 244, .2);
  background: rgba(4, 20, 35, .78);
}

.graph-stage.is-nebula .graph-theme-switch {
  border-color: rgba(69, 200, 244, .2);
  background: rgba(4, 20, 35, .78);
}

.graph-stage.is-nebula .graph-mode-switch button,
.graph-stage.is-nebula .graph-theme-switch button {
  color: #789db2;
}

.graph-stage.is-nebula .graph-mode-switch button.active,
.graph-stage.is-nebula .graph-theme-switch button.active {
  color: #eaffff;
  background: linear-gradient(135deg, rgba(0, 170, 235, .88), rgba(122, 75, 235, .9));
  box-shadow: 0 0 18px rgba(31, 206, 255, .18);
}

.graph-stage.is-nebula .nebula-fallback {
  border-color: rgba(69, 200, 244, .28);
  color: #9adcf0;
  background: rgba(4, 20, 35, .7);
}

.graph-stage.is-nebula .nebula-fallback:hover {
  border-color: rgba(69, 200, 244, .6);
  color: #eaffff;
  background: rgba(12, 58, 82, .82);
}

.graph-stage.is-nebula-light {
  border-color: rgba(53, 105, 190, .2);
  background:
    linear-gradient(180deg, rgba(249, 252, 255, .98), rgba(239, 246, 255, .98));
  box-shadow: 0 18px 48px rgba(54, 85, 130, .12);
}

.graph-stage.is-nebula-light .graph-stage__title h3 { color: #173b70; }
.graph-stage.is-nebula-light .graph-stage__title .eyebrow { color: #006db5; }
.graph-stage.is-nebula-light .graph-stage__actions > .muted { color: #617c9d; }

.graph-stage.is-nebula-light .graph-mode-switch,
.graph-stage.is-nebula-light .graph-theme-switch {
  border-color: rgba(49, 91, 159, .18);
  background: rgba(230, 239, 250, .86);
}

.graph-stage.is-nebula-light .graph-mode-switch button,
.graph-stage.is-nebula-light .graph-theme-switch button { color: #5b7394; }

.graph-stage.is-nebula-light .graph-mode-switch button.active,
.graph-stage.is-nebula-light .graph-theme-switch button.active {
  color: #ffffff;
  background: linear-gradient(135deg, #087ace, #734ee5);
  box-shadow: 0 5px 15px rgba(67, 82, 185, .22);
}

.graph-stage.is-nebula-light .nebula-fallback {
  border-color: rgba(49, 91, 159, .25);
  color: #315d8f;
  background: rgba(244, 249, 255, .9);
}

.graph-stage__title h3,
.graph-overview h3,
.node-inspector h3 {
  margin: 0;
}

.detail-error {
  margin-bottom: 12px;
}

.responsibility-details {
  display: grid;
  gap: 10px;
  padding-top: 18px;
  border-top: 1px solid var(--color-border);
}

.detail-section-title {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.responsibility-list {
  display: grid;
  gap: 9px;
  max-height: 360px;
  overflow-y: auto;
  padding-right: 3px;
}

.responsibility-list.is-compact {
  max-height: 300px;
}

.responsibility-card {
  padding: 11px 12px;
  border: 1px solid rgba(115, 87, 255, .16);
  border-radius: 10px;
  background: rgba(115, 87, 255, .035);
}

.responsibility-card p {
  margin: 6px 0;
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.65;
}

.responsibility-card small {
  color: var(--color-text-muted);
}

.responsibility-skills {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin: 8px 0;
}

.responsibility-skills button {
  cursor: pointer;
  border: 1px solid #c4d6ef;
  padding: 3px 6px;
  border-radius: 6px;
  color: #1677a6;
  font-size: 11px;
  background: rgba(53, 189, 242, .09);
}

.graph-overview {
  position: sticky;
  top: 16px;
  display: grid;
  gap: 18px;
  min-width: 0;
  max-height: calc(100vh - 112px);
  overflow-y: auto;
}

.selected-role-title {
  justify-content: space-between;
  gap: 12px;
  min-width: 0;
}

.role-definition {
  margin: 10px 0 0;
  color: var(--color-text-secondary);
  line-height: 1.7;
  overflow-wrap: anywhere;
}

.metadata-grid,
.count-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.metadata-grid {
  margin: 0;
}

.role-facts {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.metadata-grid > div,
.count-card,
.evidence-card,
.search-impact {
  padding: 11px 12px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: rgba(255, 255, 255, .025);
}

.metadata-grid dt {
  color: var(--color-text-muted);
  font-size: 11px;
}

.metadata-grid dd {
  margin: 5px 0 0;
  color: var(--color-text-primary);
  font-size: 13px;
  font-weight: 650;
}

.industry-row {
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.industry-row > div {
  justify-content: flex-end;
  min-width: 0;
}

.count-card,
.metadata-grid dd,
.stat-line span,
.stat-line strong,
.role-list small {
  overflow-wrap: anywhere;
}

.count-grid {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.count-card {
  display: grid;
  gap: 4px;
  text-align: center;
}

.count-card strong {
  color: var(--color-primary);
  font-size: 20px;
}

.count-card span {
  color: var(--color-text-muted);
  font-size: 10px;
}

.role-list {
  display: grid;
  gap: 7px;
  min-width: 0;
  max-height: min(56vh, 680px);
  overflow-y: auto;
  padding-right: 4px;
}

.role-list button,
.linked-roles button {
  border: 1px solid rgba(22, 199, 132, .2);
  color: var(--color-text-primary);
  background: rgba(22, 199, 132, .045);
  cursor: pointer;
}

.role-list button {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 9px;
  text-align: left;
}

.role-list button > span {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.role-list button strong {
  font-size: 13px;
  overflow-wrap: anywhere;
}

.role-list button:hover,
.linked-roles button:hover {
  border-color: rgba(22, 199, 132, .65);
  background: rgba(22, 199, 132, .11);
}

.role-list small {
  color: var(--color-text-muted);
  white-space: nowrap;
}

.catalog-pagination {
  justify-content: center;
}

.technical-details {
  padding: 10px 12px;
}

.technical-details .metadata-grid {
  margin-top: 12px;
}

.technical-details dd {
  overflow-wrap: anywhere;
}

.version-history {
  display: grid;
  gap: 9px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
}

.version-history__title,
.version-rollback,
.version-history__list {
  display: flex;
  align-items: center;
}

.version-history__title {
  justify-content: space-between;
  gap: 12px;
}

.version-history__title span,
.version-history p {
  color: var(--color-text-muted);
  font-size: 11px;
}

.version-history p {
  margin: 0;
  line-height: 1.6;
}

.version-rollback {
  align-items: stretch;
  gap: 8px;
}

.version-rollback .el-select { flex: 1; min-width: 0; }

.version-history__list {
  flex-wrap: wrap;
  gap: 6px;
}

.version-history__list > span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 7px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  color: var(--color-text-secondary);
  font-size: 11px;
  background: #ffffff;
}

.version-history__list > span.current {
  border-color: rgba(0, 108, 255, .32);
  color: var(--color-primary);
  background: rgba(0, 108, 255, .06);
}

.version-history__list small { color: var(--color-text-muted); }

.stats-list {
  display: grid;
  gap: 2px;
  margin-top: 8px;
}

.stat-line {
  display: flex;
  justify-content: space-between;
  padding: 9px 0;
  border-bottom: 1px solid var(--color-border);
}

.node-inspector {
  display: grid;
  gap: 10px;
  padding-top: 18px;
  border-top: 1px solid var(--color-border);
}

.node-management {
  display: grid;
  gap: 8px;
  padding: 11px 12px;
  border: 1px solid rgba(0, 108, 255, .18);
  border-radius: 10px;
  background: rgba(0, 108, 255, .035);
}

.node-management__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.node-management small {
  color: var(--color-text-muted);
  line-height: 1.55;
}

.node-edit-form {
  margin-top: 18px;
}

.node-edit-form__row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.node-edit-form :deep(.el-select),
.node-edit-form :deep(.el-input-number) {
  width: 100%;
}

.search-impact {
  display: grid;
  gap: 10px;
  border-color: rgba(56, 189, 248, .26);
  background:
    radial-gradient(circle at 100% 0, rgba(56, 189, 248, .09), transparent 42%),
    rgba(255, 255, 255, .025);
}

.search-impact > p,
.search-impact h3 {
  margin: 0;
}

.impact-group {
  display: grid;
  gap: 7px;
}

.impact-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.impact-chips button {
  padding: 5px 8px;
  border: 1px solid rgba(56, 189, 248, .22);
  border-radius: 7px;
  color: var(--color-text-primary);
  font-size: 12px;
  background: rgba(56, 189, 248, .05);
  cursor: pointer;
}

.impact-chips button:hover {
  border-color: rgba(56, 189, 248, .68);
  background: rgba(56, 189, 248, .12);
}

.inspector-title {
  justify-content: space-between;
  gap: 12px;
}

.linked-roles {
  align-items: flex-start;
}

.linked-roles button {
  padding: 5px 8px;
  border-radius: 7px;
  font-size: 12px;
}

.evidence-card p {
  color: var(--color-text-secondary);
  font-size: 13px;
  line-height: 1.6;
}

.retry-row {
  text-align: center;
}

@media (max-width: 1360px) {
  .graph-workspace {
    grid-template-columns: 1fr;
  }

  .graph-overview {
    max-height: none;
    overflow: visible;
  }

  .role-list {
    max-height: 420px;
  }
}

@media (max-width: 1100px) {
  .graph-workspace {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 1400px) {
  .graph-stage__title {
    align-items: flex-start;
    flex-direction: column;
  }

  .graph-stage__actions {
    justify-items: start;
    max-width: none;
    text-align: left;
  }
}

@media (max-width: 720px) {
  .graph-source-controls,
  .graph-guide,
  .graph-stage__title {
    align-items: flex-start;
    flex-direction: column;
  }

  .graph-stage__actions {
    justify-items: start;
    max-width: none;
    text-align: left;
  }

  .graph-selector {
    align-items: flex-start;
    flex-direction: column;
    width: 100%;
  }

  .graph-selector .el-select {
    width: 100%;
  }

  .count-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.skill-timeline { margin-top: 16px; overflow-wrap: anywhere; }
.skill-timeline h4 { margin: 0 0 8px; }
.skill-timeline-warning { color: #b45309; }
.skill-timeline-version { margin-top: 8px; }
.skill-timeline-version summary { cursor: pointer; }
.skill-timeline-version li { margin: 8px 0; }
.skill-timeline-version li p { margin: 4px 0; }
</style>
