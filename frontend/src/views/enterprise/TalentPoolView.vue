<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { listTalentPool, getTalentPoolResume, listIntakeResumes, uploadIntake, getIntakeDetail, deleteIntake } from '@/api/enterprise'
import type { ResumeUploadResult } from '@/api/resumes'
import type { ResumeProfile } from '@/types/domain'
import { ElMessageBox } from 'element-plus'
import { useFileUpload } from '@/composables/useFileUpload'
import GapAnalysisPanel from './GapAnalysisPanel.vue'
const records = ref<ResumeUploadResult[]>([])
const scope = ref<'pool' | 'own'>('pool')
const term = ref('')
const rows = computed(() => records.value.filter(item => [item.filename, ...(item.tags ?? [])].join(' ').toLowerCase().includes(term.value.trim().toLowerCase())))
const extensions = ['.pdf', '.doc', '.docx', '.txt', '.jpg', '.jpeg', '.png', '.webp']
const upload = useFileUpload<ResumeUploadResult>({ allowedExtensions: extensions, maxSizeMb: 15 })
const consent = ref(false)
const fileInput = ref<HTMLInputElement>()
let listGeneration = 0
const loading = ref(false)
const error = ref('')
const detailError = ref('')
const detailLoading = ref(false)
const open = ref(false)
const selected = ref<{ resume: ResumeUploadResult; profile: ResumeProfile | null } | null>(null)
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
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
  close(); scope.value = value; records.value = []; term.value = ''; void load()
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
  if (scope.value === 'own') { await load(); if (scope.value === 'own') void show(result.resume_id) }
}
async function remove(id: string) {
  try { await ElMessageBox.confirm('删除你上传的原文件及其解析结果？', '删除工作简历') }
  catch { return }
  try { await deleteIntake(id); await load() }
  catch (e) { error.value = e instanceof Error ? e.message : '删除失败' }
}
async function show(id: string, refresh = false) {
  const current = ++generation
  if (timer) clearTimeout(timer)
  if (!refresh) { selected.value = null; detailLoading.value = true }
  open.value = true; detailError.value = ''
  try {
    const data = await (scope.value === 'pool' ? getTalentPoolResume(id) : getIntakeDetail(id))
    if (current !== generation) return
    const newlyParsed = scope.value === 'own' && data.profile && !selected.value?.profile
    selected.value = data
    if (newlyParsed) void load()
    const pending = scope.value === 'own' && !data.profile && data.resume.status !== 'parse_failed'
    timer = setTimeout(() => { if (open.value) void show(id, true) }, pending ? 2000 : 30000)
  } catch (reason) {
    if (current === generation) { selected.value = null; detailError.value = reason instanceof Error ? reason.message : '该简历已撤回或不可访问'; void load() }
  } finally { if (current === generation) detailLoading.value = false }
}
function close() { generation += 1; if (timer) clearTimeout(timer); selected.value = null; open.value = false }
onMounted(load)
onBeforeUnmount(() => { close(); upload.cancel() })
</script>
<template>
  <section class="panel" data-testid="talent-pool">
    <div class="panel-header"><div><h2 class="panel-title">人才库</h2><p class="muted">{{ scope === 'pool' ? '仅展示本人主动授权的简历，可按技能标签筛选。' : '此处保存你上传的工作简历，仅当前账号可查看。' }}</p></div><el-button :loading="loading" data-testid="talent-pool-refresh" @click="load">刷新列表</el-button></div>
    <div class="tools"><el-radio-group :model-value="scope" @change="switchScope($event === 'own' ? 'own' : 'pool')"><el-radio-button value="pool">授权人才库</el-radio-button><el-radio-button value="own" data-testid="talent-intake">我上传的简历</el-radio-button></el-radio-group>
    <el-input v-model="term" clearable placeholder="按文件名或技能标签筛选" data-testid="talent-filter" /></div>
    <div v-if="scope === 'own'" class="intake">
      <input ref="fileInput" type="file" :accept="extensions.join(',')" :disabled="upload.state.uploading" data-testid="intake-file" @change="choose" />
      <el-checkbox v-model="consent">已获简历持有人授权，可使用 DeepSeek 辅助解析并进行岗位匹配</el-checkbox>
      <el-button type="primary" :disabled="!consent || !upload.canUpload.value" :loading="upload.state.uploading" data-testid="intake-submit" @click="submit">上传并解析</el-button>
      <el-button v-if="upload.state.uploading" @click="upload.cancel">取消上传</el-button>
      <el-progress v-if="upload.state.uploading" :percentage="upload.state.progress" />
      <el-alert v-if="upload.state.errorText" :title="upload.state.errorText" type="error" />
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-loading="loading" :data="rows" empty-text="暂无符合条件的简历" data-testid="talent-pool-table">
      <el-table-column label="简历" min-width="180"><template #default="{ row }">{{ row.original_filename || row.filename }}</template></el-table-column>
      <el-table-column label="技能标签" min-width="180"><template #default="{ row }"><el-tag v-for="tag in row.tags" :key="tag" class="skill" @click="term = tag">{{ tag }}</el-tag><span v-if="!row.tags?.length">暂无标签</span></template></el-table-column>
      <el-table-column label="操作"><template #default="{ row }"><el-button size="small" :data-testid="`talent-open-${row.resume_id}`" @click="show(row.resume_id)">查看与匹配</el-button><el-button v-if="scope === 'own'" size="small" @click="remove(row.resume_id)">删除</el-button></template></el-table-column>
    </el-table>
    <el-drawer v-model="open" title="简历解析与岗位匹配" size="min(720px, 100vw)" @close="close">
      <el-skeleton v-if="detailLoading" :rows="4" animated />
      <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" />
      <template v-if="selected">
        <h3>{{ selected.resume.original_filename || selected.resume.filename }}</h3>
        <a v-if="scope === 'pool' && selected.resume.original_file_retained !== false" :href="`/api/v1/enterprise/talent-pool/${encodeURIComponent(selected.resume.resume_id)}/file`" target="_blank" rel="noopener">下载授权原文件</a>
        <p v-else-if="selected.resume.original_file_retained === false" class="muted">历史原文件未留存，可查看已有解析结果。</p>
        <template v-if="selected.profile">
          <GapAnalysisPanel :key="selected.resume.resume_id" :resume-id="selected.resume.resume_id" />
          <el-descriptions :column="1" border>
            <el-descriptions-item label="姓名">{{ selected.profile.name }}</el-descriptions-item>
            <el-descriptions-item label="目标岗位">{{ selected.profile.title }}</el-descriptions-item>
            <el-descriptions-item label="电话">{{ selected.profile.basic_info?.phone || '未提供' }}</el-descriptions-item>
            <el-descriptions-item label="邮箱">{{ selected.profile.basic_info?.email || '未提供' }}</el-descriptions-item>
          </el-descriptions>
          <h4>技能</h4><el-tag v-for="skill in selected.profile.skills" :key="skill.id" class="skill">{{ skill.name }}</el-tag>
          <h4>教育经历</h4><p v-for="(item, index) in selected.profile.education" :key="index">{{ item.school || item.university }} · {{ item.major }} · {{ item.degree }}</p>
          <h4>工作经历</h4><p v-for="(item, index) in selected.profile.experience" :key="index">{{ item.company }} · {{ item.title }} · {{ item.start_date }} — {{ item.end_date }}</p>
          <h4>项目经历</h4><article v-for="(item, index) in selected.profile.projects" :key="index"><strong>{{ item.name }}</strong><p>{{ item.description }}</p></article>
        </template>
        <el-empty v-else :description="scope === 'pool' ? '本人尚未完成解析，可查看已授权原文件' : selected.resume.status === 'parse_failed' ? '解析失败，请检查原文件并重新上传' : '正在解析，完成后即可选择岗位'" />
      </template>
    </el-drawer>
  </section>
</template>
<style scoped>.tools,.intake { display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin:16px 0 }.tools .el-input { max-width:300px }.intake .el-progress { width:160px }.panel-header { gap: 16px; flex-wrap: wrap; }.skill { margin: 4px; } a { color: #006cff; display: inline-block; margin-bottom: 16px; }</style>
