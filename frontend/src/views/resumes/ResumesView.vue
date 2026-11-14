<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { UploadFile, UploadInstance } from 'element-plus'
import { ElMessage, ElMessageBox } from 'element-plus'
import DataState from '@/components/DataState.vue'
import ResumeSkillAudit from '@/components/ResumeSkillAudit.vue'
import ResumeQualityHeader from './ResumeQualityHeader.vue'
import ResumeArchive from './ResumeArchive.vue'
import ResumeEvidenceDrawer from './ResumeEvidenceDrawer.vue'
import ResumeAuditBar from './ResumeAuditBar.vue'
import { classifyResumeSegments, confirmResumeProfile, deleteResume, listResumes, createResumeParseTask, getResumeProfile, updateResumeProfile, uploadResume, type ResumeUploadResult } from '@/api/resumes'
import { useAsync } from '@/composables/useAsync'
import { useFileUpload } from '@/composables/useFileUpload'
import { useMatchingStore } from '@/stores/matching'
import { useAppStore } from '@/stores/app'
import { useBackgroundTaskStore, taskIsActive } from '@/stores/backgroundTasks'
import { useResumeStore } from '@/stores/resume'
import type { ResumeEducation, ResumeProfile, ResumeProject, ResumeReviewSummary, ResumeSkill, ResumeWorkExperience } from '@/types/domain'

const archiveRefresh = ref(0)
const appStore = useAppStore()
const resumeStore = useResumeStore()
const background = useBackgroundTaskStore()
resumeStore.setOwner(appStore.authUser?.id ?? '')
const matchingStore = useMatchingStore()
const router = useRouter()
const profile = ref<ResumeProfile | null>(null)
const activeStep = ref(0)
const route = useRoute()
const resumeId = ref(typeof route.query.resume === 'string' ? route.query.resume : resumeStore.resumeId)
const uploadRef = ref<UploadInstance>()
const cancelLoading = ref(false)
const uploadedFilename = ref('')
const parseProgress = ref(0)
const parseMessage = ref('等待开始解析')
const activeBlockId = ref<string | null>(null)
const dismissedBlocks = ref<string[]>([])
const manualEntries = ref<Array<{ section: string; text: string; block_id: string }>>([])
const evidenceOpen = ref(false)
const { status, errorText, run, reset: resetAsync } = useAsync()

const upload = useFileUpload<ResumeUploadResult>({
  allowedExtensions: ['.pdf', '.doc', '.docx'],
  allowedMimeTypes: [
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  ],
  maxSizeMb: 15,
})
const canUpload = upload.canUpload
const isParsing = computed(() => status.value === 'loading' && Boolean(resumeId.value) && !profile.value)
const canCancel = computed(
  () => !isParsing.value && (upload.selectedFile.value !== null || upload.state.uploading || activeStep.value === 2),
)

const blockList = computed(() => profile.value?.blocks ?? [])
const blockById = computed(() => new Map(blockList.value.map((block) => [block.block_id, block])))
const diagnostics = computed(() => profile.value?.diagnostics ?? [])
const unclassifiedIds = computed(() =>
  (profile.value?.unclassified ?? []).filter((blockId) => !dismissedBlocks.value.includes(blockId)),
)
const highlightedBlockIds = computed(() => (activeBlockId.value ? [activeBlockId.value] : []))
const reviewSummary = computed<ResumeReviewSummary>(() => {
  const current = profile.value
  if (current?.review_summary) {
    return {
      ...current.review_summary,
      experience: current.review_summary.experience ?? {
        total: current.experience?.length ?? 0,
        confirmed: (current.experience ?? []).filter((item) => item.review_status === 'confirmed').length,
      },
      unclassified: Math.max(0, current.review_summary.unclassified - dismissedBlocks.value.length),
    }
  }
  const skills = current?.skills ?? []
  const projects = current?.projects ?? []
  const education = current?.education ?? []
  const experience = current?.experience ?? []
  const countStatus = (status: string) =>
    skills.filter((item) => (item.review_status ?? 'pending') === status).length
  return {
    blocks: current?.blocks?.length ?? 0,
    items: skills.length + projects.length + education.length + experience.length,
    anchored: [...skills, ...projects, ...education, ...experience].filter(
      (item) => (item.evidence_refs ?? []).length > 0,
    ).length,
    unclassified: unclassifiedIds.value.length,
    skills: {
      total: skills.length,
      confirmed: countStatus('confirmed'),
      needs_evidence: countStatus('needs_evidence'),
      pending: countStatus('pending'),
      rejected: countStatus('rejected'),
    },
    projects: { total: projects.length, confirmed: projects.filter((item) => item.review_status === 'confirmed').length },
    education: { total: education.length, confirmed: education.filter((item) => item.review_status === 'confirmed').length },
    experience: { total: experience.length, confirmed: experience.filter((item) => item.review_status === 'confirmed').length },
  }
})

const skillsNeedingEvidence = computed(
  () => reviewSummary.value.skills.needs_evidence + reviewSummary.value.skills.pending,
)
const lowConfidenceCount = computed(
  () => blockList.value.filter((block) => typeof block.confidence === 'number' && block.confidence < 0.7).length,
)

function itemHighlighted(refs?: string[]) {
  return Boolean(refs?.some((blockId) => highlightedBlockIds.value.includes(blockId)))
}

function openEvidence(refs?: string[]) {
  if (refs?.length) activeBlockId.value = refs[0]
  evidenceOpen.value = true
}

function focusRefs(refs?: string[]) {
  if (!refs?.length) return
  activeBlockId.value = refs[0]
  evidenceOpen.value = true
}

function selectBlock(blockId: string | null) {
  activeBlockId.value = blockId
}

function classifyBlock(blockId: string, section: string) {
  const block = blockById.value.get(blockId)
  if (!block) return
  manualEntries.value = [...manualEntries.value, { section, text: block.text, block_id: blockId }]
  dismissBlock(blockId)
  ElMessage.success(`已归入「${section}」，保存审核后生效`)
}

const classifying = ref(false)
async function classifyRemaining() {
  if (!profile.value || classifying.value) return
  const id = resumeId.value
  classifying.value = true
  try {
    const groups = await classifyResumeSegments(id, unclassifiedIds.value.slice(0, 80))
    if (resumeId.value !== id || !profile.value) return
    const entries = unclassifiedIds.value.flatMap(block_id => {
      const block = blockById.value.get(block_id)
      return groups[block_id] && block ? [{ block_id, section: groups[block_id], text: block.text }] : []
    })
    if (!entries.length) { ElMessage.info('没有找到可以可靠归类的段落'); return }
    const updated = await updateResumeProfile(id, { ...profile.value, basic_info: {
      ...profile.value.basic_info, _manual_entries: [...manualEntries.value, ...entries],
      _dismissed_unclassified: [...dismissedBlocks.value, ...entries.map(entry => entry.block_id)],
    } })
    if (resumeId.value !== id) return
    profile.value = updated
    hydrateReviewState(updated)
    resumeStore.setProfile(updated)
    ElMessage.success(`已归类并保存 ${entries.length} 段原文`)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '归类失败，请重试')
  } finally {
    classifying.value = false
  }
}

function manualEntriesFor(section: string) {
  return manualEntries.value.filter((entry) => entry.section === section)
}

function dismissBlock(blockId: string) {
  dismissedBlocks.value = [...new Set([...dismissedBlocks.value, blockId])]
  if (activeBlockId.value === blockId) activeBlockId.value = null
}

function hydrateReviewState(source: ResumeProfile) {
  const basic = (source.basic_info ?? {}) as Record<string, unknown>
  manualEntries.value = Array.isArray(basic._manual_entries)
    ? (basic._manual_entries as Array<{ section: string; text: string; block_id: string }>)
    : []
  dismissedBlocks.value = Array.isArray(basic._dismissed_unclassified)
    ? (basic._dismissed_unclassified as string[])
    : []
}

function statusLabel(value: string) {
  if (value === 'confirmed') return '已确认'
  if (value === 'needs_evidence') return '证据不足'
  if (value === 'pending') return '待确认'
  if (value === 'missing') return '未提取'
  return '已提取'
}

function statusType(value: string): 'success' | 'warning' | 'info' | 'danger' {
  if (value === 'confirmed' || value === 'extracted') return 'success'
  if (value === 'needs_evidence') return 'warning'
  if (value === 'missing' || value === 'rejected') return 'danger'
  return 'info'
}

const basicProfileItems = computed(() => {
  const currentProfile = profile.value
  if (!currentProfile) return []

  const basic = currentProfile.basic_info as Record<string, unknown>
  const anchors = (basic._anchors ?? {}) as Record<string, string>
  const build = (label: string, key: string, raw: unknown) => {
    const text = typeof raw === 'string' || typeof raw === 'number' ? String(raw).trim() : ''
    const pending = text === '待确认' || text === '待确认候选人'
    const present = Boolean(text) && !pending
    return {
      label,
      key,
      display: present ? text : pending ? '待确认' : '无',
      status: present ? 'extracted' : pending ? 'pending' : 'missing',
      block_id: anchors[key] ?? null,
    }
  }
  const pick = (...keys: string[]) => keys.map((key) => basic[key]).find((value) => Boolean(value))
  return [
    build('姓名', 'name', pick('name') ?? currentProfile.name),
    build('应聘岗位', 'title', pick('title', 'target_position', 'target_direction') ?? currentProfile.title),
    build('电话', 'phone', pick('phone', 'mobile', 'telephone')),
    build('邮箱', 'email', pick('email')),
    build('性别', 'gender', pick('gender', 'sex')),
  ]
})
const basicsPending = computed(
  () => basicProfileItems.value.filter((item) => item.status !== 'extracted').length,
)

const educationRows = computed(() => {
  const formatDate = (value: string | null | undefined) => value?.replace('-', '.') || '时间待确认'
  return (profile.value?.education ?? []).map((item: ResumeEducation, index: number) => ({
    index,
    period: item.start_date || item.end_date ? `${formatDate(item.start_date)} – ${formatDate(item.end_date)}` : '时间待确认',
    school: item.school?.trim() || item.university?.trim() || '院校待确认',
    tags: item.school_tags ?? [],
    major: item.major?.trim() || '专业待确认',
    degree: item.degree_label?.trim() || item.degree_level?.trim() || item.degree?.trim() || '学历待确认',
    refs: item.evidence_refs ?? [],
    quote: item.evidence_quote ?? '',
    status: item.review_status ?? 'extracted',
    confidence: item.confidence,
  }))
})
const experienceRows = computed(() => {
  const formatDate = (value: string | null | undefined) => value?.replace('-', '.') || ''
  return (profile.value?.experience ?? []).map((item: ResumeWorkExperience, index: number) => ({
    ...item,
    index,
    company: item.company?.trim() || '公司待确认',
    title: item.title?.trim() || '职位待确认',
    period: [formatDate(item.start_date), formatDate(item.end_date)].filter(Boolean).join(' – ') || '时间待确认',
    refs: item.evidence_refs ?? [],
    responsibilities: item.responsibilities ?? [],
    status: item.review_status ?? 'extracted',
  }))
})
const projectRows = computed(() => {
  const formatDate = (value: string | null | undefined) => value?.replace('-', '.') || '时间待确认'
  return (profile.value?.projects ?? []).map((project: ResumeProject, index: number) => ({
    ...project,
    index,
    period: project.start_date || project.end_date
      ? `${formatDate(project.start_date)} – ${formatDate(project.end_date)}`
      : '时间待确认',
    technologies: project.technologies ?? [],
    responsibilities: project.responsibilities ?? [],
    refs: project.evidence_refs ?? [],
    status: project.review_status ?? 'extracted',
  }))
})

async function persistProfile() {
  if (!profile.value) return
  try {
    const saved = await updateResumeProfile(resumeId.value, profile.value)
    profile.value = saved
    resumeStore.setProfile(saved)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '保存审核状态失败')
  }
}

function toggleProjectConfirm(index: number) {
  const project = profile.value?.projects?.[index]
  if (!project || !profile.value) return
  const next = project.review_status === 'confirmed' ? 'extracted' : 'confirmed'
  profile.value.projects[index] = {
    ...project,
    review_status: next,
    candidate: project.source === 'deepseek_semantic' ? next !== 'confirmed' : project.candidate,
  }
  void persistProfile()
}

function confirmAllProjects() {
  if (!profile.value) return
  profile.value.projects = profile.value.projects.map((project) => ({
    ...project,
    review_status: 'confirmed',
    candidate: project.source === 'deepseek_semantic' ? false : project.candidate,
  }))
  void persistProfile()
}

function toggleExperienceConfirm(index: number) {
  const record = profile.value?.experience?.[index]
  if (!record || !profile.value) return
  const next = record.review_status === 'confirmed' ? 'extracted' : 'confirmed'
  profile.value.experience[index] = { ...record, review_status: next }
  void persistProfile()
}

function confirmAllExperience() {
  if (!profile.value) return
  profile.value.experience = profile.value.experience.map((item) => ({ ...item, review_status: 'confirmed' }))
  void persistProfile()
}

function toggleEducationConfirm(index: number) {
  const record = profile.value?.education?.[index]
  if (!record || !profile.value) return
  const next = record.review_status === 'confirmed' ? 'extracted' : 'confirmed'
  profile.value.education[index] = { ...record, review_status: next }
  void persistProfile()
}

function handleFileChange(uploadFile: UploadFile) {
  if (!uploadFile.raw) return
  const accepted = upload.setFile(uploadFile.raw)
  if (accepted) activeStep.value = 1
}

async function submitUpload() {
  const result = await upload.upload((file, onProgress, signal) => uploadResume(file, onProgress, signal, 'private'))
  if (!result) return
  archiveRefresh.value += 1
  resumeId.value = result.resume_id
  uploadedFilename.value = result.original_filename ?? result.filename
  resumeStore.setResumeId(result.resume_id)
  parseProgress.value = 0
  parseMessage.value = '等待开始解析'
  activeStep.value = 2
  ElMessage.success('简历上传完成，已进入解析队列')
  await submitParse(result.resume_id)
}

async function submitParse(id = resumeId.value) {
  const targetResumeId = id || resumeId.value
  if (!targetResumeId || isParsing.value) return
  resumeId.value = targetResumeId
  activeStep.value = 2
  status.value = 'loading'
  try {
    await background.submit('resume', () => createResumeParseTask(targetResumeId), targetResumeId)
  } catch (error) {
    status.value = 'error'
    errorText.value = error instanceof Error ? error.message : '简历解析失败'
  }
}

watch(() => background.latest('resume', typeof route.query.task === 'string' ? route.query.task : undefined), async task => {
  if (!task || task.resume_id !== resumeId.value) return
  parseProgress.value = task.progress
  parseMessage.value = task.message || '正在解析简历'
  if (taskIsActive(task.status)) { status.value = 'loading'; activeStep.value = 2; return }
  if (task.status === 'failed') { status.value = 'error'; errorText.value = task.error || task.message || '简历解析失败'; return }
  if (task.status === 'cancelled') { status.value = 'idle'; return }
  const id = resumeId.value
  const owner = appStore.authUser?.id
  const parsed = await run(() => getResumeProfile(id))
  if (!parsed || resumeId.value !== id || appStore.authUser?.id !== owner) return
  profile.value = parsed
  hydrateReviewState(parsed)
  resumeStore.setProfile(parsed)
  activeStep.value = parsed.confirmed ? 4 : 3
  activeBlockId.value = parsed.blocks?.[0]?.block_id ?? null
}, { immediate: true })

function clearUploadWorkspace(message = '') {
  upload.reset(message)
  resetAsync()
  uploadRef.value?.clearFiles()
  resumeId.value = ''
  profile.value = null
  uploadedFilename.value = ''
  parseProgress.value = 0
  parseMessage.value = '等待开始解析'
  activeStep.value = 0
  activeBlockId.value = null
  dismissedBlocks.value = []
  manualEntries.value = []
  evidenceOpen.value = false
  resumeStore.reset()
}

function startAnotherResume() {
  clearUploadWorkspace()
  matchingStore.clearResumeContext()
  ElMessage.success('已回到上传步骤，可以解析另一份简历')
}

function clearStaleResumeSession() {
  if (!errorText.value.toLowerCase().includes('not found')) return false
  clearUploadWorkspace()
  return true
}

function goToMatching() {
  matchingStore.setResumeId(resumeId.value)
  void router.push({ name: 'matching' })
}

async function cancelUpload() {
  if (upload.state.uploading) {
    upload.cancel()
    clearUploadWorkspace('上传已取消')
    ElMessage.info('上传已取消')
    return
  }

  if (activeStep.value === 2 && resumeId.value) {
    try { await ElMessageBox.confirm('取消将删除这份已上传的简历档案及关联记录。是否继续？', '删除简历档案', { confirmButtonText: '删除', cancelButtonText: '保留', type: 'warning' }) }
    catch { return }
    cancelLoading.value = true
    try {
      await deleteResume(resumeId.value)
      archiveRefresh.value += 1
      clearUploadWorkspace()
      ElMessage.success('已取消上传并删除服务端文件')
    } catch (error) {
      if (error instanceof Error && error.message === 'Resume not found') {
        clearUploadWorkspace()
        ElMessage.info('服务端文件已不存在，已清除本地上传状态')
        return
      }
      ElMessage.error(error instanceof Error ? error.message : '取消上传失败')
    } finally {
      cancelLoading.value = false
    }
    return
  }

  clearUploadWorkspace()
  ElMessage.info('已清除待上传文件')
}

async function confirmProfile() {
  if (!profile.value) return
  const enriched: ResumeProfile = {
    ...profile.value,
    basic_info: {
      ...(profile.value.basic_info ?? {}),
      _manual_entries: manualEntries.value,
      _dismissed_unclassified: dismissedBlocks.value,
    },
  }
  const saved = await run(() => updateResumeProfile(resumeId.value, enriched))
  if (!saved) return
  const confirmed = await run(() => confirmResumeProfile(resumeId.value, { confirmed: true }))
  profile.value = confirmed ?? { ...enriched, confirmed: true }
  if (profile.value) resumeStore.setProfile(profile.value)
  activeStep.value = 4
  ElMessage.success('人才画像已确认，可进入人岗匹配')
}

const savingSkills = ref(false)
async function saveAllSkills(skills: ResumeSkill[]) {
  if (!profile.value || savingSkills.value) return
  const id = resumeId.value
  savingSkills.value = true
  try {
    const saved = await updateResumeProfile(id, { ...profile.value, skills })
    if (resumeId.value !== id) return
    profile.value = saved
    resumeStore.setProfile(saved)
    ElMessage.success('技能确认已保存')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '技能确认保存失败')
  } finally {
    savingSkills.value = false
  }
}

function updateSkills(skills: ResumeSkill[]) {
  if (!profile.value) return
  profile.value = { ...profile.value, skills, review_summary: undefined }
  resumeStore.setProfile(profile.value)
}

function archiveDeleted(id: string) {
  for (const entry of [...background.entries]) {
    if (entry.kind === 'resume' && entry.resourceId === id) background.remove(entry.key)
  }
  if (resumeId.value === id) { clearUploadWorkspace(); matchingStore.clearResumeContext() }
}
async function openArchivedResume(item: ResumeUploadResult) {
  if (upload.state.uploading) { ElMessage.info('请等待当前上传完成'); return }
  clearUploadWorkspace()
  matchingStore.clearResumeContext()
  resumeId.value = item.resume_id
  uploadedFilename.value = item.original_filename ?? item.filename
  resumeStore.setResumeId(item.resume_id)
  if (route.query.task || route.query.resume) await router.replace({ query: {} })
  activeStep.value = 2
  if (!['parsed', 'confirmed'].includes(item.status ?? '')) return
  const id = item.resume_id
  const restored = await run(() => getResumeProfile(id))
  if (!restored || resumeId.value !== id) return
  profile.value = restored
  hydrateReviewState(restored)
  resumeStore.setProfile(restored)
  activeStep.value = restored.confirmed ? 4 : 3
  activeBlockId.value = restored.blocks?.[0]?.block_id ?? null
}

onMounted(async () => {
  if (!resumeId.value) {
    try {
      const history = await listResumes()
      const latest = history[0]
      if (latest) {
        resumeId.value = latest.resume_id
        uploadedFilename.value = latest.original_filename ?? latest.filename
        resumeStore.setResumeId(latest.resume_id)
      }
    } catch {
      // The regular profile request below will surface actionable API errors.
    }
  }
  if (!resumeId.value) return
  const task = background.latest('resume')
  if (task?.resume_id === resumeId.value && taskIsActive(task.status)) {
    status.value = 'loading'
    activeStep.value = 2
    parseProgress.value = task.progress
    parseMessage.value = task.message || '正在解析简历'
    return
  }
  const restored = await run(() => getResumeProfile(resumeId.value))
  if (!restored) {
    if (errorText.value.toLowerCase().includes('resume not found')) clearStaleResumeSession()
    else { status.value = 'idle'; errorText.value = ''; activeStep.value = 2 }
    return
  }
  profile.value = restored
  hydrateReviewState(restored)
  resumeStore.setProfile(restored)
  activeStep.value = restored.confirmed ? 4 : 3
  activeBlockId.value = restored.blocks?.[0]?.block_id ?? null

})
</script>

<template>
  <div class="resume-page">
    <ResumeArchive :active-id="resumeId" :refresh-key="archiveRefresh" @select="openArchivedResume" @deleted="archiveDeleted" @create="startAnotherResume" />
    <section v-if="!profile" class="panel resume-progress-panel">
      <div class="progress-heading">
        <div>
          <span class="section-kicker">TALENT PROFILE</span>
          <h2>简历解析与证据确认</h2>
        </div>
      </div>
      <el-steps :active="activeStep" finish-status="success" align-center>
        <el-step title="上传简历" />
        <el-step title="安全校验" />
        <el-step title="自动解析" />
        <el-step title="逐项确认" />
      </el-steps>
    </section>

    <section v-if="!profile" class="panel upload-panel">
      <div class="panel-header">
        <div>
          <span class="section-kicker">SOURCE</span>
          <h2 class="panel-title">简历文件</h2>
        </div>
      </div>
      <el-upload
        ref="uploadRef"
        class="resume-uploader"
        drag
        action="#"
        :auto-upload="false"
        :limit="1"
        accept=".pdf,.doc,.docx"
        data-testid="resume-upload"
        @change="handleFileChange"
      >
        <div class="upload-hint">选择 PDF、DOC 或 DOCX 简历</div>
      </el-upload>

      <el-alert
        v-if="upload.state.errorText"
        :title="upload.state.errorText"
        type="error"
        show-icon
        :closable="false"
        data-testid="resume-upload-error"
      />
      <div class="resume-actions">
        <el-button
          v-if="!resumeId"
          type="primary"
          :loading="upload.state.uploading"
          :disabled="!canUpload"
          data-testid="upload-resume"
          @click="submitUpload"
        >
          上传简历
        </el-button>
        <el-button
          v-if="canCancel"
          :loading="cancelLoading || upload.state.cancelling"
          :disabled="!canCancel"
          data-testid="cancel-resume-upload"
          @click="cancelUpload"
        >
          取消上传
        </el-button>
        <el-button
          v-if="resumeId"
          type="primary"
          :loading="isParsing"
          :disabled="isParsing"
          data-testid="parse-resume"
          @click="submitParse"
        >
          {{ status === 'error' ? '重新解析' : '开始解析' }}
        </el-button>
      </div>

      <el-progress
        v-if="upload.state.uploading"
        :percentage="upload.state.progress"
        data-testid="resume-upload-progress"
      />
      <el-progress
        v-else-if="isParsing"
        :percentage="parseProgress"
        :stroke-width="10"
        data-testid="resume-parse-progress"
      />
      <p v-if="isParsing" class="parse-progress-message" data-testid="resume-parse-progress-message">
        {{ parseMessage }}
      </p>
    </section>

    <template v-if="profile">
      <ResumeQualityHeader
        :filename="uploadedFilename"
        :summary="reviewSummary"
        :basics-pending="basicsPending"
        :skills-needing-evidence="skillsNeedingEvidence"
        :low-confidence="lowConfidenceCount"
        :confirmed="profile.confirmed"
        @reparse="submitParse"
        @another="startAnotherResume"
      />

      <div class="review-main">
        <section class="panel section-card" data-testid="resume-section-basics">
          <header class="section-head">
            <div>
              <h3>① 基本信息</h3>
              <p>{{ basicsPending ? `${basicsPending} 项待确认` : '已全部提取' }}</p>
            </div>
            <span class="section-count">{{ basicProfileItems.length }}</span>
          </header>
          <div class="field-list">
            <div
              v-for="item in basicProfileItems"
              :key="item.key"
              class="field-row"
              :class="{ 'evidence-hit': item.block_id && item.block_id === activeBlockId }"
              :data-testid="`resume-field-${item.key}`"
            >
              <span class="field-label">{{ item.label }}</span>
              <span class="field-value" :class="item.status">{{ item.display }}</span>
              <el-tag size="small" :type="statusType(item.status)" effect="plain">{{ statusLabel(item.status) }}</el-tag>
              <el-button
                v-if="item.block_id"
                size="small"
                text
                type="primary"
                :data-testid="`evidence-basic-${item.key}`"
                @click="openEvidence([item.block_id])"
              >
                证据
              </el-button>
              <span v-else class="field-no-evidence">无锚点</span>
            </div>
          </div>
          <div v-if="manualEntriesFor('基本信息').length" class="manual-entries">
            <strong>归入本节的原文</strong>
            <p v-for="entry in manualEntriesFor('基本信息')" :key="entry.block_id">{{ entry.text }}</p>
          </div>
        </section>

        <section class="panel section-card" data-testid="resume-projects">
          <header class="section-head">
            <div>
              <h3>② 项目经历</h3>
              <p>{{ projectRows.length }} 条 · {{ reviewSummary.projects.confirmed }} 条已确认</p>
            </div>
            <el-button v-if="projectRows.length" size="small" plain @click="confirmAllProjects">全部确认</el-button>
          </header>

          <el-empty v-if="!projectRows.length" description="未提取到项目经历" :image-size="52" />
          <template v-else>
            <article
              v-for="project in projectRows"
              :key="project.id ?? `${project.name}-${project.period}`"
              class="project-card"
              :class="{ 'evidence-hit': itemHighlighted(project.refs) }"
              :data-testid="`resume-project-${project.id ?? project.name}`"
            >
            <div class="project-head">
              <div>
                <span class="project-period">{{ project.period }}</span>
                <h4>{{ project.name }}</h4>
              </div>
              <div class="project-actions">
                <el-tag size="small" :type="statusType(project.status)" effect="plain">{{ statusLabel(project.status) }}</el-tag>
                <el-button
                  v-if="project.refs.length"
                  size="small"
                  text
                  type="primary"
                  :data-testid="`evidence-project-${project.id ?? project.name}`"
                  @click="openEvidence(project.refs)"
                >
                  证据 {{ project.refs.length }}
                </el-button>
                <el-button
                  size="small"
                  :type="project.status === 'confirmed' ? 'default' : 'success'"
                  plain
                  :data-testid="`confirm-project-${project.id ?? project.name}`"
                  @click="toggleProjectConfirm(project.index)"
                >
                  {{ project.status === 'confirmed' ? '取消确认' : '确认' }}
                </el-button>
              </div>
            </div>
            <div v-if="project.technologies.length" class="project-tags">
              <el-tag v-for="technology in project.technologies" :key="technology" size="small" type="primary" effect="plain">
                {{ technology }}
              </el-tag>
            </div>
            <div v-if="project.description" class="project-field">
              <strong>项目描述</strong>
              <p>{{ project.description }}</p>
            </div>
            <div v-if="project.responsibilities.length" class="project-field">
              <strong>主要工作</strong>
              <ol>
                <li v-for="responsibility in project.responsibilities" :key="responsibility">{{ responsibility }}</li>
              </ol>
            </div>
            <blockquote
              v-if="project.evidence_quote"
              class="evidence-quote"
              title="点击查看完整原文"
              @click="openEvidence(project.refs)"
            >{{ project.evidence_quote }}</blockquote>
          </article>
          </template>

          <div v-if="manualEntriesFor('项目经历').length" class="manual-entries">
            <strong>归入本节的原文</strong>
            <p v-for="entry in manualEntriesFor('项目经历')" :key="entry.block_id">{{ entry.text }}</p>
          </div>
        </section>

        <section class="panel section-card" data-testid="resume-experience">
          <header class="section-head">
            <div>
              <h3>③ 工作经历</h3>
              <p>{{ experienceRows.length }} 条 · {{ reviewSummary.experience?.confirmed ?? 0 }} 条已确认</p>
            </div>
            <el-button v-if="experienceRows.length" size="small" plain @click="confirmAllExperience">全部确认</el-button>
          </header>
          <el-empty v-if="!experienceRows.length" description="未提取到工作经历" :image-size="52" />
          <div v-else class="experience-list">
            <article
              v-for="item in experienceRows"
              :key="item.id ?? `${item.company}-${item.title}-${item.index}`"
              class="project-card"
              :class="{ 'evidence-hit': itemHighlighted(item.refs) }"
              :data-testid="`resume-experience-${item.id ?? item.index}`"
            >
              <div class="project-head">
                <div>
                  <span class="project-period">{{ item.period }}</span>
                  <h4>{{ item.company }} · {{ item.title }}</h4>
                </div>
                <div class="project-actions">
                  <el-tag size="small" :type="statusType(item.status)" effect="plain">{{ statusLabel(item.status) }}</el-tag>
                  <el-button v-if="item.refs.length" size="small" text type="primary" @click="openEvidence(item.refs)">
                    证据 {{ item.refs.length }}
                  </el-button>
                  <el-button
                    size="small"
                    plain
                    :type="item.status === 'confirmed' ? 'default' : 'success'"
                    @click="toggleExperienceConfirm(item.index)"
                  >
                    {{ item.status === 'confirmed' ? '取消确认' : '确认' }}
                  </el-button>
                </div>
              </div>
              <div v-if="item.description" class="project-field">
                <strong>工作描述</strong>
                <p>{{ item.description }}</p>
              </div>
              <div v-if="item.responsibilities.length" class="project-field">
                <strong>主要职责</strong>
                <ol>
                  <li v-for="responsibility in item.responsibilities" :key="responsibility">{{ responsibility }}</li>
                </ol>
              </div>
              <blockquote
                v-if="item.evidence_quote"
                class="evidence-quote"
                title="点击查看完整原文"
                @click="openEvidence(item.refs)"
              >{{ item.evidence_quote }}</blockquote>
            </article>
          </div>
          <div v-if="manualEntriesFor('工作经历').length" class="manual-entries">
            <strong>归入本节的原文</strong>
            <p v-for="entry in manualEntriesFor('工作经历')" :key="entry.block_id">{{ entry.text }}</p>
          </div>
        </section>

        <section class="panel section-card" data-testid="resume-education">
          <header class="section-head">
            <div>
              <h3>④ 教育经历</h3>
              <p>{{ educationRows.length }} 条 · {{ reviewSummary.education.confirmed }} 条已确认</p>
            </div>
          </header>
          <el-empty v-if="!educationRows.length" description="未提取到教育经历" :image-size="52" />
          <div v-else class="education-list">
            <div
              v-for="row in educationRows"
              :key="`${row.period}-${row.school}-${row.index}`"
              class="education-row"
              :class="{ 'evidence-hit': itemHighlighted(row.refs) }"
            >
              <span class="education-period">{{ row.period }}</span>
              <span class="education-school">{{ row.school }} <el-tag v-for="tag in row.tags" :key="tag" size="small" effect="plain">{{ tag }}</el-tag></span>
              <span class="education-major">{{ row.major }}</span>
              <strong class="education-degree">{{ row.degree }}</strong>
              <div class="education-actions">
                <el-tag size="small" :type="statusType(row.status)" effect="plain">{{ statusLabel(row.status) }}</el-tag>
                <el-button v-if="row.refs.length" size="small" text type="primary" @click="openEvidence(row.refs)">证据</el-button>
                <el-button
                  size="small"
                  plain
                  :type="row.status === 'confirmed' ? 'default' : 'success'"
                  @click="toggleEducationConfirm(row.index)"
                >
                  {{ row.status === 'confirmed' ? '取消' : '确认' }}
                </el-button>
              </div>
            </div>
          </div>
          <div v-if="manualEntriesFor('教育经历').length" class="manual-entries">
            <strong>归入本节的原文</strong>
            <p v-for="entry in manualEntriesFor('教育经历')" :key="entry.block_id">{{ entry.text }}</p>
          </div>
        </section>

        <section class="panel section-card" data-testid="resume-skills">
          <header class="section-head">
            <div>
              <h3>⑤ 技能证据</h3>
              <p>{{ reviewSummary.skills.total }} 项 · {{ reviewSummary.skills.confirmed }} 项已确认 · {{ skillsNeedingEvidence }} 项待补证据</p>
            </div>
          </header>
          <ResumeSkillAudit
            :skills="profile.skills"
            :active-block-id="activeBlockId"
            :saving="savingSkills"
            @confirm-all="saveAllSkills"
            @update:skills="updateSkills"
            @locate="focusRefs"
          />
          <div v-if="manualEntriesFor('技能').length" class="manual-entries">
            <strong>归入本节的原文</strong>
            <p v-for="entry in manualEntriesFor('技能')" :key="entry.block_id">{{ entry.text }}</p>
          </div>
        </section>

        <template v-for="section in ['工具', '证书', '获奖', '自我评价']" :key="section">
          <section v-if="manualEntriesFor(section).length" class="panel section-card">
            <h3>{{ section }}</h3>
            <p v-for="entry in manualEntriesFor(section)" :key="entry.block_id">{{ entry.text }}</p>
          </section>
        </template>
        <section v-if="unclassifiedIds.length" class="panel task-card" data-testid="resume-unclassified-task">
          <div>
            <strong>未归类原文 {{ unclassifiedIds.length }} 段</strong>
            <p>点击语义归类会将最多 80 段待处理原文发送给 DeepSeek，按账户用量计费；也可手动处理。</p>
          </div>
          <el-button type="primary" :loading="classifying" data-testid="classify-segments" @click="classifyRemaining">DeepSeek 语义归类</el-button>
          <el-button plain @click="openEvidence()">去处理</el-button>
        </section>
      </div>
    </template>

    <ResumeAuditBar
      v-if="profile"
      :summary="reviewSummary"
      :confirmed="profile.confirmed"
      :can-confirm="true"
      @confirm="confirmProfile"
      @matching="goToMatching"
      @another="startAnotherResume"
    />

    <ResumeEvidenceDrawer
      v-if="profile"
      v-model="evidenceOpen"
      :blocks="blockList"
      :diagnostics="diagnostics"
      :unclassified="unclassifiedIds"
      :active-block-id="activeBlockId"
      :highlighted-block-ids="highlightedBlockIds"
      :anchored="reviewSummary.anchored"
      :items="reviewSummary.items"
      @select="selectBlock"
      @classify="classifyBlock"
      @dismiss="dismissBlock"
    />

    <DataState v-if="!profile" :status="status" :error-text="errorText" empty-text="等待解析">
      <p class="empty-hint">上传一份简历后，这里会显示结构化画像与逐项审核任务。</p>
    </DataState>
  </div>
</template>

<style scoped>
.resume-page { display: grid; gap: 16px; max-width: 1180px; margin: 0 auto; }
.resume-progress-panel { padding: 16px 20px 18px; }
.progress-heading h2 { margin: 4px 0 0; font-size: 18px; }
.section-kicker { color: var(--color-primary); font-size: 11px; font-weight: 700; }
.upload-panel { display: grid; align-content: start; gap: 14px; }
.upload-hint { color: var(--color-text-secondary); font-size: 13px; }
.resume-uploader { width: 100%; }
.resume-actions { display: flex; flex-wrap: wrap; gap: 10px; margin: 4px 0 8px; }
.parse-progress-message { margin: 6px 0 0; color: var(--color-text-secondary); font-size: 13px; }

.review-main { display: grid; gap: 16px; }
.section-card { padding: 16px 20px; }
.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.section-head h3 { margin: 0; font-size: 16px; color: var(--color-text-primary); }
.section-head p { margin: 3px 0 0; color: var(--color-text-secondary); font-size: 12px; }
.section-count {
  min-width: 28px;
  height: 24px;
  padding: 0 8px;
  border-radius: 999px;
  background: rgba(0, 108, 255, 0.08);
  color: var(--color-primary);
  font-size: 12px;
  display: grid;
  place-items: center;
}

.field-list { display: grid; gap: 2px; }
.field-row {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 12px;
  min-height: 44px;
  padding: 0 6px;
  border-bottom: 1px solid rgba(230, 234, 242, 0.8);
  border-radius: 6px;
  font-size: 14px;
}
.field-row:last-child { border-bottom: 0; }
.field-label { color: var(--color-text-secondary); }
.field-value { color: var(--color-text-primary); font-weight: 600; }
.field-value.pending { color: #b54708; }
.field-value.missing { color: var(--color-text-secondary); font-weight: 400; }
.field-no-evidence { color: var(--color-text-secondary); font-size: 11px; }

.project-card {
  padding: 14px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #fff;
  margin-bottom: 12px;
}
.project-card:last-child { margin-bottom: 0; }
.project-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--color-border);
}
.project-period { color: var(--color-text-secondary); font-size: 12px; font-variant-numeric: tabular-nums; }
.project-head h4 { margin: 3px 0 0; font-size: 15px; color: var(--color-text-primary); }
.project-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.project-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.project-field {
  display: grid;
  grid-template-columns: 74px minmax(0, 1fr);
  gap: 10px;
  margin-top: 10px;
  font-size: 13px;
  line-height: 1.65;
}
.project-field strong { color: var(--color-text-primary); }
.project-field p { margin: 0; color: var(--color-text-secondary); }
.project-field ol { margin: 0; padding-left: 18px; color: var(--color-text-secondary); }
.evidence-quote {
  margin: 10px 0 0;
  padding: 8px 10px;
  border-left: 3px solid var(--color-primary);
  border-radius: 0 6px 6px 0;
  background: rgba(0, 108, 255, 0.05);
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.6;
  cursor: pointer;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.evidence-quote:hover { background: rgba(0, 108, 255, 0.09); }

.education-list { border-top: 1px solid var(--color-border); }
.education-row {
  display: grid;
  grid-template-columns: 150px minmax(150px, 1fr) minmax(110px, 1fr) 96px auto;
  gap: 10px;
  align-items: center;
  min-height: 50px;
  padding: 0 4px;
  border-bottom: 1px solid var(--color-border);
  border-radius: 6px;
  font-size: 13px;
}
.education-period, .education-major { color: var(--color-text-secondary); }
.education-school { color: var(--color-text-primary); font-weight: 600; }
.education-degree { color: var(--color-primary); text-align: right; }
.education-actions { display: flex; align-items: center; gap: 4px; justify-content: flex-end; }

.evidence-hit {
  box-shadow: 0 0 0 2px rgba(0, 185, 239, 0.5);
  background: rgba(0, 185, 239, 0.06);
}
.manual-entries {
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px dashed rgba(115, 87, 255, 0.35);
  border-radius: 8px;
  background: rgba(115, 87, 255, 0.04);
  color: var(--color-text-secondary);
  font-size: 12px;
}
.manual-entries strong { display: block; margin-bottom: 6px; color: var(--color-text-primary); }
.manual-entries p { margin: 4px 0; line-height: 1.55; }

.task-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 20px;
  border-left: 3px solid #7357ff;
}
.task-card strong { color: var(--color-text-primary); font-size: 14px; }
.task-card p { margin: 4px 0 0; color: var(--color-text-secondary); font-size: 12px; line-height: 1.5; }

.empty-hint { color: var(--color-text-secondary); font-size: 13px; text-align: center; }

@media (max-width: 900px) {
  .field-row { grid-template-columns: 82px minmax(0, 1fr) auto; }
  .field-row .field-no-evidence { display: none; }
  .education-row { grid-template-columns: 1fr auto; gap: 6px 10px; padding: 10px 4px; }
  .education-period { grid-column: 1; }
  .education-actions { grid-column: 1 / -1; justify-content: flex-start; }
}
</style>
