<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listResumes, deleteResume, setResumeVisibility, type ResumeUploadResult } from '@/api/resumes'
const props = defineProps<{ activeId: string; refreshKey: number }>()
const emit = defineEmits<{ select: [resume: ResumeUploadResult]; deleted: [id: string]; create: [] }>()
const records = ref<ResumeUploadResult[]>([])
const loading = ref(false)
const busy = ref('')
const error = ref('')
let request = 0
async function load() {
  const current = ++request
  loading.value = true
  error.value = ''
  try { const data = await listResumes(); if (current === request) records.value = data }
  catch (reason) { if (current === request) error.value = reason instanceof Error ? reason.message : '简历档案加载失败' }
  finally { if (current === request) loading.value = false }
}
async function share(item: ResumeUploadResult) {
  const visible = !item.talent_pool_visible
  if (visible) {
    try { await ElMessageBox.confirm('加入人才库后，HR 和专家可查看这份简历的原文件、联系方式和解析画像。你可以随时退出人才库，停止后续访问。是否同意？', '授权加入人才库', { confirmButtonText: '同意并加入', cancelButtonText: '取消', type: 'warning' }) }
    catch { return }
  }
  busy.value = item.resume_id
  try {
    await setResumeVisibility(item.resume_id, visible)
    await load()
    ElMessage.success(visible ? '已加入人才库' : '已退出人才库，仅本人可见')
  } catch (reason) { ElMessage.error(reason instanceof Error ? reason.message : '更新可见范围失败') }
  finally { busy.value = '' }
}
async function remove(item: ResumeUploadResult) {
  try { await ElMessageBox.confirm('删除后将清除线上原文件、解析画像及关联匹配和成长记录，并从人才库撤下。此操作不可撤销。', '删除简历', { confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning' }) }
  catch { return }
  busy.value = item.resume_id
  try { await deleteResume(item.resume_id); emit('deleted', item.resume_id); await load(); ElMessage.success('简历已删除') }
  catch (reason) { ElMessage.error(reason instanceof Error ? reason.message : '删除失败') }
  finally { busy.value = '' }
}
onMounted(load)
watch(() => props.refreshKey, load)
</script>
<template>
  <section class="panel archive" data-testid="resume-archive">
    <div class="panel-header"><div><h2 class="panel-title">我的简历档案</h2><p class="muted">上传后私有保存，仅本人可见。主动加入人才库后，HR 和专家才能查看；可随时退出或删除。</p></div><el-button data-testid="archive-new" @click="emit('create')">上传新简历</el-button></div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" /><el-button v-if="error" @click="load">重试加载</el-button>
    <el-table v-loading="loading" :data="records" empty-text="还没有上传过简历" data-testid="resume-archive-table">
      <el-table-column label="文件" min-width="180"><template #default="{ row }"><strong>{{ row.original_filename || row.filename }}</strong><small v-if="row.original_file_retained === false" class="archive-note">原文件未留存，已有解析结果仍保留</small><small v-if="row.tags?.length" class="archive-note">人才库标签 · {{ row.tags.join('、') }}</small></template></el-table-column>
      <el-table-column label="可见范围" width="140"><template #default="{ row }"><el-tag :type="row.talent_pool_visible ? 'success' : 'info'">{{ row.talent_pool_visible ? '已加入人才库' : '仅本人可见' }}</el-tag></template></el-table-column>
      <el-table-column label="上传时间" min-width="150"><template #default="{ row }">{{ new Date(row.created_at).toLocaleString() }}</template></el-table-column>
      <el-table-column label="操作" min-width="310"><template #default="{ row }">
        <el-button size="small" :disabled="Boolean(busy)" :data-testid="`archive-open-${row.resume_id}`" @click="emit('select', row)">{{ activeId === row.resume_id ? '正在查看' : '查看' }}</el-button>
        <a v-if="row.original_file_retained !== false" :href="`/api/v1/resumes/${encodeURIComponent(row.resume_id)}/file`" target="_blank" rel="noopener" class="archive-download">下载原文件</a>
        <el-button size="small" :loading="busy === row.resume_id" :disabled="Boolean(busy)" :data-testid="`archive-share-${row.resume_id}`" @click="share(row)">{{ row.talent_pool_visible ? '退出人才库' : '加入人才库' }}</el-button>
        <el-button size="small" type="danger" :disabled="Boolean(busy)" :data-testid="`archive-delete-${row.resume_id}`" @click="remove(row)">删除</el-button>
      </template></el-table-column>
    </el-table>
  </section>
</template>
<style scoped>
.archive-note { display: block; color: #667085; margin-top: 6px; }.archive-download { margin: 0 10px; color: #006cff; font-size: 13px; }.archive .panel-header { gap: 16px; flex-wrap: wrap; }
</style>
