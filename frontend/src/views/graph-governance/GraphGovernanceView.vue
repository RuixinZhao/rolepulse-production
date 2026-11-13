<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import {
  createKnowledgeGraphDraft,
  createKnowledgeGraphItem,
  deleteKnowledgeGraphDraft,
  deleteKnowledgeGraphItem,
  getKnowledgeGraph,
  listKnowledgeGraphs,
  publishKnowledgeGraph,
  updateKnowledgeGraphItem,
  updateKnowledgeGraphRole,
  type KnowledgeGraphCollection,
  type KnowledgeGraphItem,
} from '@/api/graph'
import DataState from '@/components/DataState.vue'
import { useAsync } from '@/composables/useAsync'
import type {
  EducationLevel,
  JobKnowledgeGraph,
  KnowledgeGraphSummary,
} from '@/types/knowledgeGraph'

type FieldControl = 'text' | 'textarea' | 'number' | 'select' | 'date'
type EditorValue = string | number | null

interface FieldOption {
  label: string
  value: string | number
}

interface FieldSpec {
  key: string
  label: string
  control: FieldControl
  required?: boolean
  array?: boolean
  nullable?: boolean
  min?: number
  max?: number
  step?: number
  options?: FieldOption[]
  dynamicOptions?: 'skills' | 'responsibilities'
  placeholder?: string
}

interface CollectionSpec {
  title: string
  description: string
  kind: 'node' | 'relation'
  fields: FieldSpec[]
}

const categoryOptions: FieldOption[] = [
  { label: '编程语言', value: 'programming_language' },
  { label: '框架', value: 'framework' },
  { label: '工具', value: 'tool' },
  { label: '基础知识', value: 'foundation' },
  { label: '领域知识', value: 'domain' },
  { label: '软技能', value: 'soft_skill' },
]

const collectionSpecs: Record<KnowledgeGraphCollection, CollectionSpec> = {
  responsibilities: {
    title: '岗位职责',
    description: '维护岗位承担的核心职责及其证据引用。',
    kind: 'node',
    fields: [
      { key: 'id', label: '职责 ID', control: 'text', placeholder: '留空则自动生成' },
      { key: 'name', label: '职责名称', control: 'text', required: true },
      { key: 'description', label: '职责说明', control: 'textarea', required: true },
      { key: 'evidence_ids', label: '证据 ID', control: 'text', array: true, placeholder: '多个 ID 用逗号或换行分隔' },
    ],
  },
  skills: {
    title: '技能节点',
    description: '维护标准技能名称、别名与技能分类。',
    kind: 'node',
    fields: [
      { key: 'id', label: '技能 ID', control: 'text', placeholder: '留空则自动生成' },
      { key: 'name', label: '技能名称', control: 'text', required: true },
      { key: 'aliases', label: '技能别名', control: 'text', array: true, placeholder: '多个别名用逗号或换行分隔' },
      { key: 'category', label: '技能分类', control: 'select', required: true, options: categoryOptions },
    ],
  },
  evidences: {
    title: '证据节点',
    description: '维护支撑或反对图谱结论的来源与原文摘录。',
    kind: 'node',
    fields: [
      { key: 'id', label: '证据 ID', control: 'text', placeholder: '留空则自动生成' },
      { key: 'source_type', label: '来源类型', control: 'select', required: true, options: [
        { label: '招聘 JD', value: 'jd' }, { label: '行业报告', value: 'report' }, { label: '访谈', value: 'interview' }, { label: '其他', value: 'other' },
      ] },
      { key: 'source_ref', label: '来源标识', control: 'text', required: true },
      { key: 'company', label: '企业名称', control: 'text', nullable: true },
      { key: 'observed_at', label: '观察日期', control: 'date', required: true },
      { key: 'stance', label: '证据立场', control: 'select', required: true, options: [
        { label: '支持', value: 'support' }, { label: '反对', value: 'oppose' },
      ] },
      { key: 'excerpt', label: '原文摘录', control: 'textarea', required: true, placeholder: '最多 200 字' },
      { key: 'confidence', label: '置信度', control: 'number', required: true, min: 0, max: 1, step: 0.01 },
    ],
  },
  requirements: {
    title: '岗位技能要求',
    description: '连接岗位与技能，维护必备级别、权重和证据。',
    kind: 'relation',
    fields: [
      { key: 'id', label: '关系 ID', control: 'text', placeholder: '留空则自动生成' },
      { key: 'skill_id', label: '技能', control: 'select', required: true, dynamicOptions: 'skills' },
      { key: 'required_level', label: '要求等级', control: 'select', required: true, options: [1, 2, 3, 4].map((value) => ({ label: `L${value}`, value })) },
      { key: 'requirement_type', label: '要求类型', control: 'select', required: true, options: [
        { label: '必备', value: 'required' }, { label: '可选', value: 'optional' },
      ] },
      { key: 'weight', label: '技能权重', control: 'number', required: true, min: 0, max: 1, step: 0.05 },
      { key: 'evidence_ids', label: '证据 ID', control: 'text', array: true },
    ],
  },
  prerequisites: {
    title: '技能前置关系',
    description: '定义技能学习和能力形成的先后依赖。',
    kind: 'relation',
    fields: [
      { key: 'id', label: '关系 ID', control: 'text', placeholder: '留空则自动生成' },
      { key: 'from_skill_id', label: '前置技能', control: 'select', required: true, dynamicOptions: 'skills' },
      { key: 'to_skill_id', label: '目标技能', control: 'select', required: true, dynamicOptions: 'skills' },
      { key: 'evidence_ids', label: '证据 ID', control: 'text', array: true },
    ],
  },
  'responsibility-skills': {
    title: '职责技能关系',
    description: '说明每项岗位职责由哪些技能支撑。',
    kind: 'relation',
    fields: [
      { key: 'id', label: '关系 ID', control: 'text', placeholder: '留空则自动生成' },
      { key: 'responsibility_id', label: '岗位职责', control: 'select', required: true, dynamicOptions: 'responsibilities' },
      { key: 'skill_id', label: '技能', control: 'select', required: true, dynamicOptions: 'skills' },
    ],
  },
  'related-roles': {
    title: '相邻岗位关系',
    description: '维护岗位之间的相似、迁移或演化关系。',
    kind: 'relation',
    fields: [
      { key: 'id', label: '关系 ID', control: 'text', placeholder: '留空则自动生成' },
      { key: 'to_role_id', label: '目标岗位 ID', control: 'text', required: true, placeholder: '例如 role_robot_algorithm_engineer' },
      { key: 'relation_type', label: '关系类型', control: 'select', required: true, options: [
        { label: '相似岗位', value: 'similar_to' }, { label: '迁移方向', value: 'transition_to' }, { label: '演化来源', value: 'evolved_from' },
      ] },
      { key: 'similarity', label: '相似度', control: 'number', nullable: true, min: 0, max: 1, step: 0.01 },
      { key: 'note', label: '关系说明', control: 'textarea' },
      { key: 'evidence_ids', label: '证据 ID', control: 'text', array: true },
    ],
  },
}

const nodeCollections: KnowledgeGraphCollection[] = ['responsibilities', 'skills', 'evidences']
const relationCollections: KnowledgeGraphCollection[] = ['requirements', 'prerequisites', 'responsibility-skills', 'related-roles']
const route = useRoute()
const router = useRouter()
const isNarrowScreen = ref(false)
let narrowScreenQuery: MediaQueryList | null = null
const graphCatalog = ref<KnowledgeGraphSummary[]>([])
const selectedGraphId = ref('')
const graph = ref<JobKnowledgeGraph | null>(null)
const activeCollection = ref<KnowledgeGraphCollection>('skills')
const editorVisible = ref(false)
const editorMode = ref<'create' | 'edit'>('create')
const editingItemId = ref('')
const editor = reactive<Record<string, EditorValue>>({})
const saving = ref(false)
const roleSaving = ref(false)
const { status, errorText, run } = useAsync()
const roleForm = reactive({
  name: '',
  definition: '',
  experience_years_min: null as number | null,
  experience_years_max: null as number | null,
  education_min: null as EducationLevel | null,
  industriesText: '',
})

const currentSpec = computed(() => collectionSpecs[activeCollection.value])
const isDraft = computed(() => graph.value?.version_meta.status === 'draft')
const currentItems = computed<KnowledgeGraphItem[]>(() => {
  const value = graph.value
  if (!value) return []
  switch (activeCollection.value) {
    case 'responsibilities': return value.responsibilities
    case 'skills': return value.skills
    case 'requirements': return value.requirements
    case 'prerequisites': return value.prerequisites
    case 'responsibility-skills': return value.responsibility_skills
    case 'related-roles': return value.related_roles
    case 'evidences': return value.evidences
    default: return []
  }
})

const graphMetrics = computed(() => {
  const value = graph.value
  if (!value) return []
  return [
    { label: '职责节点', value: value.responsibilities.length },
    { label: '技能节点', value: value.skills.length },
    { label: '关系总数', value: value.requirements.length + value.prerequisites.length + value.responsibility_skills.length + value.related_roles.length },
    { label: '证据节点', value: value.evidences.length },
  ]
})

function recordOf(item: KnowledgeGraphItem): Record<string, unknown> {
  return item as unknown as Record<string, unknown>
}

function splitValues(value: EditorValue): string[] {
  return String(value ?? '').split(/\n|,|，|、/).map((item) => item.trim()).filter(Boolean)
}

function itemTitle(item: KnowledgeGraphItem) {
  const record = recordOf(item)
  if (typeof record.name === 'string') return record.name
  if (typeof record.skill_id === 'string') {
    const skill = graph.value?.skills.find((value) => value.id === record.skill_id)
    return skill?.name ?? record.skill_id
  }
  if (typeof record.source_ref === 'string') return record.source_ref
  if (typeof record.to_role_id === 'string') return record.to_role_id
  return String(record.id ?? '未命名条目')
}

function itemDetail(item: KnowledgeGraphItem) {
  const record = recordOf(item)
  if (typeof record.description === 'string') return record.description
  if (typeof record.excerpt === 'string') return record.excerpt
  if (typeof record.responsibility_id === 'string') return `${record.responsibility_id} → ${record.skill_id}`
  if (typeof record.from_skill_id === 'string') return `${record.from_skill_id} → ${record.to_skill_id}`
  if (typeof record.requirement_type === 'string') return `${record.requirement_type} · 权重 ${record.weight}`
  if (typeof record.relation_type === 'string') return `${record.relation_type} · ${record.note ?? ''}`
  return String(record.category ?? '')
}

function fieldOptions(field: FieldSpec): FieldOption[] {
  if (field.dynamicOptions === 'skills') {
    return graph.value?.skills.map((item) => ({ label: item.name, value: item.id })) ?? []
  }
  if (field.dynamicOptions === 'responsibilities') {
    return graph.value?.responsibilities.map((item) => ({ label: item.name, value: item.id })) ?? []
  }
  return field.options ?? []
}

function syncRoleForm() {
  const role = graph.value?.role
  if (!role) return
  roleForm.name = role.name
  roleForm.definition = role.definition
  roleForm.experience_years_min = role.experience_years_min
  roleForm.experience_years_max = role.experience_years_max
  roleForm.education_min = role.education_min
  roleForm.industriesText = role.industries.join('、')
}

async function loadGraph(graphId: string) {
  selectedGraphId.value = graphId
  graph.value = await getKnowledgeGraph(graphId)
  syncRoleForm()
  await router.replace({ query: { ...route.query, graph: graphId } })
  return graph.value
}

async function loadWorkspace(preferredGraphId?: string) {
  await run(async () => {
    const catalog = await listKnowledgeGraphs()
    graphCatalog.value = catalog.items
    const requested = preferredGraphId || (typeof route.query.graph === 'string' ? route.query.graph : '')
    const graphId = catalog.items.some((item) => item.graph_id === requested)
      ? requested
      : catalog.items[0]?.graph_id ?? ''
    if (graphId) await loadGraph(graphId)
    else graph.value = null
    return catalog.items
  })
}

async function handleGraphChange(graphId: string) {
  await run(() => loadGraph(graphId))
}

function resetEditor() {
  Object.keys(editor).forEach((key) => delete editor[key])
  editingItemId.value = ''
}

function openCreate() {
  resetEditor()
  editorMode.value = 'create'
  for (const field of currentSpec.value.fields) {
    if (field.control === 'number') editor[field.key] = field.nullable ? null : (field.min ?? 0)
    else editor[field.key] = ''
  }
  if (activeCollection.value === 'skills') editor.category = 'domain'
  if (activeCollection.value === 'requirements') {
    editor.required_level = 2
    editor.requirement_type = 'required'
    editor.weight = 0.8
  }
  if (activeCollection.value === 'evidences') {
    editor.source_type = 'jd'
    editor.stance = 'support'
    editor.confidence = 0.8
    editor.observed_at = new Date().toISOString().slice(0, 10)
  }
  editorVisible.value = true
}

function openEdit(item: KnowledgeGraphItem) {
  resetEditor()
  editorMode.value = 'edit'
  const record = recordOf(item)
  editingItemId.value = String(record.id)
  for (const field of currentSpec.value.fields) {
    const value = record[field.key]
    editor[field.key] = Array.isArray(value) ? value.join('、') : (value as EditorValue ?? '')
  }
  editorVisible.value = true
}

function buildEditorPayload() {
  const payload: Record<string, unknown> = {}
  for (const field of currentSpec.value.fields) {
    const value = editor[field.key]
    if (field.required && (value === '' || value === null)) {
      throw new Error(`请填写${field.label}`)
    }
    if (field.array) payload[field.key] = splitValues(value)
    else if (field.nullable && value === '') payload[field.key] = null
    else if (field.key !== 'id' || value) payload[field.key] = value
  }
  return payload
}

async function saveItem() {
  if (!graph.value) return
  let payload: Record<string, unknown>
  try {
    payload = buildEditorPayload()
  } catch (error) {
    ElMessage.warning(error instanceof Error ? error.message : '请检查表单')
    return
  }
  saving.value = true
  try {
    graph.value = editorMode.value === 'create'
      ? await createKnowledgeGraphItem(graph.value.graph_id, activeCollection.value, payload)
      : await updateKnowledgeGraphItem(graph.value.graph_id, activeCollection.value, editingItemId.value, payload)
    syncRoleForm()
    editorVisible.value = false
    ElMessage.success(editorMode.value === 'create' ? '图谱条目已新增' : '图谱条目已更新')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '保存失败')
  } finally {
    saving.value = false
  }
}

async function removeItem(item: KnowledgeGraphItem) {
  if (!graph.value) return
  const record = recordOf(item)
  await ElMessageBox.confirm(
    `确定删除“${itemTitle(item)}”吗？删除技能或职责会同时清理其关联关系；被引用的证据需先移除引用。`,
    '删除图谱条目',
    { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
  )
  try {
    graph.value = await deleteKnowledgeGraphItem(
      graph.value.graph_id,
      activeCollection.value,
      String(record.id),
    )
    ElMessage.success('图谱条目已删除')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '删除失败')
  }
}

async function saveRole() {
  if (!graph.value) return
  roleSaving.value = true
  try {
    graph.value = await updateKnowledgeGraphRole(graph.value.graph_id, {
      name: roleForm.name,
      definition: roleForm.definition,
      experience_years_min: roleForm.experience_years_min,
      experience_years_max: roleForm.experience_years_max,
      education_min: roleForm.education_min,
      industries: splitValues(roleForm.industriesText),
    })
    syncRoleForm()
    ElMessage.success('岗位定义已更新')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '岗位定义保存失败')
  } finally {
    roleSaving.value = false
  }
}

async function createDraft() {
  if (!graph.value) return
  try {
    const draft = await createKnowledgeGraphDraft(graph.value.graph_id)
    await loadWorkspace(draft.graph_id)
    ElMessage.success(`已创建可编辑草稿 ${draft.graph_id}`)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '草稿创建失败')
  }
}

async function publishDraft() {
  if (!graph.value) return
  await ElMessageBox.confirm(
    '发布后该版本将变为只读，并同步写入岗位库、匹配和成长路径。',
    '发布图谱版本',
    { type: 'warning', confirmButtonText: '确认发布', cancelButtonText: '取消' },
  )
  try {
    const published = await publishKnowledgeGraph(graph.value.graph_id)
    await loadWorkspace(published.graph.graph_id)
    if (published.warnings.length) ElMessage.warning(published.warnings.join('；'))
    else ElMessage.success(`知识图谱已发布并入库：${published.catalog.job_id}`)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '发布失败')
  }
}

async function removeDraft() {
  if (!graph.value) return
  await ElMessageBox.confirm('删除后草稿修改不可恢复，已发布版本不受影响。', '删除图谱草稿', {
    type: 'warning', confirmButtonText: '删除草稿', cancelButtonText: '取消',
  })
  try {
    await deleteKnowledgeGraphDraft(graph.value.graph_id)
    await loadWorkspace()
    ElMessage.success('图谱草稿已删除')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '草稿删除失败')
  }
}

function handleNarrowScreenChange(event: MediaQueryListEvent) {
  isNarrowScreen.value = event.matches
}

onMounted(() => {
  narrowScreenQuery = window.matchMedia('(max-width: 800px)')
  isNarrowScreen.value = narrowScreenQuery.matches
  narrowScreenQuery.addEventListener('change', handleNarrowScreenChange)
  void loadWorkspace()
})

onBeforeUnmount(() => {
  narrowScreenQuery?.removeEventListener('change', handleNarrowScreenChange)
})
</script>

<template>
  <div class="governance-page" data-testid="graph-governance">
    <section class="governance-toolbar">
      <div class="graph-selector">
        <span>治理对象</span>
        <el-select v-model="selectedGraphId" filterable data-testid="governance-graph-select" @change="handleGraphChange">
          <el-option v-for="item in graphCatalog" :key="item.graph_id" :value="item.graph_id" :label="`${item.role_name} · v${item.content_version} · ${item.status === 'draft' ? '草稿' : '已发布'}`" />
        </el-select>
      </div>
      <div v-if="graph" class="version-actions">
        <el-tag :type="isDraft ? 'warning' : 'success'">{{ isDraft ? '可编辑草稿' : '已发布只读' }}</el-tag>
        <el-button v-if="!isDraft" type="primary" :icon="'DocumentAdd'" data-testid="create-graph-draft" @click="createDraft">创建新草稿版本</el-button>
        <el-button v-if="isDraft" type="success" :icon="'Promotion'" data-testid="publish-graph" @click="publishDraft">发布版本</el-button>
        <el-tooltip v-if="isDraft" content="删除当前草稿" placement="bottom">
          <el-button type="danger" plain :icon="'Delete'" data-testid="delete-graph-draft" @click="removeDraft" />
        </el-tooltip>
      </div>
    </section>

    <DataState :status="status" :error-text="errorText" retryable @retry="loadWorkspace()">
      <template v-if="graph">
        <el-alert v-if="graph.graph_id.startsWith('application_') && isDraft" type="warning" :closable="false" show-icon title="岗位申请生成的草稿：申请人陈述和数量尚未核实，请补充证据、确认技能要求与职责—技能关系。" />
        <section class="graph-overview">
          <div>
            <span class="eyebrow">KNOWLEDGE GRAPH GOVERNANCE</span>
            <h2>{{ graph.role.name }}</h2>
            <p>{{ graph.role.definition }}</p>
            <small>{{ graph.graph_id }} · 基于 {{ graph.version_meta.based_on ?? '初始版本' }}</small>
          </div>
          <div class="overview-metrics">
            <article v-for="item in graphMetrics" :key="item.label">
              <span>{{ item.label }}</span>
              <strong>{{ item.value }}</strong>
            </article>
          </div>
        </section>

        <section v-if="graph.market_observations?.length" class="role-editor" data-testid="graph-market-observations">
          <div class="section-title"><div><h3>市场需求观测</h3><p>基于招聘数据的演化指标，与岗位要求权重分开保存；每条观测关联原始招聘记录。</p></div></div>
          <details v-for="observation in graph.market_observations" :key="observation.candidate_id">
            <summary>{{ graph.skills.find(skill => skill.id === observation.skill_id)?.name || observation.skill_id }} · {{ observation.change_kind === 'add' ? '新增信号' : observation.change_kind === 'enhance' ? '增强' : '减弱' }} · {{ Math.round(observation.score_before * 100) }}% → {{ Math.round(observation.score_after * 100) }}% · 置信度 {{ Math.round(observation.confidence * 100) }}%</summary>
            <p>统计窗口：{{ observation.previous_start }} 至 {{ observation.previous_end }} → {{ observation.current_start }} 至 {{ observation.current_end }}；算法 {{ observation.algorithm_version }}</p>
            <p v-for="evidence in graph.evidences.filter(item => observation.evidence_ids.includes(item.id))" :key="evidence.id">{{ evidence.company }} · {{ evidence.observed_at }} · {{ evidence.source_ref }}：{{ evidence.excerpt }}</p>
          </details>
        </section>

        <section class="governance-content">
          <aside class="governance-nav">
            <p>节点治理</p>
            <button v-for="collection in nodeCollections" :key="collection" type="button" :class="{ active: activeCollection === collection }" @click="activeCollection = collection">
              <span>{{ collectionSpecs[collection].title }}</span>
            </button>
            <p>关系治理</p>
            <button v-for="collection in relationCollections" :key="collection" type="button" :class="{ active: activeCollection === collection }" @click="activeCollection = collection">
              <span>{{ collectionSpecs[collection].title }}</span>
            </button>
          </aside>

          <div class="governance-main">
            <section class="role-editor">
              <div class="section-title">
                <div><h3>岗位定义</h3><p>岗位 ID 与版本号由系统维护，发布版本不可直接修改。</p></div>
                <el-button type="primary" plain :disabled="!isDraft" :loading="roleSaving" data-testid="save-graph-role" @click="saveRole">保存岗位定义</el-button>
              </div>
              <el-form label-position="top" class="role-form">
                <el-form-item label="岗位名称"><el-input v-model="roleForm.name" :disabled="!isDraft" /></el-form-item>
                <el-form-item label="最低学历">
                  <el-select v-model="roleForm.education_min" :disabled="!isDraft" clearable>
                    <el-option label="不限" value="none" /><el-option label="大专" value="associate" /><el-option label="本科" value="bachelor" /><el-option label="硕士" value="master" /><el-option label="博士" value="phd" />
                  </el-select>
                </el-form-item>
                <el-form-item label="最低经验"><el-input-number v-model="roleForm.experience_years_min" :disabled="!isDraft" :min="0" /></el-form-item>
                <el-form-item label="最高经验"><el-input-number v-model="roleForm.experience_years_max" :disabled="!isDraft" :min="0" /></el-form-item>
                <el-form-item label="应用行业" class="wide"><el-input v-model="roleForm.industriesText" :disabled="!isDraft" placeholder="多个行业用逗号分隔" /></el-form-item>
                <el-form-item label="岗位定义" class="wide"><el-input v-model="roleForm.definition" :disabled="!isDraft" type="textarea" :rows="3" /></el-form-item>
              </el-form>
            </section>

            <section class="collection-editor">
              <div class="section-title">
                <div><h3>{{ currentSpec.title }}</h3><p>{{ currentSpec.description }}</p></div>
                <el-button type="primary" :icon="'Plus'" :disabled="!isDraft" data-testid="create-graph-item" @click="openCreate">新增{{ currentSpec.kind === 'node' ? '节点' : '关系' }}</el-button>
              </div>
              <el-table :data="currentItems" empty-text="当前集合暂无数据" data-testid="graph-governance-table">
                <el-table-column label="名称 / 对象" min-width="190" show-overflow-tooltip><template #default="{ row }">{{ itemTitle(row) }}</template></el-table-column>
                <el-table-column v-if="!isNarrowScreen" label="说明" min-width="260"><template #default="{ row }"><span class="item-detail">{{ itemDetail(row) }}</span></template></el-table-column>
                <el-table-column v-if="!isNarrowScreen" prop="id" label="ID" min-width="190" />
                <el-table-column label="操作" width="92">
                  <template #default="{ row }">
                    <div class="row-actions">
                      <el-tooltip content="编辑条目" placement="top">
                        <el-button text type="primary" :icon="'EditPen'" :disabled="!isDraft" @click="openEdit(row)" />
                      </el-tooltip>
                      <el-tooltip content="删除条目" placement="top">
                        <el-button text type="danger" :icon="'Delete'" :disabled="!isDraft" @click="removeItem(row)" />
                      </el-tooltip>
                    </div>
                  </template>
                </el-table-column>
              </el-table>
            </section>
          </div>
        </section>
      </template>
    </DataState>

    <el-drawer v-model="editorVisible" :title="`${editorMode === 'create' ? '新增' : '编辑'}${currentSpec.title}`" size="520px">
      <el-form label-position="top" data-testid="graph-item-form">
        <el-form-item v-for="field in currentSpec.fields" :key="field.key" :label="field.label" :required="field.required">
          <el-input v-if="field.control === 'text'" v-model="editor[field.key]" :data-testid="`graph-field-${field.key}`" :disabled="editorMode === 'edit' && field.key === 'id'" :placeholder="field.placeholder" />
          <el-input v-else-if="field.control === 'textarea'" v-model="editor[field.key]" :data-testid="`graph-field-${field.key}`" type="textarea" :rows="4" :placeholder="field.placeholder" />
          <el-input-number v-else-if="field.control === 'number'" v-model="editor[field.key]" :data-testid="`graph-field-${field.key}`" :min="field.min" :max="field.max" :step="field.step" />
          <el-select v-else-if="field.control === 'select'" v-model="editor[field.key]" :data-testid="`graph-field-${field.key}`" filterable clearable>
            <el-option v-for="option in fieldOptions(field)" :key="String(option.value)" :label="option.label" :value="option.value" />
          </el-select>
          <el-date-picker v-else v-model="editor[field.key]" type="date" value-format="YYYY-MM-DD" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" data-testid="save-graph-item" @click="saveItem">保存</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.governance-page { display: grid; gap: 16px; }
.governance-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 18px; padding: 14px 18px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; }
.graph-selector { display: flex; align-items: center; gap: 12px; min-width: 0; }
.graph-selector > span { color: var(--color-text-secondary); font-size: 13px; white-space: nowrap; }
.graph-selector .el-select { width: min(460px, 50vw); }
.version-actions { display: flex; align-items: center; gap: 10px; }
.graph-overview { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 24px; padding: 24px 26px; border: 1px solid #dfe8f5; border-radius: 8px; background: linear-gradient(115deg, #f4f9ff, #fff 62%); }
.graph-overview h2 { margin: 5px 0 8px; color: var(--color-text-primary); font-size: 24px; letter-spacing: 0; }
.graph-overview p { max-width: 800px; margin: 0; color: var(--color-text-secondary); line-height: 1.65; }
.graph-overview small { display: block; margin-top: 10px; color: #8491a5; }
.overview-metrics { display: grid; grid-template-columns: repeat(2, 112px); gap: 9px; }
.overview-metrics article { padding: 12px; border: 1px solid #e3ebf6; border-radius: 7px; background: rgb(255 255 255 / 85%); }
.overview-metrics span,
.overview-metrics strong { display: block; }
.overview-metrics span { color: #718096; font-size: 12px; }
.overview-metrics strong { margin-top: 3px; color: #172b4d; font-size: 22px; }
.governance-content { display: grid; grid-template-columns: 196px minmax(0, 1fr); min-height: 580px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; overflow: hidden; }
.governance-nav { padding: 14px 10px; border-right: 1px solid var(--color-border); background: #f8fafc; }
.governance-nav p { margin: 18px 10px 7px; color: #98a2b3; font-size: 11px; text-transform: uppercase; }
.governance-nav button { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 38px; padding: 8px 10px; border: 0; border-radius: 6px; color: #52627a; background: transparent; text-align: left; cursor: pointer; }
.governance-nav button:hover { background: #eef5ff; }
.governance-nav button.active { color: #005bd6; background: #e9f3ff; font-weight: 600; }
.governance-main { min-width: 0; padding: 20px; background: #fbfcfe; }
.role-editor,
.collection-editor { padding: 19px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; }
.collection-editor { margin-top: 15px; }
.section-title { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 15px; }
.section-title h3,
.section-title p { margin: 0; }
.section-title h3 { color: var(--color-text-primary); font-size: 17px; }
.section-title p { margin-top: 4px; color: var(--color-text-secondary); font-size: 13px; }
.role-form { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0 12px; }
.role-form .wide { grid-column: span 2; }
.role-form :deep(.el-select),
.role-form :deep(.el-input-number),
.el-drawer :deep(.el-select),
.el-drawer :deep(.el-input-number),
.el-drawer :deep(.el-date-editor) { width: 100%; }
.item-detail { display: block; max-width: 520px; color: var(--color-text-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.row-actions { display: flex; align-items: center; gap: 2px; }
.row-actions :deep(.el-button + .el-button) { margin-left: 0; }
@media (max-width: 1100px) {
  .graph-overview { grid-template-columns: 1fr; }
  .overview-metrics { grid-template-columns: repeat(4, minmax(100px, 1fr)); }
  .role-form { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 800px) {
  .governance-toolbar { align-items: stretch; flex-direction: column; }
  .graph-selector { align-items: stretch; flex-direction: column; }
  .graph-selector .el-select { width: 100%; }
  .version-actions { flex-wrap: wrap; }
  .governance-content { grid-template-columns: 1fr; }
  .governance-nav { display: flex; gap: 6px; overflow-x: auto; border-right: 0; border-bottom: 1px solid var(--color-border); }
  .governance-nav p { display: none; }
  .governance-nav button { flex: 0 0 auto; width: auto; }
  .overview-metrics { grid-template-columns: repeat(2, minmax(100px, 1fr)); }
  .role-form { grid-template-columns: 1fr; }
  .role-form .wide { grid-column: auto; }
}
</style>
