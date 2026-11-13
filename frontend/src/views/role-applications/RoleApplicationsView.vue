<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createRoleApplication,
  deleteRoleApplication,
  listRoleApplications,
  listRoleApplicationHistory,
  type RoleApplicationEvent,
  updateRoleApplication,
  type RoleApplicationPayload,
} from '@/api/roleApplications'
import { useRoleApplicationDraftStore } from '@/stores/roleApplicationDraft'
import type { RoleApplication } from '@/types/domain'

interface ApplicationForm {
  role_name: string
  applicant_company: string
  applicant_name: string
  industry: string
  scenario: string
  reason: string
  responsibilitiesText: string
  techStacksText: string
  skillPointsText: string
  evidence_summary: string
  evidence_count: number
}

const applications = ref<RoleApplication[]>([])
const submitting = ref(false)
const deletingId = ref('')
const historyVisible = ref(false)
const historyLoading = ref(false)
const historyError = ref('')
const historyEvents = ref<RoleApplicationEvent[]>([])
const historyLabels: Record<string, string> = { submitted: '提交申请', resubmitted: '重新提交', needs_evidence: '要求补证', approved: '审核通过', rejected: '审核驳回', withdrawn: '撤回申请' }
async function openHistory(id: string) {
  historyVisible.value = true
  historyLoading.value = true
  historyError.value = ''
  historyEvents.value = []
  try { historyEvents.value = await listRoleApplicationHistory(id) }
  catch { historyError.value = '历史记录加载失败，请关闭后重试。' }
  finally { historyLoading.value = false }
}
const submitError = ref('')
const formRef = ref()
const editingApplicationId = ref('')
const draftSourceName = ref('')
const sourceCandidateId = ref<string | null>(null)
const draftImported = ref(false)
const draftStore = useRoleApplicationDraftStore()
const form = reactive<ApplicationForm>({
  role_name: '',
  applicant_company: '星河智能制造',
  applicant_name: '企业管理员',
  industry: '',
  scenario: '',
  reason: '',
  responsibilitiesText: '',
  techStacksText: '',
  skillPointsText: '',
  evidence_summary: '',
  evidence_count: 0,
})

const statusLabels: Record<RoleApplication['status'], string> = {
  draft: '草稿',
  submitted: '待专家审核',
  needs_evidence: '需补充证据',
  approved: '已通过',
  rejected: '已驳回',
}

const statusTypes: Record<RoleApplication['status'], 'info' | 'warning' | 'success' | 'danger'> = {
  draft: 'info',
  submitted: 'warning',
  needs_evidence: 'warning',
  approved: 'success',
  rejected: 'danger',
}

const rules = {
  role_name: [{ required: true, message: '请输入岗位名称', trigger: 'blur' }],
  applicant_company: [{ required: true, message: '请输入企业名称', trigger: 'blur' }],
  industry: [{ required: true, message: '请输入行业', trigger: 'blur' }],
  scenario: [{ required: true, message: '请输入应用场景', trigger: 'blur' }],
  reason: [{ required: true, message: '请说明为什么需要新增岗位', trigger: 'blur' }],
  responsibilitiesText: [{ required: true, message: '请填写核心职责', trigger: 'blur' }],
  skillPointsText: [{ required: true, message: '请填写技能点', trigger: 'blur' }],
  evidence_summary: [{ required: true, message: '请填写证据说明', trigger: 'blur' }],
}

const pendingCount = computed(() => applications.value.filter((item) => item.status === 'submitted').length)
const isEditing = computed(() => Boolean(editingApplicationId.value))

function splitLines(value: string) {
  return value.split(/\n|,|，/).map((item) => item.trim()).filter(Boolean)
}

function resetForm() {
  editingApplicationId.value = ''
  form.role_name = ''
  form.industry = ''
  form.scenario = ''
  form.reason = ''
  form.responsibilitiesText = ''
  form.techStacksText = ''
  form.skillPointsText = ''
  form.evidence_summary = ''
  form.evidence_count = 0
  draftSourceName.value = ''
  sourceCandidateId.value = null
  draftImported.value = false
}

async function clearEntireForm() {
  try {
    await ElMessageBox.confirm(
      '将清空表单中所有已填写内容（含岗位名称、行业、职责、技术栈、技能点与证据说明），此操作不可撤销，确定继续吗？',
      '一键清空表单',
      { type: 'warning', confirmButtonText: '全部清空', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  resetForm()
  form.applicant_company = ''
  form.applicant_name = ''
  submitError.value = ''
  const formInstance = formRef.value as { clearValidate: () => void } | undefined
  formInstance?.clearValidate?.()
  ElMessage.success('表单已全部清空')
}

function applyDraftFromRadar() {
  const consumed = draftStore.consumeDraft()
  if (!consumed) return false
  editingApplicationId.value = ''
  form.role_name = consumed.draft.role_name ?? form.role_name
  if (consumed.draft.industry !== undefined) form.industry = consumed.draft.industry
  if (consumed.draft.scenario !== undefined) form.scenario = consumed.draft.scenario
  if (consumed.draft.reason !== undefined) form.reason = consumed.draft.reason
  if (consumed.draft.responsibilitiesText !== undefined) form.responsibilitiesText = consumed.draft.responsibilitiesText
  if (consumed.draft.techStacksText !== undefined) form.techStacksText = consumed.draft.techStacksText
  if (consumed.draft.skillPointsText !== undefined) form.skillPointsText = consumed.draft.skillPointsText
  if (consumed.draft.evidence_summary !== undefined) form.evidence_summary = consumed.draft.evidence_summary
  if (typeof consumed.draft.evidence_count === 'number') form.evidence_count = consumed.draft.evidence_count
  draftSourceName.value = consumed.meta.source_role_name
  sourceCandidateId.value = consumed.meta.source_role_id
  draftImported.value = true
  submitError.value = ''
  window.scrollTo({ top: 0, behavior: 'smooth' })
  return true
}

function buildPayload(): RoleApplicationPayload {
  return {
    role_name: form.role_name,
    applicant_company: form.applicant_company,
    applicant_name: form.applicant_name,
    industry: form.industry,
    scenario: form.scenario,
    reason: form.reason,
    responsibilities: splitLines(form.responsibilitiesText),
    tech_stacks: splitLines(form.techStacksText),
    skill_points: splitLines(form.skillPointsText),
    evidence_summary: form.evidence_summary,
    evidence_count: form.evidence_count,
    source_candidate_id: sourceCandidateId.value,
  }
}

function fillForm(application: RoleApplication) {
  editingApplicationId.value = application.id
  form.role_name = application.role_name
  form.applicant_company = application.applicant_company
  form.applicant_name = application.applicant_name
  form.industry = application.industry
  form.scenario = application.scenario
  form.reason = application.reason
  form.responsibilitiesText = application.responsibilities.join('\n')
  form.techStacksText = application.tech_stacks.join('\n')
  form.skillPointsText = application.skill_points.join('\n')
  form.evidence_summary = application.evidence_summary
  form.evidence_count = application.evidence_count
  sourceCandidateId.value = application.source_candidate_id ?? null
  draftSourceName.value = application.source_snapshot?.candidate.name ?? ''
  draftImported.value = Boolean(sourceCandidateId.value)
  submitError.value = ''
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function canEditApplication(application: RoleApplication) {
  return application.status !== 'approved'
}

function canDeleteApplication(application: RoleApplication) {
  return application.status !== 'approved'
}

async function submitApplication() {
  const formInstance = formRef.value as { validate: () => Promise<boolean> } | undefined
  if (!formInstance) return
  submitError.value = ''
  try {
    await formInstance.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    const payload = buildPayload()
    const editId = editingApplicationId.value
    const application = editId
      ? await updateRoleApplication(editId, payload)
      : await createRoleApplication(payload)
    applications.value = [application, ...applications.value.filter((item) => item.id !== application.id)]
    resetForm()
    submitError.value = ''
    ElMessage.success(editId ? '岗位申请已重新提交，等待专家审核' : '新增岗位申请已提交，等待专家 / 系统管理员审核')
  } catch (error) {
    submitError.value = error instanceof Error ? error.message : (editingApplicationId.value ? '重新提交失败' : '提交失败')
    ElMessage.error(`${editingApplicationId.value ? '重新提交失败' : '提交失败'}：${submitError.value}`)
  } finally {
    submitting.value = false
  }
}

async function removeApplication(application: RoleApplication) {
  if (!canDeleteApplication(application)) {
    ElMessage.warning('已通过的申请不能删除')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确定撤回“${application.role_name}”这条岗位申请吗？撤回后不再进入审核，操作记录仍会保留。`,
      '撤回岗位申请',
      { type: 'warning', confirmButtonText: '撤回', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  deletingId.value = application.id
  try {
    await deleteRoleApplication(application.id)
    applications.value = applications.value.filter((item) => item.id !== application.id)
    if (editingApplicationId.value === application.id) resetForm()
    ElMessage.success('岗位申请已撤回，操作记录已保留')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '删除失败')
  } finally {
    deletingId.value = ''
  }
}

onMounted(async () => {
  applications.value = await listRoleApplications()
  if (applyDraftFromRadar()) {
    ElMessage.success(`已从「${draftSourceName.value}」的雷达结果带入表单，请检查后再提交`)
  }
})
</script>

<template>
  <div class="page-grid">
    <section class="panel">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">企业新增岗位申请</h2>
          <p class="page-lead">
            企业管理员可以发起新增岗位候选，提交岗位定义、职责、技术栈、技能点和证据说明。申请进入专家审核中心后，只有专家 / 系统管理员可以通过、补证或驳回。
          </p>
        </div>
        <el-tag type="warning" data-testid="pending-application-count">
          {{ pendingCount }} 个待审核
        </el-tag>
      </div>
      <el-steps :active="2" finish-status="success">
        <el-step title="企业提交" description="岗位候选与证据" />
        <el-step title="系统预检" description="字段完整性和证据门控" />
        <el-step title="专家审核" description="修改、补证或发布" />
        <el-step title="写入图谱" description="形成正式岗位版本" />
      </el-steps>
    </section>

    <div class="page-grid application-layout">
      <section class="panel">
        <div class="form-title-row">
          <h2 class="panel-title">{{ isEditing ? '重新编辑申请' : '申请表单' }}</h2>
          <div class="form-title-actions">
            <el-tag v-if="isEditing" type="warning" effect="light">编辑后将重新进入专家审核</el-tag>
            <el-button
              size="small"
              type="danger"
              plain
              data-testid="clear-role-application-form"
              @click="clearEntireForm"
            >
              一键清空
            </el-button>
          </div>
        </div>
        <el-alert
          v-if="draftImported"
          class="draft-banner"
          :title="`已从新岗位雷达「${draftSourceName}」带入表单`"
          description="提交时由服务端保存该候选的招聘证据与已缓存分析快照；若希望包含岗位判据，请先在雷达中打开判据分析。缺少分析时会明确标注。"
          type="success"
          show-icon
          :closable="false"
          data-testid="role-application-draft-banner"
        />
        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          data-testid="role-application-form"
        >
          <div class="form-grid">
            <el-form-item label="岗位名称" prop="role_name" data-testid="role-application-role-name">
              <el-input v-model="form.role_name" placeholder="例如：具身智能数据工程师" />
            </el-form-item>
            <el-form-item label="所属行业" prop="industry" data-testid="role-application-industry">
              <el-input v-model="form.industry" placeholder="例如：智能制造 / 机器人 / 工业互联网" />
            </el-form-item>
            <el-form-item label="企业名称" prop="applicant_company" data-testid="role-application-company">
              <el-input v-model="form.applicant_company" />
            </el-form-item>
            <el-form-item label="申请人" prop="applicant_name" data-testid="role-application-applicant">
              <el-input v-model="form.applicant_name" />
            </el-form-item>
          </div>
          <el-form-item label="应用场景" prop="scenario" data-testid="role-application-scenario">
            <el-input v-model="form.scenario" placeholder="这个岗位在哪些业务场景中出现" />
          </el-form-item>
          <el-form-item label="新增理由" prop="reason" data-testid="role-application-reason">
            <el-input v-model="form.reason" type="textarea" :rows="3" placeholder="说明它为什么不是旧岗位改名，而是职责或技能组合发生实质变化" />
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="核心职责" prop="responsibilitiesText" data-testid="role-application-responsibilities">
              <el-input v-model="form.responsibilitiesText" type="textarea" :rows="5" placeholder="每行一个职责" />
            </el-form-item>
            <el-form-item label="技术栈" prop="techStacksText" data-testid="role-application-tech-stacks">
              <el-input v-model="form.techStacksText" type="textarea" :rows="5" placeholder="每行一个技术栈，例如机器人中间件" />
            </el-form-item>
            <el-form-item label="技能点" prop="skillPointsText" data-testid="role-application-skill-points">
              <el-input v-model="form.skillPointsText" type="textarea" :rows="5" placeholder="每行一个技能点，例如 ROS2 通信机制" />
            </el-form-item>
            <el-form-item label="证据数量">
              <el-input-number v-model="form.evidence_count" :min="0" :max="999" />
            </el-form-item>
          </div>
          <el-form-item label="证据说明" prop="evidence_summary" data-testid="role-application-evidence-summary">
            <el-input v-model="form.evidence_summary" type="textarea" :rows="3" placeholder="说明来自哪些 JD、报告、访谈或业务材料；不要上传敏感原文" />
          </el-form-item>
          <el-alert
            v-if="submitError"
            :title="submitError"
            type="error"
            show-icon
            :closable="false"
            data-testid="role-application-submit-error"
          />
          <el-alert
            v-if="isEditing"
            title="当前正在修改历史申请"
            description="保存后会清空原审核意见，将状态改为“待专家审核”。如果只是想放弃这条记录，可在右侧列表点击删除。"
            type="warning"
            show-icon
            :closable="false"
          />
          <el-alert
            title="提交后不可直接进入正式图谱"
            description="系统只会创建待审核记录，最终发布必须由专家 / 系统管理员完成。"
            type="info"
            show-icon
            :closable="false"
          />
          <el-button
            type="primary"
            class="submit-button"
            :loading="submitting"
            data-testid="submit-role-application"
            @click="submitApplication"
          >
            {{ isEditing ? '重新提交申请' : '提交给专家审核' }}
          </el-button>
          <el-button
            v-if="isEditing"
            class="submit-button secondary-submit-button"
            plain
            data-testid="cancel-edit-role-application"
            @click="resetForm"
          >
            取消编辑，重新填写
          </el-button>
        </el-form>
      </section>

      <section class="panel">
        <h2 class="panel-title">我的申请</h2>
        <el-table :data="applications" data-testid="role-application-table">
          <el-table-column prop="role_name" label="岗位" min-width="150" />
          <el-table-column prop="industry" label="行业" width="120" />
          <el-table-column prop="evidence_count" label="证据" width="80" />
          <el-table-column label="状态" width="130">
            <template #default="{ row }: { row: RoleApplication }">
              <el-tag :type="statusTypes[row.status]">
                {{ statusLabels[row.status] }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="submitted_at" label="提交时间" min-width="150" />
          <el-table-column label="操作" width="190" fixed="right">
            <template #default="{ row }: { row: RoleApplication }">
              <div class="table-actions">
                <el-button text type="primary" @click="openHistory(row.id)">历史</el-button>
                <el-button
                  size="small"
                  type="primary"
                  plain
                  :disabled="!canEditApplication(row)"
                  :data-testid="`edit-role-application-${row.id}`"
                  @click="fillForm(row)"
                >
                  重新编辑
                </el-button>
                <el-button
                  size="small"
                  type="danger"
                  plain
                  :loading="deletingId === row.id"
                  :disabled="!canDeleteApplication(row)"
                  :data-testid="`delete-role-application-${row.id}`"
                  @click="removeApplication(row)"
                >
                  删除
                </el-button>
              </div>
            </template>
          </el-table-column>
        </el-table>
      </section>
    </div>
  </div>
  <el-dialog v-model="historyVisible" title="申请与审核历史" width="600px">
    <div v-loading="historyLoading">
      <p>仅显示启用记录后的操作，早期历史可能未记录。</p>
      <p v-if="historyError">{{ historyError }}</p>
      <p v-else-if="!historyEvents.length && !historyLoading">暂无已记录的操作。</p>
      <el-timeline v-else>
        <el-timeline-item v-for="event in historyEvents" :key="event.id" :timestamp="event.created_at">
          {{ historyLabels[event.action] || event.action }} · {{ event.actor_name }}（{{ event.actor_role }}）
          <p v-if="event.note">{{ event.note }}</p>
        </el-timeline-item>
      </el-timeline>
    </div>
  </el-dialog>
</template>

<style scoped>
.application-layout {
  grid-template-columns: minmax(0, 1.2fr) minmax(420px, 0.8fr);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.submit-button {
  margin-top: 16px;
  width: 100%;
}

.secondary-submit-button {
  margin-top: 10px;
}

.form-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.form-title-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.draft-banner {
  margin-bottom: 14px;
}

.table-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
