<script setup lang="ts">
import { providerName } from '@/utils/modelBrand'
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import { listReviews } from '@/api/reviews'
import { listEvolutionReviewCandidates, decideEvolutionReviewCandidate, retryEvolutionAutoApply, type EvolutionReviewCandidate } from '@/api/evolutionReview'
import { getRoleApplication, listRoleApplicationHistory, updateRoleApplicationStatus, type RoleApplicationEvent } from '@/api/roleApplications'
import DataState from '@/components/DataState.vue'
import { useAsync } from '@/composables/useAsync'
import type { ReviewItem, RoleApplication, RoleApplicationStatus } from '@/types/domain'

const router = useRouter()
const rows = ref<ReviewItem[]>([])
const selectedReview = ref<ReviewItem | null>(null)
const evolutionCandidates = ref<EvolutionReviewCandidate[]>([])
const evolutionLoadError = ref('')
const evolutionSelected = ref<EvolutionReviewCandidate | null>(null)
const evolutionDialog = ref(false)
const evolutionNote = ref('')
const evolutionBusy = ref(false)
const evolutionLabels: Record<string, string> = { pending: '待审核', accepted_for_governance: '已确认，待图谱治理', rejected: '已驳回', auto_applied: '已自动更新', applying: '正在更新', apply_failed: '更新失败，可重试' }
async function loadEvolutionCandidates() {
  evolutionLoadError.value = ''
  try { evolutionCandidates.value = await listEvolutionReviewCandidates() }
  catch { evolutionLoadError.value = '演化候选加载失败，请重试' }
}
function openEvolution(item: EvolutionReviewCandidate) {
  evolutionSelected.value = item
  evolutionNote.value = ''
  evolutionDialog.value = true
}
async function retryEvolution() {
  if (!evolutionSelected.value) return
  evolutionBusy.value = true
  try {
    const result = await retryEvolutionAutoApply(evolutionSelected.value.id)
    evolutionCandidates.value = evolutionCandidates.value.map(row => row.id === result.candidate.id ? result.candidate : row)
    evolutionSelected.value = result.candidate
    if (result.success) ElMessage.success('市场观测已写入图谱版本')
    else ElMessage.warning(result.message)
  } catch (error) { ElMessage.error(error instanceof Error ? error.message : '重试失败') }
  finally { evolutionBusy.value = false }
}
async function decideEvolution(decision: 'accepted_for_governance' | 'rejected') {
  if (!evolutionSelected.value) return
  if (!evolutionNote.value.trim()) { ElMessage.warning('请填写审核意见'); return }
  evolutionBusy.value = true
  try {
    const item = await decideEvolutionReviewCandidate(evolutionSelected.value.id, decision, evolutionNote.value)
    evolutionCandidates.value = evolutionCandidates.value.map(row => row.id === item.id ? item : row)
    evolutionSelected.value = item
    ElMessage.success(decision === 'rejected' ? '已驳回演化候选' : '已确认候选，请继续在图谱治理中处理')
  } catch (error) { ElMessage.error(error instanceof Error ? error.message : '审核失败') }
  finally { evolutionBusy.value = false }
}
const selectedApplication = ref<RoleApplication | null>(null)
const detailVisible = ref(false)
const detailLoading = ref(false)
const actionLoading = ref(false)
const reviewNote = ref('')
const history = ref<RoleApplicationEvent[]>([])
const historyError = ref('')
const historyLabels: Record<string, string> = { submitted: '提交申请', resubmitted: '重新提交', needs_evidence: '要求补证', approved: '审核通过', rejected: '审核驳回', withdrawn: '撤回申请' }

async function loadHistory(id: string) {
  history.value = []
  historyError.value = ''
  try { history.value = await listRoleApplicationHistory(id) }
  catch { historyError.value = '审核历史加载失败，请重试' }
}
const { status, errorText, run } = useAsync()

const typeLabels: Record<ReviewItem['type'], string> = {
  emerging_role: '新岗位候选',
  skill_change: '技能变更',
  evidence_request: '补证请求',
  new_role_application: '新增岗位申请',
}

const statusLabels: Record<ReviewItem['status'], string> = {
  pending: '待审核',
  deferred: '待补证',
  approved: '已通过',
  rejected: '已驳回',
}

const statusTypes: Record<ReviewItem['status'], 'warning' | 'info' | 'success' | 'danger'> = {
  pending: 'warning',
  deferred: 'info',
  approved: 'success',
  rejected: 'danger',
}

const summary = computed(() => [
  { label: '待审核', value: rows.value.filter((item) => item.status === 'pending').length, hint: '等待专家管理员给出结论' },
  { label: '待补证', value: rows.value.filter((item) => item.status === 'deferred').length, hint: '已退回企业补充证据' },
  { label: '本期通过', value: rows.value.filter((item) => item.status === 'approved').length, hint: '已生成图谱草稿，发布后自动进入岗位库' },
  { label: '已驳回', value: rows.value.filter((item) => item.status === 'rejected').length, hint: '未满足岗位独立性或证据门槛' },
])

function safeSourceUrl(value: string | null): string | undefined {
  if (!value) return undefined
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : undefined
  } catch { return undefined }
}

function getApplicationId(reviewId: string) {
  return reviewId.replace(/^review_/, '')
}

async function loadReviews() {
  await run(async () => {
    rows.value = await listReviews()
    return rows.value
  })
}

async function openReview(row: ReviewItem) {
  selectedReview.value = row
  selectedApplication.value = null
  reviewNote.value = ''
  detailVisible.value = true
  history.value = []
  historyError.value = ''
  if (row.type !== 'new_role_application') return
  detailLoading.value = true
  try {
    selectedApplication.value = await getRoleApplication(getApplicationId(row.id))
    reviewNote.value = selectedApplication.value.review_note ?? ''
    await loadHistory(getApplicationId(row.id))
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '审核详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

async function applyReview(statusValue: RoleApplicationStatus) {
  const review = selectedReview.value
  if (!review || review.type !== 'new_role_application') return
  const actionLabel = statusValue === 'approved' ? '通过' : statusValue === 'rejected' ? '驳回' : '要求补证'
  await ElMessageBox.confirm(
    statusValue === 'approved'
      ? '通过后系统会生成图谱草稿。申请中的证据摘要仍为申请人陈述，须核验并在图谱治理中补充证据与职责—技能关系；完成治理和发布后才写入岗位库。'
      : `确定${actionLabel}该岗位申请吗？`,
    `${actionLabel}岗位申请`,
    { type: 'warning', confirmButtonText: `确认${actionLabel}`, cancelButtonText: '取消' },
  )
  actionLoading.value = true
  try {
    const application = await updateRoleApplicationStatus(
      getApplicationId(review.id),
      statusValue,
      reviewNote.value || undefined,
    )
    selectedApplication.value = application
    await loadHistory(getApplicationId(review.id))
    rows.value = rows.value.map((item) => item.id === review.id ? {
      ...item,
      status: statusValue === 'approved' ? 'approved' : statusValue === 'rejected' ? 'rejected' : 'deferred',
      reviewer: '专家管理员',
      graph_id: application.graph_id,
    } : item)
    selectedReview.value = rows.value.find((item) => item.id === review.id) ?? review
    ElMessage.success(statusValue === 'approved' ? '审核通过，图谱草稿已生成' : `岗位申请已${actionLabel}`)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '审核操作失败')
  } finally {
    actionLoading.value = false
  }
}

onMounted(() => { void loadReviews(); void loadEvolutionCandidates() })
</script>

<template>
  <div class="review-page" data-testid="review-workspace">
    <section class="review-intro">
      <div>
        <span class="eyebrow">NEW ROLE REVIEW</span>
        <h2>新岗位审核</h2>
        <p>核验岗位是否发生真实职责与技能组合变化。审核通过生成图谱草稿；完成节点、关系和证据治理并发布后，岗位会自动进入岗位库、匹配和成长路径。</p>
      </div>
      <el-button :icon="'Refresh'" @click="loadReviews">刷新队列</el-button>
    </section>

    <section class="review-summary">
      <article v-for="item in summary" :key="item.label">
        <span>{{ item.label }}</span>
        <strong>{{ item.value }}</strong>
        <small>{{ item.hint }}</small>
      </article>
    </section>

    <DataState :status="status" :error-text="errorText" retryable @retry="loadReviews">
      <section class="review-table-panel">
        <div class="table-heading">
          <div><h3>审核队列</h3><p>企业 HR 提交后自动进入这里，历史结论保留在同一列表中。</p></div>
        </div>
        <el-table :data="rows" data-testid="review-table" empty-text="当前没有岗位审核记录">
          <el-table-column prop="title" label="审核对象" min-width="220" />
          <el-table-column label="类型" width="120">
            <template #default="{ row }: { row: ReviewItem }"><el-tag type="info">{{ typeLabels[row.type] }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="source" label="来源企业" min-width="130" />
          <el-table-column prop="submitted_by" label="提交人" width="120" />
          <el-table-column prop="evidence" label="申报证据数" width="110" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }: { row: ReviewItem }"><el-tag :type="statusTypes[row.status]">{{ statusLabels[row.status] }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="reviewer" label="审核人" width="120"><template #default="{ row }">{{ row.reviewer ?? '未审核' }}</template></el-table-column>
          <el-table-column label="操作" width="110" fixed="right">
            <template #default="{ row }: { row: ReviewItem }"><el-button text type="primary" :data-testid="`detail-${row.id}`" @click="openReview(row)">查看审核</el-button></template>
          </el-table-column>
        </el-table>
      </section>
    </DataState>

    <section class="review-table-panel" data-testid="evolution-review-queue">
      <div class="table-heading"><h3>岗位演化候选</h3>
        <p>高置信度且证据满足条件的变化会自动写入图谱市场观测，其余进入人工审核。</p></div>
      <p v-if="evolutionLoadError">{{ evolutionLoadError }} <el-button text @click="loadEvolutionCandidates">重试</el-button></p>
      <el-table v-else :data="evolutionCandidates" empty-text="暂无演化候选">
        <el-table-column prop="role_name" label="岗位" min-width="150" />
        <el-table-column prop="skill_name" label="技能" min-width="140" />
        <el-table-column label="变化" min-width="120"><template #default="{ row }">{{ row.snapshot.change.change_label }}</template></el-table-column>
        <el-table-column label="置信度" width="100"><template #default="{ row }">{{ Math.round(row.confidence * 100) }}%</template></el-table-column>
        <el-table-column label="状态" min-width="155"><template #default="{ row }">{{ evolutionLabels[row.status] || row.status }}</template></el-table-column>
        <el-table-column label="操作" width="100"><template #default="{ row }"><el-button text type="primary" @click="openEvolution(row)">查看</el-button></template></el-table-column>
      </el-table>
    </section>
    <el-dialog v-model="evolutionDialog" title="演化候选审核" width="650px">
      <template v-if="evolutionSelected">
        <p>{{ evolutionSelected.role_name }} · {{ evolutionSelected.skill_name }} · {{ evolutionSelected.snapshot.change.change_label }}</p>
        <p>市场需求指标：{{ Math.round(evolutionSelected.snapshot.change.weight_before * 100) }}% → {{ Math.round(evolutionSelected.snapshot.change.weight_after * 100) }}%；置信度 {{ Math.round(evolutionSelected.confidence * 100) }}%。该指标不等同于图谱中的岗位要求权重。</p>
        <p v-for="reason in evolutionSelected.reasons" :key="reason">{{ reason }}</p>
        <p>提交时证据（{{ evolutionSelected.snapshot.evidences.length }} 条）：</p>
        <details v-for="item in evolutionSelected.snapshot.evidences" :key="item.id">
          <summary>{{ item.title }} · {{ item.company }}</summary>
          <p>{{ item.source }} · {{ item.date }} · {{ item.date_status === 'valid' ? '发布日期' : '观察日期或未披露' }}</p>
          <p>{{ item.excerpt }}</p>
          <a v-if="safeSourceUrl(item.source_url)" :href="safeSourceUrl(item.source_url)" target="_blank" rel="noopener noreferrer">查看来源</a>
        </details>
        <p v-if="evolutionSelected.graph_id">目标图谱版本：{{ evolutionSelected.graph_id }}
          <el-button v-if="evolutionSelected.status === 'auto_applied'" text type="primary" @click="router.push({ path: '/graph-governance', query: { graph: evolutionSelected.graph_id } })">查看图谱</el-button>
        </p>
        <p v-if="evolutionSelected.review_note">审核意见：{{ evolutionSelected.review_note }}（{{ evolutionSelected.reviewer_name }}）</p>
        <el-input v-if="evolutionSelected.status === 'pending'" v-model="evolutionNote" type="textarea" :rows="3" placeholder="填写核验结论和理由" />
      </template>
      <template #footer>
        <el-button v-if="evolutionSelected?.status === 'apply_failed' || evolutionSelected?.status === 'applying'" :loading="evolutionBusy" @click="retryEvolution">重试更新</el-button>
        <template v-if="evolutionSelected?.status === 'pending'">
          <el-button type="danger" plain :loading="evolutionBusy" @click="decideEvolution('rejected')">驳回</el-button>
          <el-button type="primary" :loading="evolutionBusy" @click="decideEvolution('accepted_for_governance')">确认，待图谱治理</el-button>
        </template>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="岗位审核详情" size="600px">
      <div v-loading="detailLoading">
        <template v-if="selectedApplication">
          <div class="drawer-status">
            <div><span>审核状态</span><strong>{{ statusLabels[selectedReview?.status ?? 'pending'] }}</strong></div>
            <el-tag :type="statusTypes[selectedReview?.status ?? 'pending']">{{ selectedApplication.role_name }}</el-tag>
          </div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="申请企业">{{ selectedApplication.applicant_company }}</el-descriptions-item>
            <el-descriptions-item label="所属行业">{{ selectedApplication.industry }}</el-descriptions-item>
            <el-descriptions-item label="业务场景">{{ selectedApplication.scenario }}</el-descriptions-item>
            <el-descriptions-item label="新增理由">{{ selectedApplication.reason }}</el-descriptions-item>
            <el-descriptions-item label="申请人证据说明（待核实）">{{ selectedApplication.evidence_summary }}</el-descriptions-item>
          </el-descriptions>

          <section class="source-section" data-testid="review-source-snapshot">
            <h3>雷达来源与证据快照</h3>
            <template v-if="selectedApplication.source_snapshot">
              <p>来源岗位：{{ selectedApplication.source_snapshot.candidate.name }} · 候选 ID：{{ selectedApplication.source_snapshot.candidate_id }}</p>
              <p>提交时采集：{{ selectedApplication.source_snapshot.captured_at }}</p>
              <p>{{ selectedApplication.source_snapshot.note }}</p>
              <template v-if="selectedApplication.source_snapshot.analysis">
                <p>分析 ID：{{ selectedApplication.source_snapshot.analysis.analysis_id }} · 生成时间：{{ selectedApplication.source_snapshot.analysis.generated_at }}</p>
                <p>分析方式 · {{ selectedApplication.source_snapshot.analysis.agent.mode === 'deterministic_fallback' ? '规则兜底' : '模型分析' }}</p>
                <details data-testid="review-generation-info">
                  <summary>生成信息</summary>
                  <p>{{ selectedApplication.source_snapshot.analysis.agent.mode === 'deterministic_fallback' ? '当时配置的模型' : '判据模型' }} · {{ providerName(selectedApplication.source_snapshot.analysis.agent.provider) }} · {{ selectedApplication.source_snapshot.analysis.agent.model }}</p>
                </details>
                <p>{{ selectedApplication.source_snapshot.analysis.comparison.classification.verdict }}</p>
                <p>{{ selectedApplication.source_snapshot.analysis.narrative.summary }}</p>
              </template>
              <p v-else>提交时没有可用的已缓存分析；请结合原始证据审核，系统未补造分析结果。</p>
              <p>{{ selectedApplication.source_snapshot.recruitment_evidence.evidence_gap }}</p>
              <details v-for="posting in selectedApplication.source_snapshot.recruitment_evidence.job_postings" :key="posting.id" class="source-evidence">
                <summary>{{ posting.title }} · {{ posting.company }} · {{ posting.association_type === 'direct_title' ? '同名直接 JD' : '关联 JD' }}</summary>
                <p>证据 ID：{{ posting.id }} · 来源：{{ posting.source }} · 发布时间：{{ posting.published_at || '未披露' }} · 状态：{{ posting.date_status }}</p>
                <p>{{ posting.excerpt }}</p>
                <a v-if="safeSourceUrl(posting.source_url)" :href="safeSourceUrl(posting.source_url)" target="_blank" rel="noopener noreferrer">打开来源</a>
                <details v-if="posting.raw_text"><summary>查看提交时的 JD 原文快照</summary><pre>{{ posting.raw_text }}</pre></details>
              </details>
              <p v-if="selectedApplication.source_snapshot.recruitment_evidence.job_postings.length === 0">提交时没有召回可展示的招聘记录。</p>
            </template>
            <p v-else>此申请没有保存雷达来源快照，可能是手工申请或历史申请。</p>
          </section>

          <div class="detail-section"><h3>核心职责</h3><div class="tag-list"><el-tag v-for="item in selectedApplication.responsibilities" :key="item" effect="plain">{{ item }}</el-tag></div></div>
          <div class="detail-section"><h3>技能与技术栈</h3><div class="tag-list"><el-tag v-for="item in [...selectedApplication.skill_points, ...selectedApplication.tech_stacks]" :key="item" type="success" effect="plain">{{ item }}</el-tag></div></div>
          <section class="detail-section" data-testid="review-history">
            <h3>申请与审核历史</h3>
            <p>仅显示启用记录后的操作，早期历史可能未记录。</p>
            <p v-if="historyError">{{ historyError }} <el-button text @click="loadHistory(selectedApplication.id)">重试</el-button></p>
            <p v-else-if="!history.length">暂无已记录的操作。</p>
            <el-timeline v-else>
              <el-timeline-item v-for="event in history" :key="event.id" :timestamp="event.created_at">
                {{ historyLabels[event.action] || event.action }} · {{ event.actor_name }}（{{ event.actor_role }}）
                <p v-if="event.note">{{ event.note }}</p>
                <details v-if="event.submission_snapshot"><summary>查看当次提交内容</summary>
                  <p>岗位：{{ event.submission_snapshot.role_name }}；理由：{{ event.submission_snapshot.reason }}</p>
                  <p>职责：{{ event.submission_snapshot.responsibilities.join('、') }}</p>
                  <p>技能：{{ event.submission_snapshot.skill_points.join('、') }}</p>
                  <p>证据说明：{{ event.submission_snapshot.evidence_summary }}</p>
                </details>
              </el-timeline-item>
            </el-timeline>
          </section>
          <div class="detail-section"><h3>审核意见</h3><el-input v-model="reviewNote" type="textarea" :rows="4" placeholder="说明通过依据、补证要求或驳回原因" /></div>

          <el-alert v-if="selectedApplication.graph_id" type="success" show-icon :closable="false" title="图谱草稿已生成">
            <template #default>{{ selectedApplication.graph_id }}</template>
          </el-alert>
          <el-alert v-if="selectedApplication.graph_id" type="warning" show-icon :closable="false" title="申请人陈述尚未作为已核实证据写入图谱，请补充证据并确认职责—技能关系。" />
          <div v-if="selectedApplication.graph_id" class="graph-action">
            <el-button type="primary" :icon="'Connection'" @click="router.push({ path: '/graph-governance', query: { graph: selectedApplication.graph_id } })">进入图谱治理</el-button>
          </div>
        </template>
        <el-empty v-else-if="!detailLoading" description="暂无审核详情" />
      </div>
      <template #footer>
        <div class="drawer-actions" v-if="selectedApplication && selectedReview?.status === 'pending'">
          <el-button :loading="actionLoading" @click="applyReview('needs_evidence')">要求补证</el-button>
          <el-button type="danger" plain :loading="actionLoading" @click="applyReview('rejected')">驳回</el-button>
          <el-button type="success" :loading="actionLoading" data-testid="approve-role-application" @click="applyReview('approved')">通过并生成图谱草稿</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.review-page { display: grid; gap: 16px; }
.review-intro { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 23px 26px; border: 1px solid #dfe8f5; border-radius: 8px; background: linear-gradient(110deg, #f2f8ff, #fff 65%); }
.review-intro h2 { margin: 5px 0 7px; color: var(--color-text-primary); font-size: 24px; letter-spacing: 0; }
.review-intro p { max-width: 820px; margin: 0; color: var(--color-text-secondary); line-height: 1.65; }
.review-summary { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.review-summary article { padding: 16px 18px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; }
.review-summary span,
.review-summary strong,
.review-summary small { display: block; }
.review-summary span { color: var(--color-text-secondary); font-size: 13px; }
.review-summary strong { margin: 4px 0; color: var(--color-text-primary); font-size: 26px; }
.review-summary small { color: #8a96a8; line-height: 1.4; }
.review-table-panel { padding: 19px; border: 1px solid var(--color-border); border-radius: 8px; background: #fff; }
.table-heading { margin-bottom: 14px; }
.table-heading h3,
.table-heading p { margin: 0; }
.table-heading h3 { color: var(--color-text-primary); font-size: 17px; }
.table-heading p { margin-top: 4px; color: var(--color-text-secondary); font-size: 13px; }
.drawer-status { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; padding: 14px; border-radius: 7px; background: #f6f9fc; }
.drawer-status span,
.drawer-status strong { display: block; }
.drawer-status span { color: var(--color-text-secondary); font-size: 12px; }
.drawer-status strong { margin-top: 3px; color: var(--color-text-primary); }
.detail-section { margin-top: 20px; }
.detail-section h3 { margin: 0 0 10px; color: var(--color-text-primary); font-size: 15px; }
.source-section { margin-top: 20px; padding: 14px; border: 1px solid var(--color-border); border-radius: 8px; background: #f8fafc; }
.source-section h3 { margin: 0 0 10px; font-size: 15px; }
.source-section p { color: var(--color-text-secondary); line-height: 1.6; overflow-wrap: anywhere; }
.source-evidence { border-top: 1px solid var(--color-border); padding: 10px 0; }
.source-evidence summary { cursor: pointer; color: var(--color-primary); }
.source-evidence pre { white-space: pre-wrap; overflow-wrap: anywhere; }
.tag-list { display: flex; flex-wrap: wrap; gap: 8px; }
.graph-action { margin-top: 12px; }
.drawer-actions { display: flex; justify-content: flex-end; gap: 10px; }
@media (max-width: 900px) { .review-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 640px) { .review-intro { align-items: flex-start; flex-direction: column; } .review-summary { grid-template-columns: 1fr; } }
</style>
