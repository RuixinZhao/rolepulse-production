<script setup lang="ts">
import { useBackgroundTask, useTaskSubmission } from '@/composables/useBackgroundTask'
import { taskIsActive, useBackgroundTaskStore } from '@/stores/backgroundTasks'
import { providerName } from '@/utils/modelBrand'
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import DataState from '@/components/DataState.vue'
import EvidenceDrawer from '@/components/EvidenceDrawer.vue'
import PrototypeDefinitionPanel from './PrototypeDefinitionPanel.vue'
import {
  getEmergingRoleAgentAnalysis,
  getEmergingRoleEvidences,
  getEmergingRoleRecruitmentEvidence,
  listEmergingRoles,
} from '@/api/emergingRoles'
import {
  createRolePrototypeDiscoveryTask,
  listRolePrototypes,
  listArchivedPrototypeDefinitions,
  getPrototypeDefinitionHistory,
} from '@/api/rolePrototypes'
import { useAsync } from '@/composables/useAsync'
import { useAppStore } from '@/stores/app'
import { useRoleApplicationDraftStore, type RoleApplicationDraft } from '@/stores/roleApplicationDraft'
import type {
  EmergingRole,
  EmergingRoleAgentAnalysis,
  EmergingRoleRecruitmentEvidence,
  Evidence,
  RolePrototypeReport,
  RolePrototype,
  ArchivedPrototypeDefinition,
  PrototypeDefinitionRevision,
} from '@/types/domain'

const { status, errorText, run } = useAsync()
const router = useRouter()
const appStore = useAppStore()
const draftStore = useRoleApplicationDraftStore()
const roles = ref<EmergingRole[]>([])
const evidences = ref<Evidence[]>([])
const drawerVisible = ref(false)
const keyword = ref('')
const expandedRoleId = ref<string | null>(null)
const analyses = ref<Record<string, EmergingRoleAgentAnalysis>>({})
const recruitmentEvidences = ref<Record<string, EmergingRoleRecruitmentEvidence>>({})
const analysisLoadingIds = ref(new Set<string>())
const analysisErrors = ref<Record<string, string>>({})
const companyDialogVisible = ref(false)
const selectedCompanyName = ref('')
const selectedCompanyRoleId = ref('')
const companyEvidenceLoading = ref(false)
const companyEvidenceError = ref('')
const prototypeReport = ref<RolePrototypeReport | null>(null)
const submitTask = useTaskSubmission()
const prototypeTask = useBackgroundTask('prototype')
const background = useBackgroundTaskStore()
const prototypeEntry = computed(() => {
  const id = prototypeTask.value?.task_id
  return id ? background.entries.find(entry => entry.kind === 'prototype' && entry.id === id)
    : [...background.entries].reverse().find(entry => entry.kind === 'prototype')
})
const prototypeSyncPaused = computed(() => Boolean(prototypeEntry.value?.paused))
const reportLoading = ref(false)
const reportReadError = ref('')
const scanError = ref('')
const prototypeArchives = ref<ArchivedPrototypeDefinition[]>([])
const archiveError = ref('')
const archiveHistoryVisible = ref(false)
const archiveHistoryLoading = ref(false)
const archiveHistoryError = ref('')
const archiveHistory = ref<PrototypeDefinitionRevision[]>([])

const filteredRoles = computed(() => roles.value.filter((role) => (
  role.name.includes(keyword.value) || (role.core_skills ?? []).join(',').includes(keyword.value)
)))

const selectedRoleId = ref('')
const selectedPrototypeId = ref('')
const visibleRoles = computed(() => {
  const selected = filteredRoles.value.find(item => item.id === selectedRoleId.value) ?? filteredRoles.value[0]
  return selected ? [selected] : []
})
const visiblePrototypes = computed(() => {
  const items = prototypeReport.value?.items ?? []
  const selected = items.find(item => item.id === selectedPrototypeId.value) ?? items[0]
  return selected ? [selected] : []
})
watch(visibleRoles, items => { selectedRoleId.value = items[0]?.id ?? '' }, { immediate: true })
watch(visiblePrototypes, items => { selectedPrototypeId.value = items[0]?.id ?? '' }, { immediate: true })

const selectedCompanyPostings = computed(() => (
  recruitmentEvidences.value[selectedCompanyRoleId.value]?.job_postings.filter(
    (posting) => posting.company === selectedCompanyName.value,
  ) ?? []
))

const selectedCompanyEvidence = computed(() => (
  recruitmentEvidences.value[selectedCompanyRoleId.value]?.companies.find(
    (company) => company.name === selectedCompanyName.value,
  )
))

async function openEvidence(role: EmergingRole) {
  evidences.value = await getEmergingRoleEvidences(role.id)
  drawerVisible.value = true
}

async function openCompanyEvidence(role: EmergingRole, companyName: string) {
  selectedCompanyRoleId.value = role.id
  selectedCompanyName.value = companyName
  companyDialogVisible.value = true
  companyEvidenceError.value = ''
  if (recruitmentEvidences.value[role.id]) return
  companyEvidenceLoading.value = true
  try {
    const evidence = await getEmergingRoleRecruitmentEvidence(role.id)
    recruitmentEvidences.value = { ...recruitmentEvidences.value, [role.id]: evidence }
  } catch (error) {
    companyEvidenceError.value = error instanceof Error ? error.message : '企业招聘证据加载失败'
  } finally {
    companyEvidenceLoading.value = false
  }
}

function openJobDetail(role: EmergingRole) {
  void router.push({ name: 'jobDetail', params: { jobId: role.id } })
}

const canApplyAsApplication = computed(() => appStore.activeRole === 'enterprise_admin')
const canDiscoverPrototypes = computed(() => appStore.activeRole === 'admin')

function joinLines(values: string[] | undefined): string {
  return (values ?? []).map((item) => item.trim()).filter(Boolean).join('\n')
}

function buildDraftFromRole(role: EmergingRole): RoleApplicationDraft {
  const summary = role.recruitment_summary
  const evidence = recruitmentEvidences.value[role.id]
  const analysis = analyses.value[role.id]
  // Only a same-title posting can prefill responsibilities for this role.
  const firstPosting = evidence?.job_postings?.find((posting) => posting.association_type === 'direct_title')

  const scenarioParts: string[] = []
  if (summary) {
    if (summary.company_count > 0) {
      const companyLabel = summary.company_names?.length
        ? summary.company_names.slice(0, 3).join('、') + (summary.company_names.length > 3 ? ' 等' : '')
        : ''
      scenarioParts.push(
        companyLabel
          ? `${summary.scope === 'direct_evidence' ? '同名招聘证据来自' : '相关招聘证据来自'} ${companyLabel} 等 ${summary.company_count} 家已披露企业`
          : `${summary.scope === 'direct_evidence' ? '同名' : '相关'}招聘证据涉及 ${summary.company_count} 家已披露企业`,
      )
    }
    if (summary.jd_count) scenarioParts.push(`覆盖 ${summary.jd_count} 条口径内 JD`)
    if (summary.first_observed_at) scenarioParts.push(`首次观察 ${summary.first_observed_at}`)
  } else {
    scenarioParts.push('尚未检索到招聘证据，建议先在「查看新岗位判据」中加载企业与 JD')
  }

  const reasonParts: string[] = []
  if (analysis?.narrative?.summary) reasonParts.push(analysis.narrative.summary)
  if (summary?.metric_note) reasonParts.push(summary.metric_note)
  if (analysis?.comparison?.classification?.verdict) {
    reasonParts.push(`RAG 对比判定：${analysis.comparison.classification.verdict}`)
  }
  if (reasonParts.length === 0) {
    reasonParts.push('尚未取得岗位对比分析，请结合招聘证据填写新增必要性。')
  }

  const responsibilitiesText = joinLines(firstPosting?.responsibilities)
  const techStacksText = joinLines(firstPosting?.capabilities)
  const skillPointsText = joinLines(role.core_skills)

  const evidenceSummaryParts: string[] = []
  if (summary) {
    if (summary.scope_label) evidenceSummaryParts.push(`证据范围：${summary.scope_label}`)
    if (summary.metric_note) evidenceSummaryParts.push(summary.metric_note)
    if (summary.evidence_gap) evidenceSummaryParts.push(`证据缺口：${summary.evidence_gap}`)
  }
  if (evidence) {
    const direct = evidence.direct_jd_count
    const related = evidence.related_jd_count
    if (direct || related) {
      evidenceSummaryParts.push(`关联 JD：${direct} 条直接 + ${related} 条能力相关`)
    }
  }

  return {
    role_name: role.name,
    scenario: scenarioParts.join('；'),
    reason: reasonParts.join('\n'),
    responsibilitiesText,
    techStacksText,
    skillPointsText,
    evidence_count: summary?.jd_count ?? 0,
    evidence_summary: evidenceSummaryParts.join('\n'),
  }
}

function applyAsApplication(role: EmergingRole) {
  if (!canApplyAsApplication.value) {
    ElMessage.warning('仅企业管理员可以将雷达结果提交为新增岗位申请')
    return
  }
  const draft = buildDraftFromRole(role)
  draftStore.setDraft(draft, { source_role_id: role.id, source_role_name: role.name })
  ElMessage.success(`已把「${role.name}」的雷达信息带入新增岗位申请，请在表单中确认后再提交`)
  void router.push({ name: 'roleApplications' })
}

async function toggleAgentAnalysis(role: EmergingRole) {
  if (expandedRoleId.value === role.id) {
    expandedRoleId.value = null
    return
  }
  expandedRoleId.value = role.id
  if ((analyses.value[role.id] && recruitmentEvidences.value[role.id]) || analysisLoadingIds.value.has(role.id)) return
  analysisLoadingIds.value = new Set(analysisLoadingIds.value).add(role.id)
  const nextErrors = { ...analysisErrors.value }
  delete nextErrors[role.id]
  analysisErrors.value = nextErrors
  try {
    const [analysis, recruitmentEvidence] = await Promise.all([
      getEmergingRoleAgentAnalysis(role.id),
      getEmergingRoleRecruitmentEvidence(role.id),
    ])
    analyses.value = { ...analyses.value, [role.id]: analysis }
    recruitmentEvidences.value = { ...recruitmentEvidences.value, [role.id]: recruitmentEvidence }
  } catch (error) {
    analysisErrors.value = {
      ...analysisErrors.value,
      [role.id]: error instanceof Error ? error.message : '岗位对比分析加载失败',
    }
  } finally {
    const nextLoading = new Set(analysisLoadingIds.value)
    nextLoading.delete(role.id)
    analysisLoadingIds.value = nextLoading
  }
}

function changeLabel(value: 'added' | 'specialized' | 'shared') {
  if (value === 'added') return '新增职责'
  if (value === 'specialized') return '职责专业化'
  return '共同职责'
}

function changeType(value: 'added' | 'specialized' | 'shared') {
  if (value === 'added') return 'danger'
  if (value === 'specialized') return 'warning'
  return 'info'
}

function classificationType(value: EmergingRoleAgentAnalysis['comparison']['classification']['status']): 'error' | 'warning' | 'success' | 'info' {
  if (value === 'rename_only') return 'error'
  if (value === 'single_dimension_change' || value === 'similar_existing_role') return 'warning'
  if (value === 'substantive_change') return 'success'
  return 'info'
}

function classificationLabel(value: EmergingRoleAgentAnalysis['comparison']['classification']['status']) {
  const labels = {
    rename_only: '仅名称变化 · 不是新岗位',
    single_dimension_change: '单维变化 · 待人工审核',
    no_similar_role: '无相似旧岗位',
    similar_existing_role: '高度相似旧岗位',
    substantive_change: '实质变化 · 新岗位候选',
  }
  return labels[value]
}

function dimensionLabel(value: 'same' | 'similar' | 'different') {
  return value === 'same' ? '完全一致' : value === 'similar' ? '语义相似' : '存在差异'
}

function dimensionType(value: 'same' | 'similar' | 'different'): 'success' | 'warning' | 'danger' {
  return value === 'same' ? 'success' : value === 'similar' ? 'warning' : 'danger'
}

function associationLabel(value: 'direct_title' | 'title_and_capability' | 'capability_related') {
  if (value === 'direct_title') return '同名直接 JD'
  if (value === 'title_and_capability') return '名称与能力相关'
  return '能力关联 JD'
}

function dateStatusLabel(value: EmergingRoleRecruitmentEvidence['job_postings'][number]['date_status']) {
  if (value === 'future') return '未来日期异常'
  if (value === 'missing') return '日期未披露'
  if (value === 'invalid') return '日期格式异常'
  return '有效发布日期'
}

function decisionTagLabel(value: string) {
  const labels: Record<string, string> = {
    name_different: '名称不同', responsibility_same: '职责一致', capability_same: '能力一致',
    responsibility_different: '职责不同', capability_different: '能力不同', not_new_role: '非新岗位',
    single_dimension_change: '单维变化', no_similar_old_role: '无相似旧岗位', high_similarity: '高度相似',
    likely_existing_role: '疑似既有岗位', responsibility_or_capability_change: '职责/能力变化',
    new_role_candidate: '新岗位候选', human_review: '人工审核',
    model_same_role: '模型：同一岗位', model_candidate_specialization: '模型：场景专业化',
    model_candidate_new_combination: '模型：新能力组合', model_different_role: '模型：不同岗位',
    model_insufficient_evidence: '模型：证据不足',
  }
  return labels[value] ?? value
}

async function refreshPrototypeArchives() {
  if (!['admin', 'enterprise_admin'].includes(appStore.activeRole ?? '')) return
  try { prototypeArchives.value = await listArchivedPrototypeDefinitions(); archiveError.value = '' }
  catch { archiveError.value = '历史定义读取失败，请刷新重试' }
}

async function openArchiveHistory(id: string) {
  archiveHistoryVisible.value = true
  archiveHistoryLoading.value = true
  archiveHistoryError.value = ''
  archiveHistory.value = []
  try { archiveHistory.value = await getPrototypeDefinitionHistory(id) }
  catch (error) { archiveHistoryError.value = error instanceof Error ? error.message : '历史读取失败' }
  finally { archiveHistoryLoading.value = false }
}

function safePrototypeUrl(value: string): string | undefined {
  try {
    const url = new URL(value)
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : undefined
  } catch { return undefined }
}

function updatePrototype(updated: RolePrototype) {
  if (!prototypeReport.value) return
  prototypeReport.value = {
    ...prototypeReport.value,
    items: prototypeReport.value.items.map((item) => item.id === updated.id ? updated : item),
  }
}

async function refreshPrototypes() {
  if (reportLoading.value) return
  const previousReport = prototypeReport.value
  reportLoading.value = true
  reportReadError.value = ''
  try {
    const report = await listRolePrototypes()
    if (prototypeReport.value === previousReport) prototypeReport.value = report
  } catch (error) {
    if (prototypeReport.value === previousReport) {
      reportReadError.value = error instanceof Error ? error.message : '请稍后重试'
    }
  } finally {
    reportLoading.value = false
  }
  void refreshPrototypeArchives()
}

async function discoverPrototypes() {
  if (!canDiscoverPrototypes.value) {
    ElMessage.warning('只有专家管理员可以启动岗位雏形发现任务')
    return
  }
  scanError.value = ''
  try {
    await submitTask('prototype', () => createRolePrototypeDiscoveryTask())
  } catch (error) {
    scanError.value = error instanceof Error ? error.message : '任务创建失败'
  }
}

watch(prototypeTask, task => {
  scanError.value = task?.status === 'failed' ? task.error || task.message : ''
  if (task?.status === 'success' && task.result) {
    prototypeReport.value = task.result
    reportReadError.value = ''
    void refreshPrototypeArchives()
  }
}, { immediate: true })

onMounted(() => {
  void run(listEmergingRoles).then(value => { roles.value = value ?? [] })
  void refreshPrototypes()
})

</script>

<template>
  <DataState :status="status" :error-text="errorText">
    <div class="toolbar">
      <p class="page-lead">每个候选岗位先展示企业与招聘 JD，再由大模型按“名称、职责、能力”三维计算与 RAG 旧岗位的相似度，并保留人工审核标签与证据链。</p>
      <el-input v-model="keyword" placeholder="筛选岗位或技能" clearable style="width: 280px" />
    </div>
    <section class="panel prototype-pool" data-testid="role-prototype-pool">
      <div class="panel-header">
        <div>
          <p class="eyebrow">招聘形成前的弱信号</p>
          <h2 class="panel-title">岗位雏形池</h2>
          <p class="muted">社区原文只证明“有人提出这种工作分工”。至少两条逐字证据和历史岗位 RAG 均通过后才展示，名称仍是待审核建议。</p>
        </div>
        <el-button
          v-if="canDiscoverPrototypes"
          type="primary"
          plain
          :loading="Boolean(background.submitting.prototype) || Boolean(prototypeTask && taskIsActive(prototypeTask.status) && !prototypeSyncPaused)"
          data-testid="role-prototype-discover"
          @click="discoverPrototypes"
        >
          扫描最新 Evidence
        </el-button>
        <el-tag v-else type="info" effect="plain">专家管理员可发起扫描</el-tag>
      </div>
      <p v-if="prototypeTask && !prototypeSyncPaused && taskIsActive(prototypeTask.status)" role="status" data-testid="prototype-scan-status">
        {{ prototypeTask.message }}。当前百分比仅表示处理阶段，模型抽取和 RAG 对比完成前可能保持不变。下方为上次已完成的扫描结果。
      </p>
      <el-alert v-if="prototypeSyncPaused" type="warning" :closable="false" title="扫描进度同步已停止" data-testid="prototype-sync-paused">
        {{ prototypeEntry?.warning }}。服务重启后旧扫描任务可能已失效，请点击“扫描最新 Evidence”重新扫描；下方保留上次已完成的结果。
      </el-alert>
      <el-progress
        v-if="prototypeTask && !prototypeSyncPaused && ['pending', 'running'].includes(prototypeTask.status)"
        :percentage="prototypeTask.progress"
        :status="prototypeTask.status === 'running' ? undefined : 'warning'"
      />
      <el-alert
        v-if="scanError"
        title="本次扫描失败"
        :description="scanError"
        type="warning"
        :closable="false"
        show-icon
        data-testid="role-prototype-error"
      />
      <el-alert v-if="reportReadError" title="读取雏形池失败" :description="reportReadError" type="warning" :closable="false" show-icon data-testid="prototype-read-error" />
      <template v-if="prototypeReport">
        <p v-if="scanError && prototypeReport.generated_at" class="muted">下方显示上次保存的雏形池结果。</p>
        <div class="prototype-audit">
          <span>Evidence 原始 {{ prototypeReport.audit.collection.raw }} 条</span>
          <span>本轮阅读 {{ prototypeReport.audit.collection.accepted }} 条</span>
          <span>噪声/重复 {{ prototypeReport.audit.collection.noise + prototypeReport.audit.collection.duplicates }} 条</span>
          <span>RAG 门槛通过 {{ prototypeReport.audit.accepted_prototype_count }} 个</span>
          <small>{{ prototypeReport.audit.policy }}</small>
        </div>
        <el-empty
          v-if="prototypeReport.items.length === 0"
          description="当前没有岗位雏形通过严格证据与 RAG 门槛"
          :image-size="54"
        />
        <div v-else class="prototype-list">
          <el-select v-model="selectedPrototypeId" filterable placeholder="选择岗位雏形" aria-label="选择岗位雏形" data-testid="prototype-selector" style="width: 100%">
            <el-option v-for="item in prototypeReport.items" :key="item.id" :value="item.id" :label="item.definition?.role_name || item.suggested_name" />
          </el-select>
          <article
            v-for="prototype in visiblePrototypes"
            :key="prototype.id"
            class="prototype-card"
            :data-testid="`role-prototype-${prototype.id}`"
          >
            <header>
              <div>
                <h3>{{ prototype.definition?.role_name || prototype.suggested_name }}</h3>
                <span>{{ prototype.definition_meta?.manual_fields.includes('role_name') ? '人工优化名称' : prototype.name_kind === 'explicit' ? '原文明确名称' : '大模型建议名称 · 待人工命名' }}</span>
              </div>
              <el-tag type="warning">岗位雏形 · 未形成招聘岗位</el-tag>
            </header>
            <p>{{ prototype.why_prototype }}</p>
            <div class="prototype-compare">
              <span>
                最相似旧岗位：
                <strong>{{ prototype.rag_analysis.comparison.baseline_role?.name ?? 'RAG 未指定基线' }}</strong>
              </span>
              <span>
                RAG 结论：
                <strong>{{ classificationLabel(prototype.rag_analysis.comparison.classification.status) }}</strong>
              </span>
              <span>独立原文：<strong>{{ prototype.independent_evidence_count }} 条</strong></span>
            </div>
            <PrototypeDefinitionPanel :prototype="prototype" :can-edit="canDiscoverPrototypes" @updated="updatePrototype" />
            <div class="prototype-feature-grid">
              <section>
                <h4>原文支持的潜在职责</h4>
                <details v-for="item in prototype.responsibilities" :key="item.text">
                  <summary>{{ item.text }}</summary>
                  <blockquote v-for="evidence in item.evidence" :key="`${item.text}-${evidence.source_document_id}`">
                    “{{ evidence.quote }}” <code>{{ evidence.source_document_id }}</code>
                  </blockquote>
                </details>
              </section>
              <section>
                <h4>原文支持的能力</h4>
                <details v-for="item in prototype.capabilities" :key="item.text">
                  <summary>{{ item.text }}</summary>
                  <blockquote v-for="evidence in item.evidence" :key="`${item.text}-${evidence.source_document_id}`">
                    “{{ evidence.quote }}” <code>{{ evidence.source_document_id }}</code>
                  </blockquote>
                </details>
              </section>
            </div>
            <details class="prototype-sources">
              <summary>查看 {{ prototype.evidences.length }} 条社区原始证据</summary>
              <div v-for="evidence in prototype.evidences" :key="evidence.source_document_id">
                <a v-if="safePrototypeUrl(evidence.source_url)" :href="safePrototypeUrl(evidence.source_url)" target="_blank" rel="noopener noreferrer">{{ evidence.title || evidence.source_name }}</a>
                <span v-else>{{ evidence.title || evidence.source_name }}</span>
                <small>{{ evidence.source_name }} · {{ evidence.observed_at }} · {{ evidence.source_document_id }}</small>
              </div>
            </details>
          </article>
        </div>
        <section v-if="prototypeReport.observations?.length" class="prototype-sources" data-testid="prototype-observations">
          <h3>待验证的分工预测</h3>
          <p class="muted">这些工作在多个开源项目中反复出现，但还没有找到足够相似的历史岗位作比较，暂不计入雏形池。</p>
          <details v-for="lead in prototypeReport.observations" :key="lead.suggested_name">
            <summary>{{ lead.suggested_name }} · {{ lead.origin_count }} 个独立来源</summary>
            <p><b>可能的职责：</b>{{ lead.responsibilities.map(x => x.text).join('；') }}</p>
            <p><b>涉及的能力：</b>{{ lead.capabilities.map(x => x.text).join('；') }}</p>
            <p v-if="lead.scenarios.length"><b>场景：</b>{{ lead.scenarios.map(x => x.text).join('；') }}</p>
            <div v-for="source in lead.sources" :key="source.url">
              <a v-if="safePrototypeUrl(source.url)" :href="safePrototypeUrl(source.url)" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
              <small> · {{ source.published_at?.slice(0, 10) }}</small>
            </div>
          </details>
        </section>
      </template>
      <div v-else-if="reportLoading" class="prototype-loading"><el-skeleton :rows="3" animated /></div>
      <p v-if="archiveError" class="prototype-archive-note">{{ archiveError }}</p>
      <details v-if="prototypeArchives.length" class="prototype-sources" data-testid="prototype-definition-archive">
        <summary>查看 {{ prototypeArchives.length }} 项未匹配当前来源的已保存定义</summary>
        <p>这些人工定义仍然保留；新来源无法唯一匹配时不会自动合并。</p>
        <article v-for="archived in prototypeArchives" :key="archived.id" class="prototype-card">
          <h3>{{ archived.definition.role_name }} · v{{ archived.version }}</h3>
          <p>定义：{{ archived.definition.summary || '未填写' }}</p>
          <p>核心职责：{{ archived.definition.core_responsibilities.join('、') || '未填写' }}</p>
          <p>必备技能：{{ archived.definition.required_skills.join('、') || '未填写' }}</p>
          <p>加分技能：{{ archived.definition.preferred_skills.join('、') || '未填写' }}</p>
          <p>行业场景：{{ archived.definition.industry_scenarios.join('、') || '未填写' }}</p>
          <el-button link type="primary" @click="openArchiveHistory(archived.id)">查看版本历史</el-button>
        </article>
      </details>
      <el-dialog v-model="archiveHistoryVisible" title="已保存定义的版本历史" width="min(680px, 92vw)" append-to-body>
        <div v-loading="archiveHistoryLoading">
          <p v-if="archiveHistoryError">{{ archiveHistoryError }}</p>
          <p v-else-if="!archiveHistory.length && !archiveHistoryLoading">暂无已记录的版本。</p>
          <details v-for="revision in archiveHistory" :key="revision.version">
            <summary>v{{ revision.version }} · {{ revision.action === 'source_refresh' ? '来源更新' : '人工优化' }} · {{ revision.actor_name || '系统' }} · {{ revision.created_at }}</summary>
            <p>岗位：{{ revision.definition.role_name }}</p>
            <p>说明：{{ revision.definition.summary || '未填写' }}</p>
            <p>核心职责：{{ revision.definition.core_responsibilities.join('、') || '未填写' }}</p>
            <p>必备技能：{{ revision.definition.required_skills.join('、') || '未填写' }}</p>
            <p>加分技能：{{ revision.definition.preferred_skills.join('、') || '未填写' }}</p>
            <p>行业场景：{{ revision.definition.industry_scenarios.join('、') || '未填写' }}</p>
          </details>
        </div>
      </el-dialog>
      <el-button v-if="prototypeReport || reportReadError" link type="primary" :loading="reportLoading" data-testid="role-prototype-refresh" @click="refreshPrototypes">刷新雏形池</el-button>
    </section>
    <div class="page-grid radar-layout">
      <div class="page-grid">
        <section class="panel">
          <h2 class="panel-title">招聘岗位候选</h2>
          <p class="muted">从招聘数据中整理的岗位，用于查看企业与 JD 证据、对比历史岗位并提交人工审核。选择一个岗位查看详情。</p>
          <el-select v-model="selectedRoleId" filterable placeholder="选择招聘岗位" aria-label="选择招聘岗位" data-testid="radar-role-selector" style="width: 100%">
            <el-option v-for="item in filteredRoles" :key="item.id" :value="item.id" :label="item.name" />
          </el-select>
        </section>
        <el-empty v-if="filteredRoles.length === 0" description="没有匹配的岗位" />
        <article v-for="role in visibleRoles" :key="role.id" class="panel role-card" :data-testid="`role-card-${role.id}`">
          <div class="panel-header">
            <div>
              <h2 class="panel-title">{{ role.name }}</h2>
              <p class="muted">
                证据首次观察 {{ role.recruitment_summary?.first_observed_at || '暂无有效日期' }}
                · {{ role.recruitment_summary?.company_count ?? 0 }} 家已披露企业
                · {{ role.recruitment_summary?.source_count ?? 0 }} 个来源
              </p>
            </div>
            <div class="header-tags">
              <el-tag :type="role.recruitment_summary?.scope === 'direct_evidence' ? 'success' : 'warning'">
                {{ role.recruitment_summary?.scope_label || '暂无招聘证据' }}
              </el-tag>
            </div>
          </div>
          <div class="role-metrics">
            <span><strong>{{ role.recruitment_summary?.jd_count ?? 0 }}</strong> 口径内 JD</span>
            <span><strong>{{ role.recruitment_summary?.company_count ?? 0 }}</strong> 已披露企业</span>
            <span><strong>{{ role.recruitment_summary?.source_count ?? 0 }}</strong> 招聘来源</span>
            <span><strong>{{ Math.round((role.recruitment_summary?.average_match_score ?? 0) * 100) }}%</strong> 平均匹配度</span>
          </div>
          <p>
            <el-tag v-for="skill in role.core_skills" :key="skill" class="skill-tag">{{ skill }}</el-tag>
          </p>
          <div v-if="role.recruitment_summary" class="recruitment-summary" data-testid="radar-company-summary">
            <div>
              <span>治理后招聘证据（点击企业查看原始招聘要求）</span>
              <strong>{{ role.recruitment_summary.company_count }} 家已披露企业 · {{ role.recruitment_summary.jd_count }} 条口径内 JD</strong>
            </div>
            <div class="company-tags">
              <el-button
                v-for="(company, companyIndex) in role.recruitment_summary.company_names"
                :key="company"
                size="small"
                plain
                :data-testid="`radar-company-button-${role.id}-${companyIndex}`"
                @click="openCompanyEvidence(role, company)"
              >{{ company }}</el-button>
            </div>
            <small class="metric-note">{{ role.recruitment_summary.metric_note }}</small>
            <small v-if="role.recruitment_summary.future_date_count || role.recruitment_summary.missing_date_count" class="date-warning">
              日期质量：{{ role.recruitment_summary.future_date_count }} 条未来日期异常，{{ role.recruitment_summary.missing_date_count }} 条缺失或无效日期；均未计入首次观察日期。
            </small>
            <small v-if="role.recruitment_summary.evidence_gap" class="evidence-gap">{{ role.recruitment_summary.evidence_gap }}</small>
          </div>
          <el-button-group>
            <el-button type="primary" data-testid="agent-analysis-button" @click="toggleAgentAnalysis(role)">
              {{ expandedRoleId === role.id ? '收起岗位判据' : '查看新岗位判据' }}
            </el-button>
            <el-button data-testid="evidence-open-button" @click="openEvidence(role)">查看证据</el-button>
            <el-button @click="openJobDetail(role)">岗位详情</el-button>
            <el-button
              v-if="canApplyAsApplication"
              type="success"
              plain
              :data-testid="`apply-as-application-${role.id}`"
              @click="applyAsApplication(role)"
            >
              转为新岗位申请
            </el-button>
          </el-button-group>

          <section v-if="expandedRoleId === role.id" class="agent-analysis" data-testid="emerging-role-agent-analysis">
            <div v-if="analysisLoadingIds.has(role.id)" class="analysis-state">
              <el-skeleton :rows="5" animated />
            </div>
            <el-alert v-else-if="analysisErrors[role.id]" :title="analysisErrors[role.id]" type="error" :closable="false" show-icon />
            <template v-else-if="analyses[role.id]">
              <div class="agent-heading">
                <div>
                  <p class="eyebrow">RAG 岗位对比 Agent</p>
                  <h3>{{ analyses[role.id].narrative.headline }}</h3>
                </div>
                <div class="agent-badges">
                  <el-tag :type="analyses[role.id].agent.mode === 'spark_similarity' ? 'success' : 'warning'">
                    {{ analyses[role.id].agent.mode === 'spark_similarity' ? '模型三维相似度' : '规则相似度兜底' }}
                  </el-tag>
                  <el-tag v-if="analyses[role.id].comparison.classification.review_required" type="warning" data-testid="radar-review-required">需人工审核</el-tag>
                </div>
              </div>
              <details data-testid="radar-generation-info">
                <summary>生成信息</summary>
                <p>{{ analyses[role.id].agent.mode === 'deterministic_fallback' ? '当时配置的模型' : '判据模型' }} · {{ providerName(analyses[role.id].agent.provider) }} · {{ analyses[role.id].agent.model }}</p>
              </details>
              <p class="analysis-summary">{{ analyses[role.id].narrative.summary }}</p>
              <el-alert
                :title="classificationLabel(analyses[role.id].comparison.classification.status)"
                :description="analyses[role.id].comparison.classification.verdict"
                :type="classificationType(analyses[role.id].comparison.classification.status)"
                :closable="false"
                show-icon
                data-testid="radar-comparison-status"
              />
              <div class="decision-tags">
                <el-tag v-for="tag in analyses[role.id].comparison.classification.decision_tags" :key="tag" effect="plain">
                  {{ decisionTagLabel(tag) }}
                </el-tag>
              </div>

              <section v-if="recruitmentEvidences[role.id]" class="jd-evidence-section" data-testid="radar-jd-evidence">
                <div class="section-heading">
                  <div>
                    <h4>企业与招聘 JD</h4>
                    <p>{{ recruitmentEvidences[role.id].matching_policy }}</p>
                  </div>
                  <strong>{{ recruitmentEvidences[role.id].direct_jd_count }} 条直接 · {{ recruitmentEvidences[role.id].related_jd_count }} 条关联</strong>
                </div>
                <el-alert v-if="recruitmentEvidences[role.id].evidence_gap" :title="recruitmentEvidences[role.id].evidence_gap ?? ''" type="warning" :closable="false" show-icon />
                <div class="company-list" data-testid="radar-company-list">
                  <button
                    v-for="company in recruitmentEvidences[role.id].companies"
                    :key="company.name"
                    type="button"
                    @click="openCompanyEvidence(role, company.name)"
                  >
                    <strong>{{ company.name }}</strong>
                    <span>{{ company.jd_count }} 条 JD</span>
                    <small v-if="company.latest_published_at">最近发布 {{ company.latest_published_at }}</small>
                    <small>平均匹配 {{ Math.round(company.average_match_score * 100) }}% · 点击查看要求</small>
                  </button>
                </div>
                <div class="jd-list" data-testid="radar-jd-list">
                  <details
                    v-for="posting in recruitmentEvidences[role.id].job_postings"
                    :key="posting.id"
                    class="jd-card"
                    :data-testid="`radar-jd-card-${posting.id}`"
                  >
                    <summary>
                      <span>
                        <strong>{{ posting.title }}</strong>
                        <small>{{ posting.company }} · {{ posting.city || '地区未披露' }} · {{ posting.published_at || '日期未披露' }}</small>
                      </span>
                      <el-tag :type="posting.association_type === 'direct_title' ? 'success' : 'warning'" size="small">
                        {{ associationLabel(posting.association_type) }} · {{ Math.round(posting.match_score * 100) }}%
                      </el-tag>
                    </summary>
                    <div class="jd-content">
                      <div>
                        <h5>招聘职责</h5>
                        <ol><li v-for="item in posting.responsibilities" :key="item">{{ item }}</li></ol>
                      </div>
                      <div>
                        <h5>岗位能力</h5>
                        <el-tag v-for="item in posting.capabilities" :key="item" class="skill-tag" effect="plain">{{ item }}</el-tag>
                        <h5>招聘要求</h5>
                        <ol><li v-for="item in posting.requirements" :key="item">{{ item }}</li></ol>
                      </div>
                    </div>
                    <div class="jd-meta">
                      <el-tag effect="plain">薪资 {{ posting.salary || '未披露' }}</el-tag>
                      <el-tag effect="plain">学历 {{ posting.education || '未披露' }}</el-tag>
                      <el-tag effect="plain">经验 {{ posting.experience_label || posting.experience || '未披露' }}</el-tag>
                      <el-tag :type="posting.date_status === 'valid' ? 'success' : 'warning'" effect="plain">{{ dateStatusLabel(posting.date_status) }}</el-tag>
                    </div>
                    <p class="jd-source">
                      来源：{{ posting.source }}
                      <a v-if="posting.source_url" :href="posting.source_url" target="_blank" rel="noreferrer">打开原始 JD</a>
                    </p>
                  </details>
                </div>
              </section>

              <div class="role-compare">
                <div>
                  <span>候选岗位</span>
                  <strong>{{ analyses[role.id].comparison.candidate_role.name }}</strong>
                  <p>{{ analyses[role.id].comparison.candidate_role.definition }}</p>
                </div>
                <b>VS</b>
                <div v-if="analyses[role.id].comparison.baseline_role">
                  <span>RAG 既有岗位基线</span>
                  <strong>{{ analyses[role.id].comparison.baseline_role?.name }}</strong>
                  <p>{{ analyses[role.id].comparison.baseline_role?.definition }}</p>
                  <code>{{ analyses[role.id].comparison.baseline_role?.graph_id }}</code>
                </div>
                <div v-else class="no-baseline">
                  <span>RAG 既有岗位基线</span>
                  <strong>无相似旧岗位</strong>
                  <p>最高候选低于 {{ Math.round(analyses[role.id].comparison.similarity_analysis.minimum_similar_role_score * 100) }}% 阈值，不强行指定对比岗位。</p>
                </div>
              </div>

              <div class="similarity-panel" data-testid="radar-similarity-matrix">
                <div class="section-heading">
                  <div>
                    <h4>名称 / 职责 / 能力三维对比</h4>
                    <p>{{ analyses[role.id].comparison.similarity_analysis.overall_formula }}</p>
                  </div>
                  <strong>最高相似旧岗位优先</strong>
                </div>
                <div v-if="analyses[role.id].comparison.similarity_analysis.dimensions.length" class="dimension-grid">
                  <div v-for="dimension in analyses[role.id].comparison.similarity_analysis.dimensions" :key="dimension.key" class="dimension-card">
                    <span>{{ dimension.label }}</span>
                    <strong>{{ Math.round(dimension.similarity * 100) }}%</strong>
                    <el-tag :type="dimensionType(dimension.status)" size="small">{{ dimensionLabel(dimension.status) }}</el-tag>
                    <small>候选 {{ dimension.candidate_values.length }} 项 · 旧岗位 {{ dimension.baseline_values.length }} 项</small>
                  </div>
                </div>
                <div class="candidate-ranking">
                  <div v-for="candidate in analyses[role.id].comparison.similarity_analysis.candidates.slice(0, 4)" :key="candidate.document_id" :class="{ selected: candidate.selected }">
                    <span>{{ candidate.role_name }}</span>
                    <strong>{{ Math.round(candidate.overall_similarity * 100) }}%</strong>
                    <small>名称 {{ Math.round(candidate.name_similarity * 100) }}% · 职责 {{ Math.round(candidate.responsibility_similarity * 100) }}% · 能力 {{ Math.round(candidate.capability_similarity * 100) }}%</small>
                  </div>
                </div>
                <p class="model-judgement"><strong>模型判断：</strong>{{ analyses[role.id].comparison.classification.model_judgement }}</p>
              </div>

              <div class="difference-grid" data-testid="radar-role-differences">
                <div class="difference-card">
                  <h4>技能差异</h4>
                  <label>相对原岗位新增</label>
                  <div>
                    <el-tag v-for="skill in analyses[role.id].comparison.skills.added" :key="skill.id" type="danger" effect="dark">
                      + {{ skill.name }} · {{ skill.evidence_ids.length }} 证据
                    </el-tag>
                  </div>
                  <label>原岗位已有</label>
                  <div>
                    <el-tag v-for="skill in analyses[role.id].comparison.skills.shared" :key="skill.id" type="info" effect="plain">{{ skill.name }}</el-tag>
                  </div>
                </div>
                <div class="difference-card">
                  <h4>职责差异</h4>
                  <div v-for="item in analyses[role.id].comparison.responsibilities" :key="item.id" class="responsibility-row">
                    <el-tag :type="changeType(item.change_type)" size="small">{{ changeLabel(item.change_type) }}</el-tag>
                    <span>{{ item.name }}</span>
                    <small v-if="item.baseline_name">原职责：{{ item.baseline_name }}</small>
                  </div>
                </div>
              </div>

              <div class="newness-grid" data-testid="radar-newness-basis">
                <div>
                  <span>能力是新的？</span>
                  <strong :class="analyses[role.id].comparison.newness.capability.status === 'new_combination_detected' ? 'positive' : 'warning'">
                    {{ analyses[role.id].comparison.newness.capability.score }} 分，{{ analyses[role.id].comparison.newness.capability.status === 'new_combination_detected' ? '有新增组合' : '差异分较低' }}
                  </strong>
                  <small>{{ analyses[role.id].comparison.newness.capability.basis }}</small>
                </div>
                <div>
                  <span>时间是新的？</span>
                  <strong :class="analyses[role.id].comparison.newness.time.status === 'accelerating' ? 'positive' : 'warning'">
                    {{ analyses[role.id].comparison.newness.time.status === 'accelerating' ? '近期正在加速' : analyses[role.id].comparison.newness.time.status === 'insufficient_temporal_evidence' ? '时间证据不足' : '持续但未加速' }}
                  </strong>
                  <small v-if="analyses[role.id].comparison.newness.time.growth_rate !== null">增长率 {{ Math.round((analyses[role.id].comparison.newness.time.growth_rate ?? 0) * 100) }}%</small>
                  <small v-else>{{ analyses[role.id].comparison.newness.time.basis }}</small>
                </div>
                <div>
                  <span>最终如何处理？</span>
                  <strong :class="analyses[role.id].comparison.classification.is_new_role === false ? 'warning' : 'positive'">
                    {{ classificationLabel(analyses[role.id].comparison.classification.status) }}
                  </strong>
                  <small>{{ analyses[role.id].comparison.classification.review_required ? '已进入人工审核队列' : '规则已明确判定' }}</small>
                </div>
              </div>

              <details class="agent-trace" data-testid="radar-rag-trace">
                <summary>查看推断事实与证据留存</summary>
                <p>{{ analyses[role.id].agent.hallucination_guard.policy }}</p>
                <ol>
                  <li v-for="fact in analyses[role.id].facts" :key="fact.id">
                    {{ fact.text }}
                    <code>{{ fact.id }}</code>
                    <small>{{ fact.evidence_ids.length }} 条岗位证据 · {{ fact.knowledge_refs.length }} 条 RAG 引用</small>
                  </li>
                </ol>
                <p class="trace-line">
                  <code>{{ analyses[role.id].agent.retrieval.namespace }}</code>
                  · Prompt {{ analyses[role.id].agent.prompt_sha256.slice(0, 16) }}…
                </p>
              </details>
            </template>
          </section>
        </article>
      </div>
    </div>
    <el-dialog
      v-model="companyDialogVisible"
      :title="`${selectedCompanyName} · 招聘证据`"
      width="min(960px, 92vw)"
      data-testid="radar-company-evidence-dialog"
    >
      <div v-loading="companyEvidenceLoading" class="company-evidence-dialog">
        <el-alert v-if="companyEvidenceError" :title="companyEvidenceError" type="error" :closable="false" show-icon />
        <template v-else-if="selectedCompanyPostings.length">
          <p class="dialog-scope-note">
            当前岗位召回到 {{ selectedCompanyEvidence?.jd_count ?? selectedCompanyPostings.length }} 条该企业 JD；
            平均三维匹配度 {{ Math.round((selectedCompanyEvidence?.average_match_score ?? 0) * 100) }}%。这些记录是判断证据，不等于企业正式采用了候选岗位名称。
          </p>
          <article
            v-for="posting in selectedCompanyPostings"
            :key="posting.id"
            class="company-jd-evidence"
            :data-testid="`radar-company-jd-${posting.id}`"
          >
            <header>
              <div>
                <h3>{{ posting.title }}</h3>
                <p>{{ posting.company }} · {{ posting.city || '地区未披露' }} · {{ posting.published_at || '日期未披露' }}</p>
              </div>
              <el-tag :type="posting.association_type === 'direct_title' ? 'success' : 'warning'">
                {{ associationLabel(posting.association_type) }} · {{ Math.round(posting.match_score * 100) }}%
              </el-tag>
            </header>
            <div class="evidence-meta-grid">
              <span><b>薪资</b>{{ posting.salary || posting.normalized_salary || '未披露' }}</span>
              <span><b>学历</b>{{ posting.education || posting.normalized_education || '未披露' }}</span>
              <span><b>经验</b>{{ posting.experience_label || posting.experience || '未披露' }}</span>
              <span><b>招聘类型</b>{{ posting.recruitment_type || '未披露' }}</span>
              <span><b>来源</b>{{ posting.source }}{{ posting.source_domain ? ` · ${posting.source_domain}` : '' }}</span>
              <span><b>日期状态</b>{{ dateStatusLabel(posting.date_status) }}</span>
            </div>
            <el-alert
              v-if="posting.date_status !== 'valid'"
              :title="`${dateStatusLabel(posting.date_status)}：该日期不参与首次观察日期统计。`"
              type="warning"
              :closable="false"
              show-icon
            />
            <div class="company-jd-columns">
              <section>
                <h4>完整岗位职责（{{ posting.responsibilities.length }} 条）</h4>
                <ol><li v-for="item in posting.responsibilities" :key="item">{{ item }}</li></ol>
              </section>
              <section>
                <h4>完整招聘要求（{{ posting.requirements.length }} 条）</h4>
                <ol><li v-for="item in posting.requirements" :key="item">{{ item }}</li></ol>
              </section>
            </div>
            <section class="capability-evidence">
              <h4>抽取岗位能力（{{ posting.capabilities.length }} 项）</h4>
              <el-tag v-for="item in posting.capabilities" :key="item" effect="plain">{{ item }}</el-tag>
            </section>
            <details v-if="posting.raw_text" class="raw-jd">
              <summary>查看治理库保留的完整 JD 原文</summary>
              <pre>{{ posting.raw_text }}</pre>
            </details>
            <footer>
              <span>证据 ID：<code>{{ posting.id }}</code></span>
              <span>名称 {{ Math.round(posting.match_dimensions.name * 100) }}% · 职责 {{ Math.round(posting.match_dimensions.responsibility * 100) }}% · 能力 {{ Math.round(posting.match_dimensions.capability * 100) }}%</span>
              <a v-if="posting.source_url" :href="posting.source_url" target="_blank" rel="noreferrer">打开企业招聘证据来源</a>
              <span v-else>原始链接未通过 URL 完整性校验</span>
            </footer>
          </article>
        </template>
        <el-empty v-else-if="!companyEvidenceLoading" description="该企业暂无可展示的招聘证据" />
      </div>
    </el-dialog>
    <EvidenceDrawer v-model="drawerVisible" :evidences="evidences" />
  </DataState>
</template>

<style scoped>
.radar-layout { grid-template-columns: minmax(0, 1fr); align-items: start; }
.prototype-pool { margin-bottom: 16px; }
.prototype-audit { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
.prototype-audit span { padding: 6px 9px; border-radius: 7px; background: rgba(0, 108, 255, 0.06); color: var(--color-text-secondary); font-size: 12px; }
.prototype-audit small { flex-basis: 100%; color: var(--color-text-secondary); line-height: 1.55; }
.prototype-list { display: grid; gap: 12px; margin-top: 12px; }
.prototype-card { padding: 14px; border: 1px solid rgba(115, 87, 255, 0.25); border-radius: 10px; background: linear-gradient(145deg, rgba(115, 87, 255, 0.04), rgba(0, 185, 239, 0.025)); }
.prototype-card > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.prototype-card h3 { margin: 0; }
.prototype-card header span, .prototype-card > p { color: var(--color-text-secondary); font-size: 12px; line-height: 1.6; }
.prototype-compare { display: flex; flex-wrap: wrap; gap: 8px 16px; margin: 10px 0; padding: 9px; border-radius: 8px; background: rgba(255, 255, 255, 0.8); font-size: 12px; }
.prototype-feature-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.prototype-feature-grid section { padding: 10px; border: 1px solid var(--color-border); border-radius: 8px; background: rgba(255, 255, 255, 0.75); }
.prototype-feature-grid h4 { margin: 0 0 8px; }
.prototype-feature-grid details { margin-bottom: 7px; }
.prototype-feature-grid summary, .prototype-sources summary { cursor: pointer; color: var(--color-primary); }
.prototype-feature-grid blockquote { margin: 6px 0; padding: 7px 9px; border-left: 3px solid var(--color-accent); color: var(--color-text-secondary); font-size: 12px; line-height: 1.55; }
.prototype-feature-grid code { display: block; margin-top: 4px; font-size: 10px; }
.prototype-sources { margin-top: 10px; }
.prototype-sources > div { display: grid; gap: 2px; padding: 7px 0; border-bottom: 1px solid var(--color-border); }
.prototype-sources a { color: var(--color-primary); }
.prototype-sources small { color: var(--color-text-secondary); }
.role-card { overflow: hidden; }
.header-tags { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; }
.skill-tag { margin: 8px 8px 0 0; }
.role-metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 14px 0 4px; }
.role-metrics span { padding: 9px; border: 1px solid var(--color-border); border-radius: 8px; color: var(--color-text-secondary); font-size: 12px; }
.role-metrics strong { display: block; color: var(--color-primary); font-size: 17px; }
.recruitment-summary { display: grid; grid-template-columns: minmax(180px, 0.8fr) 1.2fr; gap: 8px 12px; align-items: center; margin: 12px 0; padding: 11px; border: 1px solid rgba(36, 179, 126, 0.28); border-radius: 9px; background: rgba(36, 179, 126, 0.05); }
.recruitment-summary span, .recruitment-summary small { display: block; color: var(--color-text-secondary); font-size: 12px; }
.recruitment-summary strong { display: block; margin-top: 4px; color: var(--color-success); }
.company-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.recruitment-summary .evidence-gap, .recruitment-summary .metric-note, .recruitment-summary .date-warning { grid-column: 1 / -1; }
.recruitment-summary .metric-note { line-height: 1.55; }
.recruitment-summary .date-warning, .recruitment-summary .evidence-gap { color: var(--color-warning); }
.agent-analysis { margin-top: 16px; padding: 16px; border: 1px solid rgba(0, 108, 255, 0.24); border-radius: 12px; background: linear-gradient(145deg, rgba(0, 108, 255, 0.05), rgba(115, 87, 255, 0.04)); }
.agent-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.agent-heading h3 { margin: 3px 0 0; font-size: 18px; }
.eyebrow { margin: 0; color: var(--color-primary); font-size: 12px; }
.agent-badges { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; }
.analysis-summary { color: var(--color-text-secondary); line-height: 1.7; }
.decision-tags { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 14px; }
.jd-evidence-section, .similarity-panel { margin: 14px 0; padding: 14px; border: 1px solid var(--color-border); border-radius: 10px; background: rgba(255, 255, 255, 0.72); }
.section-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.section-heading h4, .section-heading p { margin: 0; }
.section-heading p { margin-top: 4px; color: var(--color-text-secondary); font-size: 12px; }
.section-heading > strong { color: var(--color-primary); font-size: 13px; }
.company-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 10px 0; }
.company-list > button { padding: 9px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; color: inherit; text-align: left; cursor: pointer; }
.company-list > button:hover { border-color: var(--color-primary); background: rgba(0, 108, 255, 0.04); }
.company-list span, .company-list small { display: block; margin-top: 3px; color: var(--color-text-secondary); font-size: 11px; }
.jd-list { display: grid; gap: 8px; }
.jd-card { border: 1px solid var(--color-border); border-radius: 8px; background: #fff; }
.jd-card summary { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 11px; cursor: pointer; }
.jd-card summary > span, .jd-card summary small { display: block; }
.jd-card summary small { margin-top: 4px; color: var(--color-text-secondary); }
.jd-content { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; padding: 0 12px 10px; border-top: 1px solid var(--color-border); }
.jd-content h5 { margin: 11px 0 6px; }
.jd-content ol { margin: 0; padding-left: 18px; color: var(--color-text-secondary); font-size: 12px; line-height: 1.55; }
.jd-content li { margin-bottom: 5px; }
.jd-meta { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 12px 10px; }
.jd-source { margin: 0; padding: 8px 12px; border-top: 1px solid var(--color-border); color: var(--color-text-secondary); font-size: 12px; }
.jd-source a { margin-left: 10px; color: var(--color-primary); }
.role-compare { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 10px; margin: 14px 0; }
.role-compare > div, .difference-card, .newness-grid > div { padding: 12px; border: 1px solid var(--color-border); border-radius: 9px; background: rgba(255, 255, 255, 0.76); }
.role-compare span, .difference-card label, .newness-grid span, .newness-grid small { display: block; color: var(--color-text-secondary); font-size: 12px; }
.role-compare strong { display: block; margin-top: 4px; color: var(--color-primary); font-size: 17px; }
.role-compare p { min-height: 42px; color: var(--color-text-secondary); font-size: 13px; line-height: 1.5; }
.no-baseline strong { color: var(--color-warning); }
.dimension-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.dimension-card { display: grid; grid-template-columns: 1fr auto; gap: 5px; align-items: center; padding: 10px; border: 1px solid var(--color-border); border-radius: 8px; }
.dimension-card > strong { color: var(--color-primary); font-size: 20px; }
.dimension-card small { grid-column: 1 / -1; color: var(--color-text-secondary); }
.candidate-ranking { display: grid; gap: 5px; margin-top: 10px; }
.candidate-ranking > div { display: grid; grid-template-columns: 1fr auto; gap: 3px 10px; padding: 8px 10px; border-left: 3px solid var(--color-border); background: rgba(16, 24, 40, 0.025); }
.candidate-ranking > div.selected { border-left-color: var(--color-primary); background: rgba(0, 108, 255, 0.06); }
.candidate-ranking small { grid-column: 1 / -1; color: var(--color-text-secondary); }
.model-judgement { margin: 10px 0 0; padding: 9px; border-radius: 7px; background: rgba(0, 108, 255, 0.06); color: var(--color-text-secondary); line-height: 1.55; }
.difference-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.difference-card h4 { margin: 0 0 10px; }
.difference-card label { margin: 9px 0 6px; }
.difference-card .el-tag { margin: 0 6px 6px 0; }
.responsibility-row { display: grid; grid-template-columns: 80px minmax(140px, 1fr); gap: 7px; align-items: center; padding: 7px 0; border-bottom: 1px solid var(--color-border); }
.responsibility-row small { grid-column: 2; color: var(--color-text-secondary); }
.newness-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 12px 0; }
.newness-grid strong { display: block; margin: 7px 0; }
.positive { color: var(--color-success); }
.warning { color: var(--color-warning); }
.agent-trace { margin-top: 13px; color: var(--color-text-secondary); }
.agent-trace summary { cursor: pointer; color: var(--color-primary); font-weight: 600; }
.agent-trace li { margin-bottom: 8px; }
.agent-trace li code, .agent-trace li small { display: block; font-size: 11px; }
.trace-line { font-size: 12px; }
.company-evidence-dialog { min-height: 120px; }
.dialog-scope-note { margin: 0 0 12px; padding: 10px 12px; border-radius: 8px; background: rgba(0, 108, 255, 0.06); color: var(--color-text-secondary); line-height: 1.6; }
.company-jd-evidence { margin-bottom: 14px; padding: 14px; border: 1px solid var(--color-border); border-radius: 10px; }
.company-jd-evidence > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
.company-jd-evidence h3, .company-jd-evidence header p { margin: 0; }
.company-jd-evidence header p { margin-top: 4px; color: var(--color-text-secondary); font-size: 12px; }
.evidence-meta-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; margin: 12px 0; }
.evidence-meta-grid span { padding: 8px; border-radius: 7px; background: rgba(16, 24, 40, 0.035); font-size: 12px; }
.evidence-meta-grid b { display: block; margin-bottom: 3px; color: var(--color-text-secondary); }
.company-jd-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.company-jd-columns h4, .capability-evidence h4 { margin-bottom: 7px; }
.company-jd-columns ol { margin: 0; padding-left: 20px; color: var(--color-text-secondary); line-height: 1.65; }
.company-jd-columns li { margin-bottom: 6px; }
.capability-evidence .el-tag { margin: 0 6px 6px 0; }
.raw-jd { margin-top: 10px; color: var(--color-text-secondary); }
.raw-jd summary { cursor: pointer; color: var(--color-primary); font-weight: 600; }
.raw-jd pre { max-height: 320px; overflow: auto; padding: 12px; border-radius: 8px; background: #f7f8fa; white-space: pre-wrap; font: inherit; line-height: 1.65; }
.company-jd-evidence footer { display: flex; flex-wrap: wrap; gap: 8px 16px; margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--color-border); color: var(--color-text-secondary); font-size: 12px; }
.company-jd-evidence footer a { color: var(--color-primary); }

@media (max-width: 760px) {
  .role-metrics, .role-compare, .difference-grid, .newness-grid, .recruitment-summary, .company-list, .jd-content, .dimension-grid, .company-jd-columns, .evidence-meta-grid, .prototype-feature-grid { grid-template-columns: 1fr; }
  .recruitment-summary .evidence-gap { grid-column: 1; }
  .agent-heading { flex-direction: column; }
  .agent-badges { justify-content: flex-start; }
}
</style>
