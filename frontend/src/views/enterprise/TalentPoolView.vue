<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { listTalentPool, getTalentPoolResume } from '@/api/enterprise'
import type { ResumeUploadResult } from '@/api/resumes'
import type { ResumeProfile } from '@/types/domain'
const records = ref<ResumeUploadResult[]>([])
const loading = ref(false)
const error = ref('')
const detailError = ref('')
const detailLoading = ref(false)
const open = ref(false)
const selected = ref<{ resume: ResumeUploadResult; profile: ResumeProfile | null } | null>(null)
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
async function load() {
  loading.value = true; error.value = ''
  try { records.value = await listTalentPool() }
  catch (reason) { records.value = []; error.value = reason instanceof Error ? reason.message : '人才库加载失败' }
  finally { loading.value = false }
}
async function show(id: string) {
  const current = ++generation
  if (timer) clearTimeout(timer)
  selected.value = null; open.value = true; detailError.value = ''; detailLoading.value = true
  try {
    const data = await getTalentPoolResume(id)
    if (current !== generation) return
    selected.value = data
    timer = setTimeout(() => { if (open.value) void show(id) }, 30000)
  } catch (reason) {
    if (current === generation) { selected.value = null; detailError.value = reason instanceof Error ? reason.message : '该简历已撤回或不可访问'; void load() }
  } finally { if (current === generation) detailLoading.value = false }
}
function close() { generation += 1; if (timer) clearTimeout(timer); selected.value = null; open.value = false }
onMounted(load)
onBeforeUnmount(close)
</script>
<template>
  <section class="panel" data-testid="talent-pool">
    <div class="panel-header"><div><h2 class="panel-title">授权人才库</h2><p class="muted">仅展示本人主动授权的简历。私有档案不会出现在此处；用户退出人才库或删除后，停止后续访问。</p></div><el-button :loading="loading" data-testid="talent-pool-refresh" @click="load">刷新列表</el-button></div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-loading="loading" :data="records" empty-text="暂无用户授权的简历" data-testid="talent-pool-table">
      <el-table-column label="简历" min-width="180"><template #default="{ row }">{{ row.original_filename || row.filename }}</template></el-table-column>
      <el-table-column label="授权范围" min-width="160"><template #default>人才库 · HR 与专家可见</template></el-table-column>
      <el-table-column label="操作"><template #default="{ row }"><el-button size="small" :data-testid="`talent-open-${row.resume_id}`" @click="show(row.resume_id)">查看简历</el-button></template></el-table-column>
    </el-table>
    <el-drawer v-model="open" title="授权简历 · 只读" size="min(720px, 100vw)" @close="close">
      <el-skeleton v-if="detailLoading" :rows="4" animated />
      <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" />
      <template v-if="selected">
        <h3>{{ selected.resume.original_filename || selected.resume.filename }}</h3>
        <a v-if="selected.resume.original_file_retained !== false" :href="`/api/v1/enterprise/talent-pool/${encodeURIComponent(selected.resume.resume_id)}/file`" target="_blank" rel="noopener">下载授权原文件</a>
        <p v-else class="muted">历史原文件未留存，可查看已有解析结果。</p>
        <template v-if="selected.profile">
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
        <el-empty v-else description="本人尚未完成解析，可查看已授权原文件" />
      </template>
    </el-drawer>
  </section>
</template>
<style scoped>.panel-header { gap: 16px; flex-wrap: wrap; }.skill { margin: 4px; } a { color: #006cff; display: inline-block; margin-bottom: 16px; }</style>
