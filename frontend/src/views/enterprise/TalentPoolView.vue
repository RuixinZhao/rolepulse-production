<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { listTalentPool, listIntakeResumes, uploadIntake, deleteIntake, type TalentCandidate } from '@/api/enterprise'
import type { ResumeUploadResult } from '@/api/resumes'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { useFileUpload } from '@/composables/useFileUpload'
import SparkSupportMark from '@/components/SparkSupportMark.vue'
import ResumeProcessingDetails from '@/components/ResumeProcessingDetails.vue'
import { resumeExtensions, resumeFormatHint, resumeParsingNotice } from '@/features/resume/parserNotice'
import { useAppStore } from '@/stores/app'
const appStore = useAppStore()
const route = useRoute()
const router = useRouter()
const records = ref<TalentCandidate[]>([])
const scope = computed(() => route.query.source === 'own' ? 'own' : 'pool')
const term = ref('')
const rows = computed(() => records.value.filter(item => [item.candidate_name, item.candidate_title, ...(item.tags ?? [])].join(' ').toLowerCase().includes(term.value.trim().toLowerCase())))
const upload = useFileUpload<ResumeUploadResult>({ allowedExtensions: resumeExtensions, maxSizeMb: 15 })
// The organization uploader submits to the backend even when the surrounding UI uses mocks.
const parserNotice = computed(() => appStore.resumeModelProvider === 'mock'
  ? '机构上传会把文件提交到后端。' + resumeParsingNotice('unknown')
  : resumeParsingNotice(appStore.resumeModelProvider))
const consent = ref(false)
watch(() => appStore.resumeModelProvider, () => { consent.value = false })
const fileInput = ref<HTMLInputElement>()
let listGeneration = 0
const loading = ref(false)
const error = ref('')
async function load() {
  const current = ++listGeneration
  loading.value = true; error.value = ''
  try {
    const data = await (scope.value === 'pool' ? listTalentPool() : listIntakeResumes())
    if (current === listGeneration) records.value = data
  } catch (reason) {
    if (current === listGeneration) { records.value = []; error.value = reason instanceof Error ? reason.message : '列表加载失败' }
  } finally { if (current === listGeneration) loading.value = false }
}
function switchScope(value: 'pool' | 'own') {
  if (value === scope.value) return
  term.value = ''
  void router.replace({ name: 'talentPool', query: value === 'own' ? { source: 'own' } : {} })
}
function choose(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  consent.value = false
  if (file) upload.setFile(file)
}
async function submit() {
  if (!consent.value) return
  const result = await upload.upload(uploadIntake)
  if (!result) return
  upload.reset(); consent.value = false
  if (fileInput.value) fileInput.value.value = ''
  if (scope.value === 'own' && route.name === 'talentPool') void router.push(candidateLink(result.resume_id))
}
async function remove(id: string) {
  try { await ElMessageBox.confirm('删除你上传的原文件及其解析结果？', '删除工作简历') }
  catch { return }
  try { await deleteIntake(id); await load() }
  catch (e) { error.value = e instanceof Error ? e.message : '删除失败' }
}
function candidateLink(id: string) {
  return { name: 'talentCandidate', params: { resumeId: id }, query: scope.value === 'own' ? { source: 'own' } : {} }
}
watch([() => route.name, scope], () => {
  ++listGeneration
  records.value = []
  if (route.name === 'talentPool') void load()
}, { immediate: true })
onBeforeUnmount(() => upload.cancel())
</script>
<template>
  <RouterView v-if="route.name === 'talentCandidate'" />
  <section v-else class="panel" data-testid="talent-pool">
    <div class="panel-header"><div><h2 class="panel-title">人才库</h2><p class="muted">{{ scope === 'pool' ? '仅展示本人主动授权的简历，可按技能标签筛选。' : '此处保存你上传的工作简历，仅当前账号可查看。' }}</p></div><el-button :loading="loading" data-testid="talent-pool-refresh" @click="load">刷新列表</el-button></div>
    <div class="tools"><el-radio-group :model-value="scope" @change="switchScope($event === 'own' ? 'own' : 'pool')"><el-radio-button value="pool">授权人才库</el-radio-button><el-radio-button value="own" data-testid="talent-intake">我上传的简历</el-radio-button></el-radio-group>
    <el-input v-model="term" clearable placeholder="搜索姓名、岗位或技能" data-testid="talent-filter" /></div>
    <div v-if="scope === 'own'" class="intake">
      <div class="intake-info">
        <SparkSupportMark />
        <span class="muted">{{ resumeFormatHint }}</span>
        <ResumeProcessingDetails notice-id="intake-parser-notice" :notice="parserNotice" />
      </div>
      <input ref="fileInput" type="file" :accept="resumeExtensions.join(',')" :disabled="upload.state.uploading" data-testid="intake-file" @change="choose" />
      <label class="intake-consent">
        <input v-model="consent" type="checkbox" aria-describedby="intake-parser-notice">
        已获简历持有人授权，同意用于简历解析和岗位匹配
      </label>
      <el-button type="primary" :disabled="!consent || !upload.canUpload.value" :loading="upload.state.uploading" data-testid="intake-submit" @click="submit">上传并解析</el-button>
      <el-button v-if="upload.state.uploading" @click="upload.cancel">取消上传</el-button>
      <el-progress v-if="upload.state.uploading" :percentage="upload.state.progress" />
      <el-alert v-if="upload.state.errorText" :title="upload.state.errorText" type="error" />
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-loading="loading" :data="rows" empty-text="暂无符合条件的简历" data-testid="talent-pool-table">
      <el-table-column label="候选人" min-width="180"><template #default="{ row }">
        <RouterLink class="candidate-name" :to="candidateLink(row.resume_id)">{{ row.candidate_name }}</RouterLink>
        <small v-if="row.candidate_title" class="role-title">{{ row.candidate_title }}</small>
      </template></el-table-column>
      <el-table-column label="技能标签" min-width="180"><template #default="{ row }"><el-tag v-for="tag in row.tags" :key="tag" class="skill" @click="term = tag">{{ tag }}</el-tag><span v-if="!row.tags?.length">暂无标签</span></template></el-table-column>
      <el-table-column label="操作"><template #default="{ row }"><el-button size="small" :data-testid="`talent-open-${row.resume_id}`" @click="router.push(candidateLink(row.resume_id))">查看与匹配</el-button><el-button v-if="scope === 'own'" size="small" @click="remove(row.resume_id)">删除</el-button></template></el-table-column>
    </el-table>

  </section>
</template>
<style scoped>
.intake-info { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; flex-basis: 100%; }
.intake-info details[open] { flex-basis: 100%; }
.intake-consent { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
.intake-consent input { accent-color: var(--color-primary); flex-shrink: 0; }
.tools,.intake { display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin:16px 0 }.tools .el-input { max-width:300px }.intake .el-progress { width:160px }.panel-header { gap: 16px; flex-wrap: wrap; }.skill { margin: 4px; } .candidate-name { color:#172b4d; font-weight:650; text-decoration:none }.candidate-name:hover { text-decoration:underline }.role-title { display:block; color:#53657d; margin-top:3px }
</style>
