<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import type { JobSearchParams } from '@/api/jobs'
import { useMatchingStore } from '@/stores/matching'
import { useResumeStore } from '@/stores/resume'
import type { JobSummary, MatchRankingItem } from '@/types/domain'
import { getPageSlice } from '@/utils/pagination'

const matchStore = useMatchingStore()
const resumeStore = useResumeStore()
const router = useRouter()

const keyword = ref('')
const stage = ref('')
const currentJobPage = ref(1)
const rankingErrorText = ref('')
const customMatchErrorText = ref('')
const rankingPanelRef = ref<HTMLElement | null>(null)

const rankingItems = computed(() => matchStore.ranking?.items ?? [])
const customResult = computed(() => matchStore.result)
const topSixJobIds = computed(() => new Set(rankingItems.value.map((item) => item.job_id)))
const jobsPage = computed(() => getPageSlice(matchStore.jobs, currentJobPage.value, 6))

watch(jobsPage, (page) => {
  if (currentJobPage.value !== page.page) {
    currentJobPage.value = page.page
  }
})

const stageOptions = [
  { label: '新兴岗位', value: 'emerging' },
  { label: '增长岗位', value: 'growing' },
  { label: '成熟岗位', value: 'mature' },
]

const stageLabels: Record<string, string> = {
  emerging: '新兴岗位',
  growing: '增长岗位',
  mature: '成熟岗位',
}

function formatScore(score: number) {
  return `${Math.round(score)}%`
}

async function ensureResumeContext() {
  if (resumeStore.resumeId) {
    matchStore.setResumeId(resumeStore.resumeId)
  }
  if (!matchStore.resumeId) {
    ElMessage.warning('请先上传并确认人才画像')
    return false
  }
  return true
}

async function runRanking() {
  if (!(await ensureResumeContext())) return
  try {
    rankingErrorText.value = ''
    const ranking = await matchStore.runRanking()
    const topJob = ranking.items[0]
    if (topJob) {
      const localJob = matchStore.jobs.find((job) => job.id === topJob.job_id)
      if (localJob) {
        matchStore.selectJob(localJob)
      } else {
        matchStore.setJobId(topJob.job_id)
      }
    }
    await nextTick()
    rankingPanelRef.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    ElMessage.success('最佳岗位匹配已生成')
  } catch (error) {
    rankingErrorText.value = error instanceof Error ? error.message : '岗位排行计算失败'
  }
}

async function loadJobs() {
  try {
    currentJobPage.value = 1
    const params: JobSearchParams = { keyword: keyword.value, stage: stage.value }
    await matchStore.searchJobs(params)
    if (!matchStore.selectedJob) {
      const preferred = matchStore.jobs.find((job) => job.id === matchStore.jobId) ?? matchStore.jobs[0]
      if (preferred) matchStore.selectJob(preferred)
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '岗位库加载失败')
  }
}

function selectJob(job: JobSummary) {
  matchStore.selectJob(job)
  customMatchErrorText.value = ''
}

async function runCustomMatch() {
  if (!(await ensureResumeContext())) return
  const job = matchStore.selectedJob ?? matchStore.jobs.find((item) => item.id === matchStore.jobId)
  if (!job) {
    ElMessage.warning('请先选择一个目标岗位')
    return
  }
  try {
    customMatchErrorText.value = ''
    await matchStore.run({ job_id: job.id })
  } catch (error) {
    customMatchErrorText.value = error instanceof Error ? error.message : '指定岗位匹配失败'
  }
}

function openCareerPath(item: MatchRankingItem) {
  matchStore.setJobId(item.job_id)
  void router.push({
    name: 'careerPath',
    query: {
      jobId: item.job_id,
      jobVersionId: item.job_version_id,
      jobName: item.job_name,
    },
  })
}

function openSelectedCareerPath() {
  const job = matchStore.selectedJob
  if (!job) return
  void router.push({
    name: 'careerPath',
    query: {
      jobId: job.id,
      jobVersionId: customResult.value?.job_version_id,
      jobName: job.name,
    },
  })
}

onMounted(async () => {
  if (resumeStore.resumeId) {
    matchStore.setResumeId(resumeStore.resumeId)
  }
  await loadJobs()
})
</script>

<template>
  <div class="page-grid matching-page">
    <section class="panel match-hero">
      <div>
        <span class="section-kicker">MATCH DIAGNOSIS</span>
        <h2>岗位匹配诊断</h2>
        <p class="muted">基于已确认的人才画像计算最适合的岗位；需要深入比较时，可在下方选择目标岗位。</p>
      </div>
      <div class="hero-meta">
        <el-button
          type="primary"
          class="hero-run-button"
          :loading="matchStore.loading"
          data-testid="matching-submit-button"
          @click="runRanking"
        >
          <el-icon><DataAnalysis /></el-icon>
          计算 Top 岗位
        </el-button>
      </div>
    </section>

    <el-alert v-if="rankingErrorText" :title="rankingErrorText" type="error" show-icon :closable="false" />

    <section ref="rankingPanelRef" class="panel ranking-panel" data-testid="matching-top-six">
      <div class="ranking-header">
        <div>
          <span class="section-kicker">TOP MATCHED ROLES</span>
          <h2>综合匹配度最高的岗位</h2>
          <p v-if="matchStore.ranking" class="muted">已评估 {{ matchStore.ranking.evaluated_job_count }} 个岗位，仅展示前 {{ rankingItems.length }} 个。</p>
        </div>
        <el-tag v-if="matchStore.ranking" type="info" effect="plain">{{ matchStore.ranking.algorithm_version }}</el-tag>
      </div>

      <div
        v-if="matchStore.loading"
        class="ranking-progress"
        role="status"
        aria-live="polite"
        data-testid="matching-ranking-progress"
      >
        <div class="ranking-progress-copy">
          <strong>正在计算岗位匹配度</strong>
          <span>正在核对技能、项目证据与岗位要求，完成后将展示前 6 个岗位。</span>
        </div>
        <el-progress
          :percentage="100"
          :indeterminate="true"
          :show-text="false"
          :stroke-width="8"
        />
      </div>

      <div v-if="matchStore.loading && !rankingItems.length" class="ranking-grid" data-testid="matching-loading">
        <el-skeleton v-for="index in 6" :key="index" :rows="3" animated class="ranking-skeleton" />
      </div>

      <el-empty v-else-if="!rankingItems.length" description="计算完成后将在这里展示最匹配的岗位" data-testid="matching-empty" />

      <div v-else class="ranking-grid">
        <article
          v-for="item in rankingItems"
          :key="item.job_id"
          class="rank-card"
          :class="{ champion: item.rank === 1, gated: !item.hard_gate_passed }"
          :data-testid="`matching-rank-${item.rank}`"
        >
          <span class="rank-badge">TOP {{ item.rank }}</span>
          <el-progress type="circle" :percentage="Math.round(item.score)" :width="132" :stroke-width="8" :format="() => formatScore(item.score)" />
          <strong>{{ item.job_name }}</strong>
          <el-tag size="small" :type="item.hard_gate_passed ? 'success' : 'warning'">
            {{ item.hard_gate_passed ? '硬门槛通过' : '存在硬门槛风险' }}
          </el-tag>
          <el-button type="primary" plain :data-testid="`career-path-button-${item.rank}`" @click="openCareerPath(item)">
            制定成长路径
            <el-icon><ArrowRight /></el-icon>
          </el-button>
        </article>
      </div>
    </section>

    <section class="panel custom-match-panel" data-testid="custom-job-matching">
      <div class="custom-header">
        <div>
          <span class="section-kicker">CUSTOM MATCH</span>
          <h2>自主选择目标岗位</h2>
        </div>
        <el-tag type="info" effect="plain">筛选结果 {{ matchStore.jobs.length }} 个</el-tag>
      </div>

      <div class="job-filters">
        <el-input
          v-model="keyword"
          clearable
          placeholder="搜索岗位名称"
          data-testid="custom-job-search-input"
          @keyup.enter="loadJobs"
          @clear="loadJobs"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="stage" clearable placeholder="发展阶段" data-testid="custom-job-stage-select" @change="loadJobs">
          <el-option v-for="option in stageOptions" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
        <el-button :loading="matchStore.jobsLoading" data-testid="custom-job-search-button" @click="loadJobs">
          <el-icon><Search /></el-icon>
          搜索岗位
        </el-button>
      </div>

      <el-alert v-if="matchStore.jobsLoading && !matchStore.jobs.length" title="岗位加载中..." type="info" show-icon :closable="false" />

      <el-empty
        v-else-if="!matchStore.jobs.length"
        description="没有找到符合条件的岗位，请调整搜索条件"
        data-testid="custom-job-empty"
      />

      <div v-else class="job-list-content">
        <p class="job-result-summary" data-testid="custom-job-result-summary">
          显示第 {{ jobsPage.start }}–{{ jobsPage.end }} 个，共 {{ jobsPage.total }} 个岗位
        </p>

        <div class="job-grid">
          <button
            v-for="job in jobsPage.items"
            :key="job.id"
            class="job-card"
            :class="{ selected: matchStore.selectedJob?.id === job.id, featured: topSixJobIds.has(job.id) }"
            type="button"
            @click="selectJob(job)"
          >
            <span class="job-stage">{{ stageLabels[job.stage] ?? job.stage }}</span>
            <strong class="job-name" :title="job.name">{{ job.name }}</strong>
            <small>{{ job.company_count }} 家公司 · {{ job.jd_count }} 条岗位样本</small>
            <el-tag size="small" :type="topSixJobIds.has(job.id) ? 'success' : 'info'">
              {{ topSixJobIds.has(job.id) ? '已进入 Top6' : '可作为对比目标' }}
            </el-tag>
          </button>
        </div>

        <el-pagination
          v-if="jobsPage.total > jobsPage.pageSize"
          v-model:current-page="currentJobPage"
          class="job-pagination"
          background
          layout="prev, pager, next"
          :page-size="jobsPage.pageSize"
          :total="jobsPage.total"
          data-testid="custom-job-pagination"
        />
      </div>

      <div class="custom-actions">
        <div class="selected-job-note">
          <span>当前目标岗位</span>
          <strong>{{ matchStore.selectedJob?.name ?? '未选择' }}</strong>
        </div>
        <el-button type="primary" :loading="matchStore.customMatchLoading" data-testid="run-match" @click="runCustomMatch">
          <el-icon><DataAnalysis /></el-icon>
          开始匹配
        </el-button>
      </div>
    </section>

    <el-alert v-if="customMatchErrorText" :title="customMatchErrorText" type="error" show-icon :closable="false" />

    <section v-if="customResult" class="panel score-panel" data-testid="custom-match-result">
      <span class="section-kicker">OVERALL MATCH</span>
      <el-progress type="dashboard" :percentage="Math.round(customResult.score)" :width="190" />
      <h2>综合匹配度 {{ customResult.score }}</h2>
      <p class="muted">目标岗位：{{ customResult.job_name ?? matchStore.selectedJob?.name ?? '当前岗位' }}</p>
      <el-button type="primary" data-testid="custom-career-path-button" @click="openSelectedCareerPath">
        制定成长路径
        <el-icon><ArrowRight /></el-icon>
      </el-button>
    </section>
  </div>
</template>

<style scoped>
.matching-page { gap: 16px; }
.section-kicker { color: var(--color-primary); font-size: 11px; font-weight: 700; letter-spacing: 0.12em; }
.match-hero {
  position: relative;
  overflow: hidden;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 32px;
  align-items: center;
  padding: 26px 28px;
  border-color: rgba(0, 108, 255, 0.22);
  background:
    radial-gradient(circle at 84% 22%, rgba(0, 108, 255, 0.08), transparent 30%),
    linear-gradient(135deg, rgba(255, 255, 255, 0.98), rgba(248, 251, 255, 0.94));
}
.match-hero::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background-image:
    linear-gradient(rgba(0, 108, 255, 0.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(0, 108, 255, 0.035) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: linear-gradient(90deg, black, transparent 78%);
}
.match-hero > * { position: relative; z-index: 1; }
.match-hero h2 { margin: 8px 0 10px; font-size: 32px; line-height: 1.25; }
.match-hero .muted { max-width: 720px; margin: 0; font-size: 15px; line-height: 1.65; }
.hero-meta { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; justify-content: flex-end; }
.hero-run-button { min-width: 184px; height: 46px; font-size: 15px; font-weight: 700; }
.ranking-header, .custom-header { display: flex; align-items: start; justify-content: space-between; gap: 16px; }
.ranking-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.rank-card { display: grid; justify-items: center; gap: 10px; padding: 18px; border: 1px solid var(--color-border); border-radius: 16px; background: rgba(255, 255, 255, 0.04); text-align: center; }
.rank-card.champion { border-color: rgba(26, 209, 255, 0.35); box-shadow: 0 0 0 1px rgba(26, 209, 255, 0.12) inset; }
.rank-card.gated { opacity: 0.92; }
.rank-badge { padding: 4px 10px; border-radius: 999px; background: rgba(0, 120, 255, 0.18); color: var(--color-primary); font-size: 12px; font-weight: 700; }
.rank-card strong { font-size: 16px; line-height: 1.35; }
.ranking-skeleton { min-height: 286px; }
.ranking-progress { display: grid; gap: 10px; margin: 18px 0 4px; padding: 14px 16px; border: 1px solid rgba(0, 108, 255, 0.16); border-radius: 10px; background: linear-gradient(90deg, rgba(0, 108, 255, 0.06), rgba(0, 185, 239, 0.04)); }
.ranking-progress-copy { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; }
.ranking-progress-copy strong { color: var(--color-text-primary); font-size: 14px; }
.ranking-progress-copy span { color: var(--color-text-secondary); font-size: 13px; }
.job-filters { display: grid; grid-template-columns: minmax(240px, 1.2fr) 220px auto; gap: 12px; margin-top: 12px; }
.job-list-content { display: grid; gap: 14px; margin-top: 16px; }
.job-result-summary { margin: 0; color: var(--color-text-secondary); font-size: 13px; }
.job-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.job-card { display: grid; gap: 8px; padding: 14px; border: 1px solid var(--color-border); border-radius: 14px; background: rgba(255, 255, 255, 0.03); text-align: left; cursor: pointer; transition: transform 0.18s ease, border-color 0.18s ease, background 0.18s ease; }
.job-card:hover { transform: translateY(-2px); border-color: rgba(26, 209, 255, 0.35); }
.job-card.selected { border-color: rgba(26, 209, 255, 0.65); background: rgba(26, 209, 255, 0.08); }
.job-card.featured { box-shadow: 0 0 0 1px rgba(82, 196, 26, 0.12) inset; }
.job-stage { color: var(--color-primary); font-size: 12px; font-weight: 700; }
.job-card strong { font-size: 15px; }
.job-card small { color: var(--color-text-secondary); }
.job-name { display: -webkit-box; min-height: 42px; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-height: 1.4; }
.job-pagination { justify-content: center; }
.custom-actions { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--color-border); }
.selected-job-note { display: grid; gap: 2px; }
.selected-job-note span { color: var(--color-text-secondary); font-size: 12px; }
.selected-job-note strong { font-size: 15px; }
.score-panel { display: grid; place-items: center; align-content: center; gap: 10px; min-height: 310px; text-align: center; }
.score-panel h2 { margin: 6px 0 0; }

@media (max-width: 1280px) {
  .match-hero { grid-template-columns: 1fr; }
  .hero-meta { justify-content: flex-start; }
  .ranking-grid,
  .job-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .job-filters { grid-template-columns: 1fr 1fr auto; }
}

@media (max-width: 760px) {
  .ranking-grid,
  .job-grid,
  .job-filters { grid-template-columns: 1fr; }
  .hero-meta { align-items: stretch; flex-direction: column; }
  .match-hero { padding: 20px; }
  .match-hero h2 { font-size: 26px; }
  .hero-run-button { width: 100%; }
  .ranking-progress-copy { align-items: flex-start; flex-direction: column; gap: 4px; }
  .custom-actions { flex-direction: column; align-items: stretch; }
}
</style>
