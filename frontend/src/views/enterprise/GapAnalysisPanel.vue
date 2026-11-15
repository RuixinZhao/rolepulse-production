<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { analyzeGaps, type GapAnalysis } from '@/api/enterprise'
import { listMatchingJobs } from '@/api/matching'
import type { JobSummary } from '@/types/domain'
const props = defineProps<{ resumeId: string }>()
const jobs = ref<JobSummary[]>([])
const jobId = ref('')
const weeks = ref(12)
const hours = ref(8)
const analysis = ref<GapAnalysis>()
const busy = ref(false)
const loadingJobs = ref(false)
const error = ref('')
const categories: Record<string, string> = { missing: '待补齐', partial: '部分满足', insufficient_evidence: '待补证据', matched: '已满足' }
let generation = 0
watch([jobId, weeks, hours, () => props.resumeId], () => { generation++; analysis.value = undefined; busy.value = false; error.value = '' })
async function loadJobs() {
  error.value = ''; loadingJobs.value = true
  try { jobs.value = await listMatchingJobs() }
  catch (e) { error.value = e instanceof Error ? e.message : '岗位加载失败' }
  finally { loadingJobs.value = false }
}
async function run() {
  const current = ++generation
  busy.value = true; error.value = ''; analysis.value = undefined
  try {
    const data = await analyzeGaps(props.resumeId, jobId.value, weeks.value, hours.value)
    if (current === generation) analysis.value = data
  } catch (e) { if (current === generation) error.value = e instanceof Error ? e.message : '差距分析失败' }
  finally { if (current === generation) busy.value = false }
}
onMounted(loadJobs)
</script>
<template>
  <section class="gap-panel">
    <h3>人岗匹配与差距分析</h3>
    <el-select v-model="jobId" filterable placeholder="搜索目标岗位" :loading="loadingJobs" data-testid="gap-job">
      <el-option v-for="job in jobs" :key="job.id" :value="job.id" :label="job.name" />
    </el-select>
    <div class="constraints">
      <label>周期（周） <el-input-number v-model="weeks" :min="1" :max="52" size="small" /></label>
      <label>每周小时 <el-input-number v-model="hours" :min="1" :max="80" size="small" /></label>
      <el-button type="primary" :disabled="!jobId || !weeks || !hours" :loading="busy" data-testid="gap-run" @click="run">分析差距</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-button v-if="!jobs.length && !loadingJobs" @click="loadJobs">重新加载岗位</el-button>
    <template v-if="analysis">
      <h4>{{ analysis.job_name }} · 匹配度 {{ analysis.current_score }}%</h4>
      <p v-if="analysis.critical_gaps.length"><strong>硬性要求</strong> · {{ analysis.critical_gaps.join('；') }}</p>
      <template v-for="(label, category) in categories" :key="category">
        <details v-if="analysis.skill_assessments.some(s => s.category === category)">
          <summary>{{ label }} · {{ analysis.skill_assessments.filter(s => s.category === category).map(s => s.name).join('、') }}</summary>
          <p v-for="item in analysis.skill_assessments.filter(s => s.category === category)" :key="item.skill_id">{{ item.name }} · {{ analysis.evidence[item.skill_id] }}</p>
        </details>
      </template>
      <h4>分周补齐建议</h4><p v-if="analysis.steps.length">若按计划补齐并提供项目证据，预计匹配度为 {{ analysis.projected_score }}%。</p>
      <p v-if="!analysis.steps.length">当前预算内没有可安排的缺失技能。可调整周期，或结合待补证据逐项核实。</p>
      <details v-for="step in analysis.steps" :key="step.id">
        <summary>{{ step.week }} · {{ step.goal }}</summary>
        <p>{{ step.project }}</p><p v-if="step.dependencies.length">前置技能：{{ step.dependencies.join('、') }}</p>
        <p>{{ step.resource_title }}</p>
      </details>
    </template>
  </section>
</template>
<style scoped>.gap-panel { margin-block: 22px; }.constraints { display:flex; gap:12px; align-items:center; flex-wrap:wrap; margin:14px 0; }details { padding:10px 0; border-bottom:1px solid #e6eaf2 }summary { cursor:pointer }</style>
