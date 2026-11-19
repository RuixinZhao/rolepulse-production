<script setup lang="ts">
import { taskProgressLabel } from '@/utils/modelBrand'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import {
  planSelectedSkill, createKnowledgeGraphSyncTask, deleteKnowledgeGraphNode,
  getKnowledgeGraph, listKnowledgeGraphs, listKnowledgeGraphSyncTasks,
  searchKnowledgeGraph, updateKnowledgeGraphNode,
  executeGraphAgent, planGraphAgent, type GraphAgentPlan,
} from '@/api/graph'
import { useAppStore } from '@/stores/app'
import { useBackgroundTask, useTaskSubmission } from '@/composables/useBackgroundTask'
import { useBackgroundTaskStore, taskIsActive } from '@/stores/backgroundTasks'
import type { JobKnowledgeGraph, KnowledgeGraphSearchMatch, KnowledgeGraphSummary, SkillCategory } from '@/types/knowledgeGraph'

const appStore = useAppStore()
const prompt = ref('')
const plan = ref<GraphAgentPlan | null>(null)
const isAdmin = computed(() => appStore.activeRole === 'admin')
const catalog = ref<KnowledgeGraphSummary[]>([])
const graphId = ref('')
const graph = ref<JobKnowledgeGraph | null>(null)
const keyword = ref('')
const matches = ref<KnowledgeGraphSearchMatch[]>([])
const searched = ref(false)
const selectedNode = ref('')
const newName = ref('')
const skillName = ref('')
const category = ref<SkillCategory>('domain')
const busy = ref(false)
const loadingCatalog = ref(false)
const error = ref('')
const result = ref('')
const warnings = ref<string[]>([])
const background = useBackgroundTaskStore()
const submitTask = useTaskSubmission()
const task = useBackgroundTask('graph')
const latestBuild = computed(() => background.latest('graph'))
const historicalBuild = computed(() => Boolean(task.value && latestBuild.value && task.value.task_id !== latestBuild.value.task_id))
const syncing = computed(() => Boolean(background.submitting.graph) || Boolean(latestBuild.value && taskIsActive(latestBuild.value.status)))
const buildStatus = { queued: '排队中', running: '构建中', succeeded: '已完成', partial: '部分完成', failed: '失败' } as const
function buildTime(value: string) {
  const time = new Date(value)
  return Number.isNaN(time.getTime()) ? '' : time.toLocaleString('zh-CN', { hour12: false })
}

const nodes = computed(() => graph.value ? [
  { id: graph.value.role.id, name: graph.value.role.name, kind: '岗位' },
  ...graph.value.responsibilities.map((item) => ({ id: item.id, name: item.name, kind: '职责' })),
  ...graph.value.skills.map((item) => ({ id: item.id, name: item.name, kind: '技能' })),
] : [])
const selected = computed(() => nodes.value.find((item) => item.id === selectedNode.value))
const requirement = computed(() => graph.value?.requirements.find(edge => edge.skill_id === selectedNode.value))
const weight = ref(0)
watch(requirement, edge => { weight.value = edge?.weight ?? 0 })
const preview = ref<HTMLElement | null>(null)
const inspector = ref<HTMLElement | null>(null)
const page = ref(1)
watch(plan, () => { page.value = 1 })
const visibleTargets = computed(() => plan.value?.targets?.slice((page.value - 1) * 10, page.value * 10) ?? [])
const evidence = computed(() => {
  const current = graph.value
  if (!current || !selected.value) return []
  const ids = new Set([
    ...current.responsibilities.filter((item) => item.id === selectedNode.value).flatMap((item) => item.evidence_ids),
    ...current.requirements.filter((item) => item.skill_id === selectedNode.value || current.role.id === selectedNode.value).flatMap((item) => item.evidence_ids),
  ])
  return current.evidences.filter((item) => ids.has(item.id))
})

async function loadCatalog(preferred = '') {
  loadingCatalog.value = true
  try {
    catalog.value = (await listKnowledgeGraphs()).items
    const next = catalog.value.find((item) => item.graph_id === preferred)?.graph_id ?? catalog.value[0]?.graph_id ?? ''
    graphId.value = next
    graph.value = null
    graph.value = next ? await getKnowledgeGraph(next) : null
    selectedNode.value = ''
  } finally { loadingCatalog.value = false }
}
async function run(action: () => Promise<void>) {
  busy.value = true
  error.value = ''
  result.value = ''
  warnings.value = []
  try { await action() } catch (reason) { error.value = reason instanceof Error ? reason.message : '操作失败，请重试' } finally { busy.value = false }
}
async function prepareAgent() {
  plan.value = null
  if (!prompt.value.trim()) { error.value = '请输入想要执行的图谱操作'; return }
  const text = prompt.value.trim()
  const contextual = /(?:当前|这个|选中的?|该)岗位/.test(text) && /权重|占比|比重|份额|占多少/.test(text)
  await run(async () => {
    plan.value = contextual && graph.value ? await planGraphAgent(text, graph.value.role.id) : await planGraphAgent(text)
  })
}
async function checkSelectedWeights() {
  const current = graph.value
  if (!current) return
  plan.value = null
  const question = '查看当前岗位的技能权重占比'
  prompt.value = question
  await run(async () => {
    plan.value = await planGraphAgent(question, current.role.id)
    await nextTick()
    preview.value?.scrollIntoView?.({ block: 'center' })
  })
}
async function confirmAgent() {
  if (!plan.value?.token) return
  const token = plan.value.token
  plan.value = null
  await run(async () => {
    const changed = await executeGraphAgent(token)
    result.value = `操作完成：已生成草稿 ${changed.graph_id}，原版本 ${changed.previous_graph_id} 保留。`
    warnings.value = changed.warnings
    try { await loadCatalog(changed.graph_id); selectedNode.value = changed.node_id ?? '' } catch { warnings.value.push('草稿已保存，但列表刷新失败，请刷新页面。') }
  })
}
onMounted(() => { void run(async () => {
  await loadCatalog()
  if (!isAdmin.value) return
  // Recover the server's graph jobs even when this browser did not create them.
  const owner = background.owner
  const recent = await listKnowledgeGraphSyncTasks()
  if (background.owner !== owner || !isAdmin.value) return
  for (const item of [...recent.items].reverse()) background.track('graph', item)
}) })
watch(() => task.value?.status, (status, previous) => {
  if (status && previous && !taskIsActive(status) && taskIsActive(previous)) {
    void run(() => loadCatalog(graphId.value))
  }
})
async function selectGraph(id: string) {
  graphId.value = id
  graph.value = null
  selectedNode.value = ''
  newName.value = ''
  if (plan.value?.token) plan.value = null
  await run(async () => {
    const loaded = await getKnowledgeGraph(id)
    if (graphId.value === id) graph.value = loaded
  })
}
async function locate(id: string, sourceIds: string[]) {
  await selectGraph(id)
  if (graph.value?.graph_id !== id) return
  selectedNode.value = sourceIds.find(n => nodes.value.some(node => node.id === n)) ?? ''
  result.value = `已打开 ${graph.value.role.name} 的图谱 ${id}`
  await nextTick()
  inspector.value?.scrollIntoView?.({ block: 'start' })
}
async function search() {
  if (!keyword.value.trim()) { error.value = '请输入岗位、技能或职责关键词'; return }
  await run(async () => { matches.value = (await searchKnowledgeGraph(keyword.value.trim())).matches; searched.value = true })
}
async function openMatch(item: KnowledgeGraphSearchMatch, graphId: string) {
  await locate(graphId, item.source_ids_by_graph?.[graphId] ?? (item.graph_ids.length === 1 ? item.source_ids : []))
}
async function startSync(forceRebuild = false) {
  if (!isAdmin.value || syncing.value) return
  if (forceRebuild) {
    try {
      await ElMessageBox.confirm('本次会为每个候选岗位调用模型，按用量计费。生成的草稿供专家审核。', '重新构建全部岗位图谱', {
        confirmButtonText: '重新构建全部',
        cancelButtonText: '取消',
      })
    } catch { return }
  }
  if (!isAdmin.value || syncing.value) return
  await run(async () => {
    const created = await submitTask('graph', () => createKnowledgeGraphSyncTask(forceRebuild))
    if (created) result.value = '已启动治理数据图谱构建任务，可在后台任务中持续查看。'
  })
}
async function showMutation(changed: Awaited<ReturnType<typeof updateKnowledgeGraphNode>>) {
  graph.value = changed.graph
  graphId.value = changed.graph_id
  warnings.value = changed.warnings
  try {
    catalog.value = (await listKnowledgeGraphs()).items
  } catch {
    warnings.value = [...warnings.value, '草稿已保存，但图谱列表刷新失败，请稍后刷新页面。']
  }
}
async function renameNode() {
  if (!graph.value || !selected.value || !newName.value.trim()) { error.value = '请选择节点并填写新名称'; return }
  const current = graph.value
  const node = selected.value
  try { await ElMessageBox.confirm(`将“${node.name}”更名为“${newName.value.trim()}”，并生成新的草稿版本。`, '确认修改', { type: 'warning' }) } catch { return }
  await run(async () => {
    const changed = await updateKnowledgeGraphNode(current.graph_id, node.id, { name: newName.value.trim() })
    await showMutation(changed)
    selectedNode.value = changed.node_id
    result.value = `已生成草稿 ${changed.graph_id}，原版本 ${changed.previous_graph_id} 保留。`
    newName.value = ''
  })
}
async function deleteNode() {
  if (!graph.value || !selected.value) { error.value = '请选择要删除的节点'; return }
  const current = graph.value
  const node = selected.value
  try { await ElMessageBox.confirm(`删除“${node.name}”及其相关关系，并生成草稿；原版本保留。岗位节点暂不支持删除。`, '确认删除', { type: 'warning', confirmButtonText: '确认删除' }) } catch { return }
  await run(async () => {
    const changed = await deleteKnowledgeGraphNode(current.graph_id, node.id)
    await showMutation(changed)
    selectedNode.value = ''
    result.value = `已生成草稿 ${changed.graph_id}，清理 ${changed.affected_relation_count} 条关联；原版本 ${changed.previous_graph_id} 保留。`
  })
}
async function previewSkill(action: 'add_skill' | 'update_weight') {
  if (!isAdmin.value || !graph.value) return
  const graph_id = graph.value.graph_id
  const input = action === 'add_skill'
    ? { action, graph_id, name: skillName.value.trim(), category: category.value }
    : { action, graph_id, node_id: selectedNode.value, weight: weight.value }
  plan.value = null
  await run(async () => {
    plan.value = await planSelectedSkill(input)
    await nextTick()
    preview.value?.scrollIntoView?.({ block: 'center' })
  })
}
</script>

<template>
  <div class="agent-page" data-testid="graph-agent">
    <header class="intro"><div><span class="eyebrow">GRAPH OPERATIONS</span><h2>图谱 Agent 工作台</h2><p>查询岗位、技能和关联证据，查看图谱版本。</p></div><RouterLink to="/graph">打开全景图谱 →</RouterLink></header>
    <section class="panel" data-testid="agent-natural-language"><div class="heading"><span>AI</span><div><h3>用自然语言操作图谱</h3><p>可查询岗位、技能、职责、证据和版本；专家管理员可新增、删除、更名、调整权重及回退版本。</p></div></div>
      <el-input v-model="prompt" type="textarea" :rows="3" maxlength="1000" show-word-limit placeholder="例如：后端工程师的技能权重各占多少？后端工程师的 Python 权重占比是多少？" data-testid="agent-prompt" @input="plan = null" />
      <div class="agent-actions"><el-button type="primary" :loading="busy" data-testid="agent-plan" @click="prepareAgent">理解并处理</el-button><small v-if="!isAdmin">查询可用；写操作需要专家管理员身份</small></div>
      <div v-if="plan" ref="preview" class="plan" data-testid="agent-plan-preview"><strong>{{ plan.description }}</strong>
        <div
          v-if="plan.weight_breakdown"
          class="weight-results"
          data-testid="agent-weight-results"
        >
          <p>本岗位共 {{ plan.weight_breakdown.requirement_count }} 项技能要求，权重合计 {{ plan.weight_breakdown.total_weight.toLocaleString('zh-CN', { maximumFractionDigits: 8 }) }}。占比按该技能权重除以岗位全部技能要求权重之和计算。</p>
          <p v-if="!plan.weight_breakdown.total_weight">
            当前权重合计为零，无法计算占比。
          </p>
          <div class="weight-table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">技能</th>
                  <th scope="col">权重</th>
                  <th scope="col">岗位内占比</th>
                  <th scope="col">证据</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in plan.weight_breakdown.skills" :key="row.skill_id">
                  <th scope="row">{{ row.name }}</th>
                  <td>{{ row.weight }}</td>
                  <td>{{ row.share == null ? '—' : (row.share * 100).toFixed(2) + '%' }}</td>
                  <td>
                    <el-button
                      v-if="row.evidence_ids.length"
                      link
                      type="primary"
                      :aria-label="'查看' + row.name + '的证据'"
                      data-testid="agent-weight-evidence"
                      @click="locate(plan.weight_breakdown.graph_id, [row.skill_id])"
                    >
                      {{ row.evidence_ids.length }} 条
                    </el-button>
                    <span v-else>暂无</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <p v-for="item in plan.details" :key="item">{{ item }}</p><div v-if="visibleTargets.length" class="matches">
        <button v-for="hit in visibleTargets" :key="hit.graph_id + hit.node_id" type="button" data-testid="agent-related-role" @click="locate(hit.graph_id, [hit.node_id])"><strong>{{ hit.label }} · {{ hit.skill }}</strong><small>v{{ hit.version }} · {{ hit.status === 'draft' ? '草稿' : '已发布' }} · {{ hit.requirement_type === 'required' ? '必备' : '可选' }} · 权重 {{ hit.weight }} · {{ hit.evidence_count }} 条证据 →</small></button>
        <el-pagination v-if="(plan.targets?.length ?? 0) > 10" v-model:current-page="page" :page-size="10" :total="plan.targets?.length" layout="prev, pager, next" />
      </div><small>{{ plan.source }}<template v-if="plan.token"> · 计划 10 分钟内有效</template></small><div class="agent-actions"><el-button v-if="plan.token" type="primary" :loading="busy" data-testid="agent-execute" @click="confirmAgent">确认执行</el-button><RouterLink v-if="plan.graph_id && isAdmin" :to="{ path: '/graph-governance', query: { graph: plan.graph_id } }">查看图谱治理 →</RouterLink><el-button @click="plan = null">关闭</el-button></div></div>
    </section>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon data-testid="agent-error" />
    <el-alert v-if="result" :title="result" type="success" :closable="false" show-icon data-testid="agent-result" />
    <el-alert v-for="warning in warnings" :key="warning" :title="warning" type="warning" :closable="false" />
    <div :class="{ grid: isAdmin }">
      <section v-if="isAdmin" class="panel" data-testid="agent-build">
        <div class="heading"><span>01</span><div><h3>构建与更新</h3><p>检查招聘依据，更新有变化的岗位。首次核对旧图谱会调用模型建立基线，按用量计费。</p></div></div>
        <el-button type="primary" :disabled="syncing || busy" data-testid="agent-sync" @click="startSync()">检查更新</el-button>
        <el-button :disabled="syncing || busy" data-testid="agent-rebuild" @click="startSync(true)">重新构建全部</el-button>
        <div v-if="task" class="task" data-testid="agent-task">
          <small>{{ historicalBuild ? '历史构建' : '最近构建' }} · {{ buildTime(task.created_at) }} <RouterLink v-if="historicalBuild" to="/graph-agent">查看最近构建</RouterLink></small>
          <strong>{{ taskProgressLabel(task.message) }}</strong><el-progress :percentage="task.progress" :status="task.status === 'failed' ? 'exception' : undefined" />
          <small>{{ buildStatus[task.status] }} · 候选 {{ task.candidate_role_count }} · 新草稿 {{ task.generated_count }}
            <template v-if="task.skipped_count != null && task.compared_unchanged_count != null"> · 输入未变，已跳过 {{ task.skipped_count }} · 重新生成后内容相同 {{ task.compared_unchanged_count }}</template>
            <template v-else> · 与上版内容相同 {{ task.unchanged_count }}</template>
          </small>
          <details v-if="Object.keys(task.role_errors || {}).length">
            <summary>查看各岗位的失败原因（{{ Object.keys(task.role_errors).length }}）</summary>
            <p v-for="(message, role) in task.role_errors" :key="role">{{ role }}：{{ message }}</p>
          </details>
        </div>
      </section>
      <section class="panel"><div class="heading"><span v-if="isAdmin">02</span><div><h3>查询图谱</h3><p>搜索岗位、职责或技能</p></div></div>
        <div class="inline"><el-input v-model="keyword" placeholder="例如：数据分析" data-testid="agent-search-input" @keyup.enter="search" /><el-button :loading="busy" type="primary" data-testid="agent-search" @click="search">查询</el-button></div>
        <div v-if="matches.length" class="matches"><div v-for="item in matches" :key="item.node_id"><strong>{{ item.label }}</strong><small> · {{ item.meta }}</small><button v-for="id in item.graph_ids" :key="id" type="button" @click="openMatch(item, id)">{{ catalog.find(g => g.graph_id === id)?.role_name ?? id }} · {{ id }} →</button></div></div><el-empty v-else-if="searched" description="没有找到匹配节点" :image-size="60" />
      </section>
    </div>
    <section ref="inspector" class="panel"><div class="heading"><span v-if="isAdmin">03</span><div><h3>{{ isAdmin ? '查看与维护' : '图谱详情' }}</h3><p>选择岗位和节点，查看关联证据</p></div></div>
      <div class="fields"><el-select v-model="graphId" filterable :loading="loadingCatalog" placeholder="选择岗位图谱" data-testid="agent-graph-select" @change="selectGraph"><el-option v-for="item in catalog" :key="item.graph_id" :value="item.graph_id" :label="`${item.role_name} · v${item.content_version} · ${item.status === 'draft' ? '草稿' : '已发布'}`" /></el-select>
        <el-select v-model="selectedNode" filterable placeholder="选择节点" data-testid="agent-node-select"><el-option v-for="item in nodes" :key="item.id" :value="item.id" :label="`${item.kind} · ${item.name}`" /></el-select></div>
      <p v-if="graph" class="meta">{{ graph.graph_id }} · v{{ graph.version_meta.content_version }} · {{ graph.version_meta.status === 'draft' ? '草稿' : '已发布' }} · {{ graph.skills.length }} 个技能 · {{ graph.evidences.length }} 条证据</p>
      <el-empty v-else-if="!loadingCatalog" description="暂无可用图谱" :image-size="60" />
      <el-button v-if="graph" :disabled="busy" data-testid="agent-selected-weights" @click="checkSelectedWeights">查看已发布权重</el-button>
      <div v-if="selected" class="evidence"><strong>“{{ selected.name }}”的关联证据</strong><p v-if="!evidence.length">该节点当前没有可展示的直接关联证据。</p><ul v-else><li v-for="item in evidence" :key="item.id"><b>{{ item.source_ref }}</b> · {{ item.observed_at }} · 置信度 {{ item.confidence }}<br>{{ item.excerpt }}</li></ul></div>
      <div v-if="isAdmin && graph" class="operations"><div class="inline"><el-input v-model="newName" placeholder="节点新名称" data-testid="agent-new-name" /><el-button :disabled="!selected" :loading="busy" data-testid="agent-rename" @click="renameNode">修改名称</el-button><el-button type="danger" plain :disabled="!selected || selected.kind === '岗位'" :loading="busy" data-testid="agent-delete" @click="deleteNode">删除节点</el-button></div>
        <div v-if="requirement" class="inline"><span>岗位技能权重</span><el-input-number v-model="weight" :min="0" :max="1" :step="0.05" :precision="3" /><el-button :disabled="weight === requirement.weight" :loading="busy" data-testid="agent-weight" @click="previewSkill('update_weight')">预览权重修改</el-button></div>
        <div class="inline"><el-input v-model="skillName" placeholder="新增技能名称" data-testid="agent-skill-name" /><el-select v-model="category" aria-label="技能类别"><el-option label="专业领域" value="domain" /><el-option label="工具" value="tool" /><el-option label="框架" value="framework" /><el-option label="编程语言" value="programming_language" /><el-option label="基础" value="foundation" /><el-option label="软技能" value="soft_skill" /></el-select><el-button :disabled="!skillName.trim()" :loading="busy" data-testid="agent-add-skill" @click="previewSkill('add_skill')">预览新增技能</el-button></div><small>确认后生成新的岗位图谱草稿，可在图谱治理中补证、审核并发布。</small></div>
      <RouterLink v-if="graph && isAdmin" :to="{ path: '/graph-governance', query: { graph: graph.graph_id } }">前往图谱治理 →</RouterLink>
    </section>
  </div>
</template>

<style scoped>
.agent-page{max-width:1400px;margin:auto;display:grid;gap:18px}.intro{display:flex;justify-content:space-between;align-items:center;gap:16px}.intro h2{margin:5px 0;font-size:26px}.intro p,.heading p,.meta,.operations small{color:#667085}.intro a,a{color:#006cff;text-decoration:none}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}.panel{background:#fff;border:1px solid #e6eaf2;border-radius:10px;padding:24px}.heading{display:flex;gap:12px;align-items:flex-start;margin-bottom:18px}.heading>span{color:#006cff;background:#eef5ff;padding:8px;border-radius:8px;font-weight:700}.heading h3{margin:0 0 4px}.heading p{margin:0;font-size:13px}.inline,.fields{display:flex;gap:10px}.fields>*{flex:1}.inline .el-input{flex:1}.inline .el-select{width:150px}.task,.evidence,.plan{background:#f5f8fc;border-radius:8px;margin-top:18px;padding:14px}.agent-actions{display:flex;align-items:center;gap:12px;margin-top:14px}.plan p,.plan small{color:#667085}.task small{display:block;color:#667085;margin-top:8px}.task p{color:#b42318}.matches{max-height:240px;overflow:auto;margin-top:12px}.matches button{display:flex;justify-content:space-between;gap:12px;width:100%;padding:10px;border:0;border-bottom:1px solid #edf0f5;background:white;text-align:left;cursor:pointer}.matches small{color:#667085}.evidence ul{padding-left:20px;max-height:240px;overflow:auto}.evidence li{margin:10px 0;line-height:1.6}.operations{display:grid;gap:10px;margin:18px 0}@media(max-width:800px){.grid{grid-template-columns:1fr}.fields,.inline{flex-wrap:wrap}.intro{align-items:flex-start;flex-direction:column}}
.weight-results p{font-size:13px}.weight-table-scroll{max-height:340px;overflow:auto}.weight-results table{width:100%;border-collapse:collapse;text-align:left}.weight-results td,.weight-results th{padding:8px 10px;border-bottom:1px solid #e3e8ee}.weight-results thead th{position:sticky;top:0;background:#f5f8fc}.weight-results td{font-variant-numeric:tabular-nums}
</style>
