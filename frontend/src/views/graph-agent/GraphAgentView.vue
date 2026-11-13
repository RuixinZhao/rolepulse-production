<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import {
  createKnowledgeGraphItem, createKnowledgeGraphSyncTask, deleteKnowledgeGraphNode,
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
const syncing = computed(() => Boolean(background.submitting.graph) || Boolean(task.value && taskIsActive(task.value.status)))

const nodes = computed(() => graph.value ? [
  { id: graph.value.role.id, name: graph.value.role.name, kind: '岗位' },
  ...graph.value.responsibilities.map((item) => ({ id: item.id, name: item.name, kind: '职责' })),
  ...graph.value.skills.map((item) => ({ id: item.id, name: item.name, kind: '技能' })),
] : [])
const selected = computed(() => nodes.value.find((item) => item.id === selectedNode.value))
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
  await run(async () => { plan.value = await planGraphAgent(prompt.value.trim()) })
}
async function confirmAgent() {
  if (!plan.value?.token) return
  const token = plan.value.token
  plan.value = null
  await run(async () => {
    const changed = await executeGraphAgent(token)
    result.value = `操作完成：已生成草稿 ${changed.graph_id}，原版本 ${changed.previous_graph_id} 保留。`
    warnings.value = changed.warnings
    try { await loadCatalog(changed.graph_id) } catch { warnings.value.push('草稿已保存，但列表刷新失败，请刷新页面。') }
  })
}
onMounted(() => { void run(async () => {
  await loadCatalog()
  // Recover the server's graph jobs even when this browser did not create them.
  const owner = background.owner
  const recent = await listKnowledgeGraphSyncTasks()
  if (background.owner !== owner) return
  for (const item of [...recent.items].reverse()) background.track('graph', item)
}) })
watch(() => task.value?.status, (status, previous) => {
  if (status && previous && !taskIsActive(status) && taskIsActive(previous)) {
    void run(() => loadCatalog(graphId.value))
  }
})
async function selectGraph(id: string) {
  await run(async () => { graph.value = await getKnowledgeGraph(id); selectedNode.value = ''; newName.value = '' })
}
async function search() {
  if (!keyword.value.trim()) { error.value = '请输入岗位、技能或职责关键词'; return }
  await run(async () => { matches.value = (await searchKnowledgeGraph(keyword.value.trim())).matches; searched.value = true })
}
async function openMatch(item: KnowledgeGraphSearchMatch) {
  const id = item.graph_ids[0]
  if (!id) return
  await run(async () => {
    graphId.value = id
    graph.value = await getKnowledgeGraph(id)
    selectedNode.value = item.source_ids.find((sourceId) => nodes.value.some((node) => node.id === sourceId)) ?? ''
    result.value = `已打开 ${graph.value.role.name} 的图谱 ${id}`
  })
}
async function startSync() {
  await run(async () => {
    const created = await submitTask('graph', () => createKnowledgeGraphSyncTask())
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
async function addSkill() {
  if (!graph.value || graph.value.version_meta.status !== 'draft' || !skillName.value.trim()) { error.value = '请选择草稿并填写技能名称'; return }
  const current = graph.value
  await run(async () => {
    graph.value = await createKnowledgeGraphItem(current.graph_id, 'skills', { type: 'skill', name: skillName.value.trim(), aliases: [], category: category.value })
    result.value = `已向草稿 ${current.graph_id} 新增技能节点；岗位技能关系和证据尚未建立。`
    skillName.value = ''
  })
}
</script>

<template>
  <div class="agent-page" data-testid="graph-agent">
    <header class="intro"><div><span class="eyebrow">GRAPH OPERATIONS</span><h2>图谱 Agent 工作台</h2><p>选择任务，查看执行结果、版本与证据。构建任务基于已治理的岗位数据。</p></div><RouterLink to="/graph">打开全景图谱 →</RouterLink></header>
    <section class="panel" data-testid="agent-natural-language"><div class="heading"><span>AI</span><div><h3>用自然语言操作图谱</h3><p>可查询岗位、技能、职责、证据和版本；专家管理员可新增、删除、更名、调整权重及回退版本。</p></div></div>
      <el-input v-model="prompt" type="textarea" :rows="3" maxlength="1000" show-word-limit placeholder="例如：查询后端工程师有哪些技能；把后端工程师的 Python 技能权重改为 0.8" data-testid="agent-prompt" @input="plan = null" />
      <div class="agent-actions"><el-button type="primary" :loading="busy" data-testid="agent-plan" @click="prepareAgent">理解并处理</el-button><small v-if="!isAdmin">查询可用；写操作需要专家管理员身份</small></div>
      <div v-if="plan" class="plan" data-testid="agent-plan-preview"><strong>{{ plan.description }}</strong><p v-for="item in plan.details" :key="item">{{ item }}</p><small>{{ plan.source }}<template v-if="plan.token"> · 计划 10 分钟内有效</template></small><div class="agent-actions"><el-button v-if="plan.token" type="primary" :loading="busy" data-testid="agent-execute" @click="confirmAgent">确认执行</el-button><RouterLink v-if="plan.graph_id && isAdmin" :to="{ path: '/graph-governance', query: { graph: plan.graph_id } }">查看图谱治理 →</RouterLink><el-button @click="plan = null">关闭</el-button></div></div>
    </section>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon data-testid="agent-error" />
    <el-alert v-if="result" :title="result" type="success" :closable="false" show-icon data-testid="agent-result" />
    <el-alert v-for="warning in warnings" :key="warning" :title="warning" type="warning" :closable="false" />
    <div class="grid">
      <section class="panel"><div class="heading"><span>01</span><div><h3>构建与更新</h3><p>从治理数据生成图谱草稿</p></div></div>
        <el-button type="primary" :loading="busy" :disabled="syncing" data-testid="agent-sync" @click="startSync">启动图谱构建</el-button>
        <div v-if="task" class="task" data-testid="agent-task"><strong>{{ task.message }}</strong><el-progress :percentage="task.progress" :status="task.status === 'failed' ? 'exception' : undefined" /><small>状态 {{ task.status }} · 候选 {{ task.candidate_role_count }} · 生成 {{ task.generated_count }} · 未变化 {{ task.unchanged_count }}</small><p v-for="(message, role) in task.role_errors" :key="role">{{ role }}：{{ message }}</p></div>
      </section>
      <section class="panel"><div class="heading"><span>02</span><div><h3>查询图谱</h3><p>搜索岗位、职责或技能</p></div></div>
        <div class="inline"><el-input v-model="keyword" placeholder="例如：数据分析" data-testid="agent-search-input" @keyup.enter="search" /><el-button :loading="busy" type="primary" data-testid="agent-search" @click="search">查询</el-button></div>
        <div v-if="matches.length" class="matches"><button v-for="item in matches" :key="item.node_id" type="button" @click="openMatch(item)"><strong>{{ item.label }}</strong><small>{{ item.meta }}</small></button></div><el-empty v-else-if="searched" description="没有找到匹配节点" :image-size="60" />
      </section>
    </div>
    <section class="panel"><div class="heading"><span>03</span><div><h3>查看与维护</h3><p>选择岗位图谱及节点，检查关联证据后操作</p></div></div>
      <div class="fields"><el-select v-model="graphId" filterable :loading="loadingCatalog" placeholder="选择岗位图谱" data-testid="agent-graph-select" @change="selectGraph"><el-option v-for="item in catalog" :key="item.graph_id" :value="item.graph_id" :label="`${item.role_name} · v${item.content_version} · ${item.status === 'draft' ? '草稿' : '已发布'}`" /></el-select>
        <el-select v-model="selectedNode" filterable placeholder="选择节点" data-testid="agent-node-select"><el-option v-for="item in nodes" :key="item.id" :value="item.id" :label="`${item.kind} · ${item.name}`" /></el-select></div>
      <p v-if="graph" class="meta">{{ graph.graph_id }} · v{{ graph.version_meta.content_version }} · {{ graph.version_meta.status === 'draft' ? '草稿' : '已发布' }} · {{ graph.skills.length }} 个技能 · {{ graph.evidences.length }} 条证据</p>
      <el-empty v-else-if="!loadingCatalog" description="暂无可用图谱" :image-size="60" />
      <div v-if="selected" class="evidence"><strong>“{{ selected.name }}”的关联证据</strong><p v-if="!evidence.length">该节点当前没有可展示的直接关联证据。</p><ul v-else><li v-for="item in evidence" :key="item.id"><b>{{ item.source_ref }}</b> · {{ item.observed_at }} · 置信度 {{ item.confidence }}<br>{{ item.excerpt }}</li></ul></div>
      <div v-if="isAdmin && graph" class="operations"><div class="inline"><el-input v-model="newName" placeholder="节点新名称" data-testid="agent-new-name" /><el-button :disabled="!selected" :loading="busy" data-testid="agent-rename" @click="renameNode">修改名称</el-button><el-button type="danger" plain :disabled="!selected" :loading="busy" data-testid="agent-delete" @click="deleteNode">删除节点</el-button></div>
        <div class="inline"><el-input v-model="skillName" placeholder="新增技能名称" data-testid="agent-skill-name" /><el-select v-model="category" aria-label="技能类别"><el-option label="专业领域" value="domain" /><el-option label="工具" value="tool" /><el-option label="框架" value="framework" /><el-option label="编程语言" value="programming_language" /><el-option label="基础" value="foundation" /><el-option label="软技能" value="soft_skill" /></el-select><el-button :disabled="graph.version_meta.status !== 'draft'" :loading="busy" data-testid="agent-add-skill" @click="addSkill">新增技能</el-button></div><small>新增技能仅适用于现有草稿；请在图谱治理中补充关系和证据。</small></div>
      <p v-else-if="graph" class="meta">节点维护需要专家管理员身份。</p>
      <RouterLink v-if="graph && isAdmin" :to="{ path: '/graph-governance', query: { graph: graph.graph_id } }">前往图谱治理 →</RouterLink>
    </section>
  </div>
</template>

<style scoped>
.agent-page{max-width:1400px;margin:auto;display:grid;gap:18px}.intro{display:flex;justify-content:space-between;align-items:center;gap:16px}.intro h2{margin:5px 0;font-size:26px}.intro p,.heading p,.meta,.operations small{color:#667085}.intro a,a{color:#006cff;text-decoration:none}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}.panel{background:#fff;border:1px solid #e6eaf2;border-radius:10px;padding:24px}.heading{display:flex;gap:12px;align-items:flex-start;margin-bottom:18px}.heading>span{color:#006cff;background:#eef5ff;padding:8px;border-radius:8px;font-weight:700}.heading h3{margin:0 0 4px}.heading p{margin:0;font-size:13px}.inline,.fields{display:flex;gap:10px}.fields>*{flex:1}.inline .el-input{flex:1}.inline .el-select{width:150px}.task,.evidence,.plan{background:#f5f8fc;border-radius:8px;margin-top:18px;padding:14px}.agent-actions{display:flex;align-items:center;gap:12px;margin-top:14px}.plan p,.plan small{color:#667085}.task small{display:block;color:#667085;margin-top:8px}.task p{color:#b42318}.matches{max-height:240px;overflow:auto;margin-top:12px}.matches button{display:flex;justify-content:space-between;gap:12px;width:100%;padding:10px;border:0;border-bottom:1px solid #edf0f5;background:white;text-align:left;cursor:pointer}.matches small{color:#667085}.evidence ul{padding-left:20px;max-height:240px;overflow:auto}.evidence li{margin:10px 0;line-height:1.6}.operations{display:grid;gap:10px;margin:18px 0}@media(max-width:800px){.grid{grid-template-columns:1fr}.fields,.inline{flex-wrap:wrap}.intro{align-items:flex-start;flex-direction:column}}
</style>
