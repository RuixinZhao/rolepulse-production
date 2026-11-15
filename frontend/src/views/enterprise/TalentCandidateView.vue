<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getIntakeDetail } from '@/api/enterprise'
import GapAnalysisPanel from './GapAnalysisPanel.vue'

const props = defineProps<{ resumeId: string }>()
const route = useRoute()
const backLink = computed(() => ({ name: 'talentPool', query: route.query.source === 'own' ? { source: 'own' } : {} }))
const detail = ref<Awaited<ReturnType<typeof getIntakeDetail>> | null>(null)
const loading = ref(true)
const error = ref('')
const retry = ref(0)

watch([() => props.resumeId, retry], ([id], _, onCleanup) => {
  let active = true
  let timer: ReturnType<typeof setTimeout>
  onCleanup(() => { active = false; clearTimeout(timer) })
  detail.value = null
  loading.value = true
  error.value = ''
  async function read() {
    try {
      const data = await getIntakeDetail(id)
      if (!active) return
      detail.value = data
      const parsing = !data.resume.talent_pool_visible && !data.profile && data.resume.status !== 'parse_failed'
      timer = setTimeout(read, parsing ? 2000 : 30000)
    } catch (reason) {
      if (!active) return
      detail.value = null
      error.value = reason instanceof Error ? reason.message : '档案加载失败'
    } finally {
      if (active) loading.value = false
    }
  }
  void read()
}, { immediate: true })
const profile = computed(() => detail.value?.profile)
</script>
<template>
  <section class="candidate-page" data-testid="candidate-page">
    <RouterLink class="back-link" :to="backLink" data-testid="candidate-back">← 返回人才库</RouterLink>
    <el-skeleton v-if="loading" :rows="5" animated />
    <div v-else-if="error" class="panel"><el-alert :title="error" type="error" :closable="false" /><el-button @click="retry++">重新加载</el-button></div>
    <template v-else-if="detail">
      <header class="panel identity">
        <div><div class="name"><h1>{{ detail.resume.candidate_name }}</h1><el-tag v-if="detail.resume.is_demo" type="info" size="small">演示</el-tag></div>
          <p v-if="detail.resume.candidate_title">{{ detail.resume.candidate_title }}</p>
        </div>
        <a v-if="detail.resume.talent_pool_visible && detail.resume.original_file_retained !== false" :href="`/api/v1/enterprise/talent-pool/${encodeURIComponent(resumeId)}/file`" target="_blank" rel="noopener">下载授权原文件</a>
        <small v-if="detail.resume.original_file_retained === false">仅留存解析结果</small>
      </header>
      <a v-if="profile" class="jump" href="#candidate-analysis">跳到人岗匹配与差距分析 ↓</a>
      <div v-if="profile" class="columns">
        <section class="panel dossier">
          <h2>简历概览</h2>
          <section v-if="profile.skills.length"><h3>技能</h3><div class="tags"><el-tag v-for="skill in profile.skills" :key="skill.id">{{ skill.name }}</el-tag></div></section>
          <section v-if="profile.education.length"><h3>教育经历</h3><p v-for="(item, i) in profile.education" :key="i">{{ [item.school || item.university, item.major, item.degree].filter(Boolean).join(' · ') }}</p></section>
          <section v-if="profile.experience.length"><h3>工作经历</h3><p v-for="(item, i) in profile.experience" :key="i"><strong>{{ [item.company, item.title].filter(Boolean).join(' · ') }}</strong><br>{{ [item.start_date, item.end_date].filter(Boolean).join(' — ') }}</p></section>
          <section v-if="profile.projects.length"><h3>项目经历</h3><article v-for="(item, i) in profile.projects" :key="i"><strong>{{ item.name }}</strong><p>{{ item.description }}</p></article></section>
          <section><h3>联系方式</h3><p>电话 · {{ profile.basic_info?.phone || '未提供' }}</p><p>邮箱 · {{ profile.basic_info?.email || '未提供' }}</p></section>
        </section>
        <div id="candidate-analysis" class="panel analysis"><GapAnalysisPanel :key="resumeId" :resume-id="resumeId" /></div>
      </div>
      <el-empty v-else :description="detail.resume.talent_pool_visible ? '这份简历还没有解析结果' : detail.resume.status === 'parse_failed' ? '解析失败，请检查原文件并重新上传' : '正在解析，完成后即可选择岗位'" />
    </template>
  </section>
</template>
<style scoped>
.jump { display:none }.analysis { scroll-margin-top:80px }
.candidate-page { display:grid; gap:16px; min-width:0 }
.back-link,.identity a { color:#165bab; text-decoration:none; justify-self:start }
.back-link:hover,.identity a:hover { text-decoration:underline }
.identity,.name,.tags { display:flex; align-items:center; gap:10px; flex-wrap:wrap }
.identity { justify-content:space-between }.identity h1,.dossier h2 { margin:0 }.identity p { margin:6px 0 0;color:#52657c }
.columns { display:grid; align-items:start; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:16px }
.dossier section { border-top:1px solid #e6eaf2; margin-top:18px; padding-top:6px }.dossier h3 { margin-bottom:8px }.dossier p { line-height:1.6; overflow-wrap:anywhere }.tags {gap:6px}
.analysis :deep(.gap-panel) { margin:0 }.analysis :deep(h3:first-child) { margin-top:0 }
@media(max-width:960px) { .jump { display:inline-block; color:#165bab; justify-self:start }.columns { grid-template-columns:minmax(0,1fr) } }
</style>
