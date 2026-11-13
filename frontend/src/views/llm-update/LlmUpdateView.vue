<script setup lang="ts">
import { useBackgroundTask, useTaskSubmission } from '@/composables/useBackgroundTask'
import StorageReceiptCard from '@/components/StorageReceiptCard.vue'
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  createExternalEvidenceTask,
  type ExternalEvidencePayload,
  type ExternalEvidenceSource,
} from '@/api/externalEvidence'
import {
  createLlmUpdateTask,
  type LlmUpdatePayload,
  type LlmUpdateTask,
  type LlmUpdateSource,
} from '@/api/llmUpdates'
import { useBackgroundTaskStore, taskIsActive } from '@/stores/backgroundTasks'
import { workspaceCopy } from '@/views/data-provenance/copy'

interface SourceOption<T extends string> {
  value: T
  label: string
  description: string
  kind: string
}

interface ResultRow {
  item: string
  value: string
}

const draftStorageKey = 'jobgraph:llm-update:draft:v1'
const background = useBackgroundTaskStore()
const submitTask = useTaskSubmission()

const jdSourceOptions: SourceOption<LlmUpdateSource>[] = [
  { value: 'ncss', label: 'NCSS', description: '当前基线 JD 来源', kind: '公共平台' },
  { value: 'bytedance', label: '字节跳动', description: '公开社招岗位', kind: '企业' },
  { value: 'dji', label: '大疆', description: '公开社招岗位', kind: '企业' },
  { value: 'oppo', label: 'OPPO', description: '公开社招岗位', kind: '企业' },
  { value: 'bilibili', label: '哔哩哔哩', description: '公开社招岗位', kind: '企业' },
  { value: 'vivo', label: 'vivo', description: '公开社招岗位', kind: '企业' },
  { value: 'didi', label: '滴滴', description: '公开社招岗位', kind: '企业' },
  { value: 'ctrip', label: '携程', description: '公开社招岗位', kind: '企业' },
  { value: 'tencent', label: '腾讯', description: '公开招聘岗位', kind: '企业' },
  { value: 'jingdong', label: '京东', description: '公开招聘岗位', kind: '企业' },
  { value: 'baidu', label: '百度', description: '公开招聘岗位', kind: '企业' },
  { value: 'meituan', label: '美团', description: '公开招聘岗位', kind: '企业' },
  { value: 'xiaomi', label: '小米', description: '公开招聘岗位', kind: '企业' },
  { value: 'alibaba', label: '阿里', description: '公开招聘岗位', kind: '企业' },
  { value: 'netease', label: '网易', description: '公开招聘岗位', kind: '企业' },
  { value: 'kuaishou', label: '快手', description: '公开招聘岗位', kind: '企业' },
  { value: 'huawei', label: '华为', description: '公开招聘岗位（支持 OCR 兜底）', kind: '企业' },
  { value: 'deepseek', label: 'DeepSeek', description: '公开招聘岗位', kind: '企业' },
  { value: 'unitree', label: '宇树科技', description: '公开招聘岗位', kind: '企业' },
  { value: 'catl', label: '宁德时代', description: '公开招聘岗位', kind: '企业' },
  { value: 'byd', label: '比亚迪', description: '公开招聘岗位', kind: '企业' },
  { value: 'sf', label: '顺丰', description: '公开社招岗位', kind: '企业' },
  { value: 'lenovo', label: '联想', description: '公开招聘岗位', kind: '企业' },
  { value: 'zte', label: '中兴通讯', description: '公开招聘岗位', kind: '企业' },
  { value: 'moonshot', label: '月之暗面', description: '公开社招岗位', kind: '企业' },
  { value: 'iflytek', label: '科大讯飞', description: '公开社招岗位', kind: '企业' },
  { value: 'inspur', label: '浪潮', description: '公开社招岗位', kind: '企业' },
  { value: 'mihoyo', label: '米哈游', description: '公开社招岗位', kind: '企业' },
  { value: 'cambricon', label: '寒武纪', description: '公开社招岗位', kind: '企业' },
  { value: 'sensetime', label: '商汤科技', description: '公开社招岗位', kind: '企业' },
  { value: 'hikvision', label: '海康威视', description: '公开社招岗位', kind: '企业' },
  { value: 'minimax', label: 'MiniMax', description: '公开招聘岗位', kind: '企业' },
  { value: 'zhipu', label: '智谱AI', description: '公开招聘岗位', kind: '企业' },
  { value: 'hypergryph', label: '鹰角网络', description: '公开招聘岗位', kind: '企业' },
  { value: 'pwrd', label: '完美世界', description: '公开招聘岗位', kind: '企业' },
  { value: 'lilith', label: '莉莉丝游戏', description: '公开招聘岗位', kind: '企业' },
  { value: 'shengqu', label: '盛趣游戏', description: '公开招聘岗位', kind: '企业' },
  { value: 'papegames', label: '叠纸游戏', description: '公开招聘岗位', kind: '企业' },
  { value: 'yostar', label: '悠星网络', description: '公开招聘岗位', kind: '企业' },
  { value: 'kurogame', label: '库洛游戏', description: '公开招聘岗位', kind: '企业' },
  { value: 'xiaohongshu', label: '小红书', description: '公开招聘岗位', kind: '企业' },
  { value: 'antgroup', label: '蚂蚁集团', description: '公开招聘岗位', kind: '企业' },
  { value: 'honor', label: '荣耀', description: '公开社招岗位', kind: '企业' },
  { value: 'h3c', label: '新华三', description: '公开社招岗位', kind: '企业' },
  { value: 'smic', label: '中芯国际', description: '公开社招岗位', kind: '企业' },
  { value: 'gbits', label: '吉比特', description: '公开招聘岗位', kind: '企业' },
  { value: 'chinatelecom', label: '中国电信', description: '公开招聘岗位', kind: '企业' },
  { value: 'chinamobile', label: '中国移动', description: '公开招聘岗位', kind: '企业' },
  { value: 'icbc', label: '工商银行', description: '公开招聘岗位', kind: '企业' },
  { value: 'bankcomm', label: '交通银行', description: '公开招聘岗位', kind: '企业' },
  { value: 'ccb', label: '建设银行', description: '公开招聘岗位', kind: '企业' },
  { value: 'amap', label: '高德地图', description: '公开社招岗位', kind: '企业' },
  { value: 'haier', label: '海尔', description: '公开社招岗位', kind: '企业' },
]

const evidenceSourceOptions: SourceOption<ExternalEvidenceSource>[] = [
  { value: 'infoq', label: 'InfoQ', description: '技术博客 RSS', kind: '博客' },
  { value: 'github', label: 'GitHub', description: '仓库热度 API', kind: '开源' },
  { value: 'stackoverflow', label: 'Stack Overflow', description: '问答热度 API', kind: '论坛' },
  { value: 'cnblogs', label: '博客园', description: '中文技术博客', kind: '博客' },
  { value: 'juejin', label: '掘金', description: '中文技术社区', kind: '社区' },
]

const pageOptions = [1, 2, 3, 5, 10, 20]
const pageSizeOptions = [1, 5, 10, 20, 50, 100]
const jdLimitOptions = [1, 5, 10, 20, 50, 100, 200]
const evidenceTotalLimitOptions = [10, 30, 50, 100, 200, 500]
const delayOptions = [0, 1, 2, 3, 5, 10, 30, 60]
const timeoutOptions = [10, 20, 30, 60, 90, 120, 180]

const huaweiRecruitmentUrl = 'https://career.huawei.com/cn/social-recruitment-job-list?keyWord='

const jdForm = reactive({
  sources: jdSourceOptions.map((source) => source.value) as LlmUpdateSource[],
  keywordsText: 'AI\n人工智能\n大数据',
  pages: 2,
  pageSize: 10,
  perSourceLimit: 10,
  crawlDelay: 3,
  enableOcr: false,
  ocrImagesText: '',
  ocrImageDir: '',
  ocrScreenshotUrl: huaweiRecruitmentUrl,
})

const storageForm = reactive({
  persistToDb: true,
})

const evidenceForm = reactive({
  sources: ['infoq', 'github', 'stackoverflow', 'cnblogs', 'juejin'] as ExternalEvidenceSource[],
  keywordsText: 'AI Agent\nlarge language model',
  pages: 1,
  perPage: 10,
  totalLimit: 30,
  limitPerSource: 10,
  delay: 3,
  timeout: 30,
  githubTokenEnv: 'JOBGRAPH_EMPTY_GITHUB_TOKEN',
  useLlmNormalizer: true,
})

const jdTask = useBackgroundTask('crawl')
const evidenceTask = useBackgroundTask('evidence')
const jdSubmitting = computed(() => Boolean(background.submitting.crawl) || Boolean(jdTask.value && taskIsActive(jdTask.value.status)))
const evidenceSubmitting = computed(() => Boolean(background.submitting.evidence) || Boolean(evidenceTask.value && taskIsActive(evidenceTask.value.status)))
const jdErrorText = ref('')
const evidenceErrorText = ref('')
const jdAdvancedPanels = ref<string[]>([])
const evidenceAdvancedPanels = ref<string[]>([])
const jdTaskDetailPanels = ref<string[]>([])
const evidenceTaskDetailPanels = ref<string[]>([])
const logDisplayLimit = 60

const visibleJdLogs = computed(() => jdTask.value?.logs.slice(-logDisplayLimit) ?? [])
const visibleEvidenceLogs = computed(() => evidenceTask.value?.logs.slice(-logDisplayLimit) ?? [])
const hiddenJdLogCount = computed(() => Math.max(0, (jdTask.value?.logs.length ?? 0) - visibleJdLogs.value.length))
const hiddenEvidenceLogCount = computed(() => Math.max(0, (evidenceTask.value?.logs.length ?? 0) - visibleEvidenceLogs.value.length))

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function restoreForm(target: object, stored: unknown) {
  if (!isRecord(stored)) return
  for (const [key, current] of Object.entries(target)) {
    const candidate = stored[key]
    if (Array.isArray(current)) {
      if (Array.isArray(candidate) && candidate.every((item) => typeof item === 'string')) {
        Reflect.set(target, key, [...candidate])
      }
    } else if (typeof candidate === typeof current) {
      Reflect.set(target, key, candidate)
    }
  }
}

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value))
}

function restoreDraft() {
  try {
    const raw = window.localStorage.getItem(draftStorageKey)
    if (!raw) return
    const draft = JSON.parse(raw) as unknown
    if (!isRecord(draft) || draft.version !== 1) return
    restoreForm(jdForm, draft.jd)
    restoreForm(evidenceForm, draft.evidence)
    restoreForm(storageForm, draft.storage)
    jdForm.sources = jdForm.sources.filter((source) => jdSourceOptions.some((item) => item.value === source))
    evidenceForm.sources = evidenceForm.sources.filter((source) => evidenceSourceOptions.some((item) => item.value === source))
    jdForm.pages = clamp(jdForm.pages, 1, 20)
    jdForm.pageSize = clamp(jdForm.pageSize, 1, 100)
    jdForm.perSourceLimit = clamp(jdForm.perSourceLimit, 1, 200)
    jdForm.crawlDelay = clamp(jdForm.crawlDelay, 0, 60)
    evidenceForm.pages = clamp(evidenceForm.pages, 1, 20)
    evidenceForm.perPage = clamp(evidenceForm.perPage, 1, 100)
    evidenceForm.totalLimit = clamp(evidenceForm.totalLimit, 1, 500)
    evidenceForm.limitPerSource = clamp(evidenceForm.limitPerSource, 1, 200)
    evidenceForm.delay = clamp(evidenceForm.delay, 0, 60)
    evidenceForm.timeout = clamp(evidenceForm.timeout, 5, 180)
  } catch {
    window.localStorage.removeItem(draftStorageKey)
  }
}

function saveDraft() {
  try {
    window.localStorage.setItem(draftStorageKey, JSON.stringify({
      version: 1,
      jd: { ...jdForm },
      evidence: {
        sources: [...evidenceForm.sources],
        keywordsText: evidenceForm.keywordsText,
        pages: evidenceForm.pages,
        perPage: evidenceForm.perPage,
        totalLimit: evidenceForm.totalLimit,
        limitPerSource: evidenceForm.limitPerSource,
        delay: evidenceForm.delay,
        timeout: evidenceForm.timeout,
        githubTokenEnv: evidenceForm.githubTokenEnv,
        useLlmNormalizer: evidenceForm.useLlmNormalizer,
      },
      storage: { ...storageForm },
    }))
  } catch {
    // Storage may be disabled or full; the page remains usable without persistence.
  }
}

restoreDraft()

watch([jdForm, evidenceForm, storageForm], saveDraft, { deep: true })

const huaweiSelected = computed(() => jdForm.sources.includes('huawei'))
const ocrImagePaths = computed(() => splitLines(jdForm.ocrImagesText))
const hasJdKeywords = computed(() => Boolean(splitLines(jdForm.keywordsText).length))
const hasOcrInput = computed(() => {
  if (!jdForm.enableOcr || !huaweiSelected.value) return false
  return Boolean(ocrImagePaths.value.length || jdForm.ocrImageDir.trim() || jdForm.ocrScreenshotUrl.trim())
})
const canStartJd = computed(() => jdForm.sources.length > 0 && (hasJdKeywords.value || hasOcrInput.value))
const canStartEvidence = computed(() => evidenceForm.sources.length > 0 && Boolean(splitLines(evidenceForm.keywordsText).length))
const selectedJdSources = computed(() => jdSourceOptions.filter((item) => jdForm.sources.includes(item.value)))
const selectedEvidenceSources = computed(() => evidenceSourceOptions.filter((item) => evidenceForm.sources.includes(item.value)))
const expectedJdTotal = computed(() => jdForm.sources.length * jdForm.perSourceLimit)
const boundedJdTaskLimit = computed(() => Math.min(expectedJdTotal.value, 3000))

const jdStatusTone = computed(() => tagTone(jdTask.value?.status))
const evidenceStatusTone = computed(() => tagTone(evidenceTask.value?.status))

const heroMetrics = computed(() => [
  { label: 'JD 来源', value: jdForm.sources.length, unit: `/${jdSourceOptions.length}`, tone: 'primary' },
  { label: 'Evidence 来源', value: evidenceSourceOptions.length, unit: '个', tone: 'success' },
  { label: '华为 OCR', value: jdForm.enableOcr && huaweiSelected.value ? 'ON' : 'OFF', unit: '', tone: 'warning' },
  { label: 'JD 预计', value: expectedJdTotal.value, unit: '条', tone: 'primary' },
  { label: '输出策略', value: storageForm.persistToDb ? '入库' : '文件', unit: '', tone: storageForm.persistToDb ? 'success' : 'warning' },
])

const jdResultRows = computed<ResultRow[]>(() => toRows([
  ['任务目录', jdTask.value?.result.task_dir],
  ['原始输出', jdTask.value?.result.raw_output_path],
  ['分源原始输出', formatList(jdTask.value?.result.raw_output_paths ?? jdTask.value?.request?.raw_output_paths)],
  ['Spark X2 标准化', jdTask.value?.result.normalized_output_path],
  ['分源标准化输出', formatList(jdTask.value?.result.normalized_output_paths ?? jdTask.value?.request?.normalized_output_paths)],
  ['标准化失败暂存', formatList(jdTask.value?.result.normalization_failed_paths ?? jdTask.value?.request?.normalization_failed_paths)],
  ['失败重试输出', formatList(jdTask.value?.result.retry_normalized_output_paths ?? jdTask.value?.request?.retry_normalized_output_paths)],
  ['重试后仍失败', formatList(jdTask.value?.result.retry_failed_paths ?? jdTask.value?.request?.retry_failed_paths)],
  ['失败/重试统计', formatRetryStats(jdTask.value?.result)],
  ['LLM 全局并发', jdTask.value?.result.llm_concurrency],
  ['清洗输出', jdTask.value?.result.cleaned_output_path],
  ['去重输出', jdTask.value?.result.deduplicated_output_path],
  ['处理后 JD 记录', jdTask.value?.result.governed_records_output_path],
  ['最终 governed_jds', jdTask.value?.result.governed_output_path ?? jdTask.value?.result.final_output_path],
  ['来源计数', formatSourceCounts(jdTask.value?.result.source_counts)],
  ['跳过来源', formatSourceErrors(jdTask.value?.result.source_errors)],
  ['图谱输出', jdTask.value?.result.knowledge_graph_output_path],
  ['治理报告', jdTask.value?.result.report_output_path],
  ['写入处理条数', jdTask.value?.result.persisted_count],
  ['写入步骤状态', jdTask.value?.result.storage_result?.status],
]))

const evidenceResultRows = computed<ResultRow[]>(() => toRows([
  ['任务目录', evidenceTask.value?.result.task_dir],
  ['raw 目录', evidenceTask.value?.result.raw_dir],
  ['processed 目录', evidenceTask.value?.result.processed_dir],
  ['source_documents', evidenceTask.value?.result.source_documents_path],
  ['evidence_items', evidenceTask.value?.result.evidence_items_path],
  ['summary', evidenceTask.value?.result.summary_path],
  ['入库数量', evidenceTask.value?.result.persisted_count],
  ['来源计数', formatSourceCounts(evidenceTask.value?.result.source_counts)],
  ['失败计数', formatSourceCounts(evidenceTask.value?.result.failed_counts)],
]))

function splitLines(value: string): string[] {
  return value
    .split(/[\n,，]+/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function tagTone(status?: string) {
  if (status === 'success') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'running' || status === 'pending') return 'warning'
  return 'info'
}

function toRows(entries: Array<[string, string | number | undefined | null]>): ResultRow[] {
  return entries.map(([item, value]) => ({ item, value: value == null || value === '' ? '等待生成' : String(value) }))
}

function formatList(value?: string[]): string {
  return value?.length ? value.join('\n') : ''
}

function formatSourceCounts(value?: Record<string, number>): string {
  if (!value) return ''
  return Object.entries(value)
    .map(([source, count]) => `${source}: ${count}`)
    .join(', ')
}

function formatRetryStats(result?: LlmUpdateTask['result']): string {
  if (!result) return ''
  const stats = [
    ['首次失败', result.normalization_failed_count],
    ['重试成功', result.retry_record_count],
    ['仍需人工处理', result.retry_failed_count],
  ].filter(([, value]) => typeof value === 'number')
  return stats.map(([label, value]) => `${label}: ${value}`).join(', ')
}

function formatSourceErrors(value?: Record<string, string>): string {
  if (!value) return ''
  const entries = Object.entries(value)
  return entries.length ? entries.map(([source, error]) => `${source}: ${error}`).join('\n') : ''
}

function formatStorageMode(value?: boolean): string {
  return (value ?? storageForm.persistToDb) ? '处理后入库' : '只保留文件'
}

function buildJdPayload(): LlmUpdatePayload {
  return {
    source: jdForm.sources[0],
    sources: [...jdForm.sources],
    keywords: splitLines(jdForm.keywordsText),
    pages: jdForm.pages,
    page_size: jdForm.pageSize,
    crawl_limit: boundedJdTaskLimit.value,
    per_source_limit: jdForm.perSourceLimit,
    crawl_delay: jdForm.crawlDelay,
    normalize_limit: boundedJdTaskLimit.value,
    llm_concurrency: 20,
    enable_ocr: jdForm.enableOcr,
    ocr_images: ocrImagePaths.value,
    ocr_image_dir: jdForm.ocrImageDir.trim() || undefined,
    ocr_screenshot_url: jdForm.ocrScreenshotUrl.trim() || undefined,
    persist_to_db: storageForm.persistToDb,
  }
}

function buildEvidencePayload(): ExternalEvidencePayload {
  const keywords = splitLines(evidenceForm.keywordsText)
  return {
    sources: [...evidenceForm.sources],
    keywords,
    infoq_keywords: keywords,
    github_queries: keywords.map((keyword) => `${keyword} language:Python`),
    github_token_env: evidenceForm.githubTokenEnv.trim() || 'JOBGRAPH_EMPTY_GITHUB_TOKEN',
    stackoverflow_queries: keywords,
    cnblogs_keywords: keywords,
    juejin_keywords: keywords,
    pages: evidenceForm.pages,
    per_page: evidenceForm.perPage,
    total_limit: evidenceForm.totalLimit,
    limit_per_source: evidenceForm.limitPerSource,
    delay: evidenceForm.delay,
    timeout: evidenceForm.timeout,
    use_llm_normalizer: evidenceForm.useLlmNormalizer,
    llm_concurrency: 20,
    persist_to_db: storageForm.persistToDb,
  }
}

async function startJdUpdate() {
  if (!canStartJd.value) {
    ElMessage.warning('请填写岗位关键词，或选择华为并配置 OCR 输入')
    return
  }
  jdErrorText.value = ''
  try {
    await submitTask('crawl', () => createLlmUpdateTask(buildJdPayload()))
    ElMessage.success('JD 数据更新任务已创建')
  } catch (error) {
    jdErrorText.value = error instanceof Error ? error.message : '创建 JD 更新任务失败'
  }
}

async function startEvidenceUpdate() {
  if (!canStartEvidence.value) {
    ElMessage.warning('请选择来源并填写关键词')
    return
  }
  evidenceErrorText.value = ''
  try {
    await submitTask('evidence', () => createExternalEvidenceTask(buildEvidencePayload()))
    ElMessage.success('Evidence 采集任务已创建')
  } catch (error) {
    evidenceErrorText.value = error instanceof Error ? error.message : '创建 Evidence 采集任务失败'
  }
}

</script>

<template>
  <div class="page-grid llm-update-page">
    <section class="panel workspace-intro update-hero">
      <div>
        <h2 class="panel-title">{{ workspaceCopy.crawl }}</h2>
        <p class="page-lead">统一调度 JD 与 Evidence 的采集、Spark X2 标准化和治理输出；同一个输出策略同时作用于两类数据。</p>
        <p class="draft-status" data-testid="llm-update-draft-status">表单草稿自动保存在当前浏览器；刷新后会恢复任务进度。</p>
        <div class="storage-policy" data-testid="collection-storage-policy">
          <div>
            <strong>采集结果入库</strong>
            <span>{{ storageForm.persistToDb ? 'JD 与 Evidence 治理完成后写入 PostgreSQL，同时保留 Data 副本。' : 'JD 与 Evidence 只保留在 Data 任务目录，不写入 PostgreSQL。' }}</span>
          </div>
          <el-switch
            v-model="storageForm.persistToDb"
            active-text="处理后入库"
            inactive-text="只保留文件"
            data-testid="collection-persist-switch"
          />
        </div>
      </div>
      <div class="hero-metrics">
        <article v-for="metric in heroMetrics" :key="metric.label" class="mini-metric">
          <span>{{ metric.label }}</span>
          <strong :class="metric.tone">{{ metric.value }}{{ metric.unit }}</strong>
        </article>
      </div>
    </section>

    <section class="panel source-overview">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">数据源覆盖</h2>
          <p class="muted">JD 侧支持多源批量采集并合并治理，Evidence 侧支持多源并行选择。</p>
        </div>
        <div class="status-stack">
          <el-tag :type="jdStatusTone" effect="light" data-testid="llm-update-status">
            JD {{ jdTask?.status ?? 'idle' }}
          </el-tag>
          <el-tag :type="evidenceStatusTone" effect="light" data-testid="evidence-update-status">
            Evidence {{ evidenceTask?.status ?? 'idle' }}
          </el-tag>
        </div>
      </div>
      <div class="source-summary">
        <div>
          <strong>JD 来源</strong>
          <span>{{ selectedJdSources.length }} / {{ jdSourceOptions.length }} 已选择，预计 {{ expectedJdTotal }} 条</span>
        </div>
        <div>
          <strong>Evidence 来源</strong>
          <span>{{ evidenceForm.sources.length }} / {{ evidenceSourceOptions.length }} 已选择</span>
        </div>
        <div>
          <strong>Evidence 处理</strong>
          <span>{{ evidenceForm.useLlmNormalizer ? 'Spark X2 标准化' : '规则压缩' }} · {{ storageForm.persistToDb ? 'JD / Evidence 处理后入库' : 'JD / Evidence 只写入 Data' }}</span>
        </div>
      </div>
    </section>

    <div class="page-grid grid-2">
      <section class="panel config-panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">JD 采集与治理</h2>
            <p class="muted">公开 JD 进入 Spark X2 字段统一，再接清洗、去重和 governed_jds 输出。</p>
          </div>
          <el-button
            type="primary"
            :loading="jdSubmitting || jdTask?.status === 'running' || jdTask?.status === 'pending'"
            :disabled="!canStartJd"
            data-testid="llm-update-submit"
            @click="startJdUpdate"
          >
            更新 JD
          </el-button>
        </div>

        <el-form label-position="top">
          <el-form-item label="JD 数据源">
            <el-select
              v-model="jdForm.sources"
              multiple
              filterable
              collapse-tags
              collapse-tags-tooltip
              placeholder="选择 JD 数据源"
              class="wide-select"
              data-testid="jd-source-selector"
            >
              <el-option
                v-for="source in jdSourceOptions"
                :key="source.value"
                :value="source.value"
                :label="`${source.label} · ${source.kind}`"
                :data-testid="`jd-source-${source.value}`"
              >
                <div class="select-option">
                  <strong>{{ source.label }}</strong>
                  <small>{{ source.description }}</small>
                </div>
              </el-option>
            </el-select>
            <div v-if="selectedJdSources.length" class="selection-strip">
              <el-tag v-for="source in selectedJdSources" :key="source.value" effect="light">
                {{ source.label }}
              </el-tag>
            </div>
          </el-form-item>

          <el-form-item label="岗位关键词">
            <el-input
              v-model="jdForm.keywordsText"
              type="textarea"
              :rows="4"
              data-testid="llm-keywords-input"
              placeholder="每行一个关键词，例如 AI、人工智能、大数据"
            />
          </el-form-item>

          <el-collapse v-model="jdAdvancedPanels" class="advanced-collapse">
            <el-collapse-item name="jd-advanced">
              <template #title>
                <div class="collapse-title">
                  <strong>更多 JD 参数</strong>
                  <span>页数、采集上限、间隔、OCR</span>
                </div>
              </template>
              <div class="form-grid compact-grid">
                <el-form-item label="页数">
                  <el-select v-model="jdForm.pages" class="compact-select" data-testid="llm-pages-input">
                    <el-option v-for="option in pageOptions" :key="option" :label="String(option)" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="每页数量">
                  <el-select v-model="jdForm.pageSize" class="compact-select" data-testid="llm-page-size-input">
                    <el-option v-for="option in pageSizeOptions" :key="option" :label="String(option)" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="单源采集数">
                  <el-select v-model="jdForm.perSourceLimit" class="compact-select" data-testid="llm-per-source-limit-input">
                    <el-option v-for="option in jdLimitOptions" :key="option" :label="String(option)" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="请求间隔">
                  <el-select v-model="jdForm.crawlDelay" class="compact-select" data-testid="llm-crawl-delay-input">
                    <el-option v-for="option in delayOptions" :key="option" :label="`${option} 秒`" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="预计总量">
                  <el-tag effect="light" data-testid="llm-target-total">{{ expectedJdTotal }} 条</el-tag>
                </el-form-item>
              </div>
              <div class="ocr-panel" data-testid="huawei-ocr-panel">
                <div class="ocr-panel-header">
                  <div class="ocr-panel-title">
                    <strong>华为截图 OCR 接入</strong>
                    <span>用于展示异构数据采集：企业招聘页截图或本地图片先转文字，再进入 JD 治理链路。</span>
                  </div>
                  <el-switch
                    v-model="jdForm.enableOcr"
                    :disabled="!huaweiSelected"
                    active-text="开启 OCR"
                    inactive-text="关闭 OCR"
                    data-testid="huawei-ocr-switch"
                  />
                </div>
                <div class="ocr-grid">
                  <el-form-item label="华为招聘列表 URL" class="wide">
                    <el-input
                      v-model="jdForm.ocrScreenshotUrl"
                      :disabled="!jdForm.enableOcr"
                      data-testid="huawei-ocr-url-input"
                      placeholder="https://career.huawei.com/cn/social-recruitment-job-list?keyWord="
                    />
                  </el-form-item>
                  <el-form-item label="截图文件路径" class="wide">
                    <el-input
                      v-model="jdForm.ocrImagesText"
                      type="textarea"
                      :rows="2"
                      :disabled="!jdForm.enableOcr"
                      data-testid="huawei-ocr-images-input"
                      placeholder="每行一个本地截图路径，例如 D:/jobgraph-kg/Data/screenshots/huawei_jobs.png"
                    />
                  </el-form-item>
                  <el-form-item label="截图目录">
                    <el-input
                      v-model="jdForm.ocrImageDir"
                      :disabled="!jdForm.enableOcr"
                      data-testid="huawei-ocr-dir-input"
                      placeholder="D:/jobgraph-kg/Data/screenshots"
                    />
                  </el-form-item>
                  <el-form-item label="OCR 状态">
                    <el-tag :type="jdForm.enableOcr && huaweiSelected ? 'success' : 'info'" effect="light" data-testid="huawei-ocr-state">
                      {{ huaweiSelected ? (jdForm.enableOcr ? '已开启' : '未开启') : '未选择华为源' }}
                    </el-tag>
                  </el-form-item>
                </div>
              </div>
            </el-collapse-item>
          </el-collapse>

          <el-alert
            v-if="jdErrorText"
            :title="jdErrorText"
            type="error"
            show-icon
            :closable="false"
            data-testid="llm-update-error"
          />
        </el-form>
      </section>

      <section class="panel config-panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">Evidence 采集与治理</h2>
            <p class="muted">技术博客、开源和问答来源会压缩成 evidence_items 结构。</p>
          </div>
          <el-button
            type="primary"
            :loading="evidenceSubmitting || evidenceTask?.status === 'running' || evidenceTask?.status === 'pending'"
            :disabled="!canStartEvidence"
            data-testid="evidence-update-submit"
            @click="startEvidenceUpdate"
          >
            更新 Evidence
          </el-button>
        </div>

        <el-form label-position="top">
          <el-form-item label="Evidence 数据源">
            <el-select
              v-model="evidenceForm.sources"
              multiple
              filterable
              collapse-tags
              collapse-tags-tooltip
              placeholder="选择 Evidence 数据源"
              class="wide-select"
              data-testid="evidence-source-selector"
            >
              <el-option
                v-for="source in evidenceSourceOptions"
                :key="source.value"
                :value="source.value"
                :label="`${source.label} · ${source.kind}`"
                :data-testid="`evidence-source-${source.value}`"
              >
                <div class="select-option">
                  <strong>{{ source.label }}</strong>
                  <small>{{ source.description }}</small>
                </div>
              </el-option>
            </el-select>
            <div v-if="selectedEvidenceSources.length" class="selection-strip">
              <el-tag v-for="source in selectedEvidenceSources" :key="source.value" effect="light">
                {{ source.label }}
              </el-tag>
            </div>
          </el-form-item>

          <el-form-item label="技术关键词">
            <el-input
              v-model="evidenceForm.keywordsText"
              type="textarea"
              :rows="4"
              data-testid="evidence-keywords-input"
              placeholder="每行一个关键词，例如 AI Agent、large language model"
            />
          </el-form-item>

          <el-collapse v-model="evidenceAdvancedPanels" class="advanced-collapse">
            <el-collapse-item name="evidence-advanced">
              <template #title>
                <div class="collapse-title">
                  <strong>更多 Evidence 参数</strong>
                  <span>分页、上限、超时、标准化</span>
                </div>
              </template>
              <div class="form-grid compact-grid">
                <el-form-item label="页数">
                  <el-select v-model="evidenceForm.pages" class="compact-select" data-testid="evidence-pages-input">
                    <el-option v-for="option in pageOptions" :key="option" :label="String(option)" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="每页数量">
                  <el-select v-model="evidenceForm.perPage" class="compact-select" data-testid="evidence-per-page-input">
                    <el-option v-for="option in pageSizeOptions" :key="option" :label="String(option)" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="总采集上限">
                  <el-select v-model="evidenceForm.totalLimit" class="compact-select" data-testid="evidence-total-limit-input">
                    <el-option v-for="option in evidenceTotalLimitOptions" :key="option" :label="String(option)" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="单源上限">
                  <el-select v-model="evidenceForm.limitPerSource" class="compact-select" data-testid="evidence-source-limit-input">
                    <el-option v-for="option in jdLimitOptions" :key="option" :label="String(option)" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="请求间隔">
                  <el-select v-model="evidenceForm.delay" class="compact-select" data-testid="evidence-delay-input">
                    <el-option v-for="option in delayOptions" :key="option" :label="`${option} 秒`" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="请求超时">
                  <el-select v-model="evidenceForm.timeout" class="compact-select" data-testid="evidence-timeout-input">
                    <el-option v-for="option in timeoutOptions" :key="option" :label="`${option} 秒`" :value="option" />
                  </el-select>
                </el-form-item>
                <el-form-item label="GitHub Token 环境变量">
                  <el-input v-model="evidenceForm.githubTokenEnv" data-testid="evidence-github-token-env-input" />
                </el-form-item>
                <el-form-item label="处理方式">
                  <div class="switch-row">
                    <el-switch
                      v-model="evidenceForm.useLlmNormalizer"
                      active-text="Spark X2 标准化"
                      inactive-text="规则压缩"
                      data-testid="evidence-llm-switch"
                    />
                  </div>
                </el-form-item>
              </div>
            </el-collapse-item>
          </el-collapse>

          <el-alert
            v-if="evidenceErrorText"
            :title="evidenceErrorText"
            type="error"
            show-icon
            :closable="false"
            data-testid="evidence-update-error"
          />
        </el-form>
      </section>
    </div>

    <div class="page-grid grid-2">
      <section class="panel task-panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">JD 任务进度</h2>
            <p class="muted">{{ jdTask?.message ?? '尚未创建任务' }}</p>
          </div>
          <span class="muted task-id">{{ jdTask?.task_id ?? 'no task' }}</span>
        </div>
        <div class="task-summary">
          <div class="task-summary-head">
            <div class="task-state" :class="jdStatusTone">
              <span class="state-dot" />
              <span>{{ jdTask?.status ?? 'idle' }}</span>
            </div>
            <el-tag size="small" effect="light">{{ jdTask?.stage ?? 'idle' }}</el-tag>
          </div>
          <el-progress :percentage="jdTask?.progress ?? 0" data-testid="llm-update-progress" />
          <div class="task-chip-row">
            <el-tag size="small" effect="light">记录 {{ jdTask?.result.record_count ?? '—' }}</el-tag>
            <el-tag size="small" effect="light">有效 {{ jdTask?.result.valid_count ?? '—' }}</el-tag>
            <el-tag size="small" effect="light">来源 {{ jdTask?.result.source_count ?? jdTask?.request?.sources?.length ?? '—' }}</el-tag>
            <el-tag size="small" effect="light">目标 {{ jdTask?.result.target_record_count ?? expectedJdTotal }}</el-tag>
          </div>
          <div class="task-mini-grid">
            <div><span>入库策略</span><strong>{{ formatStorageMode(jdTask?.result.persist_to_db ?? jdTask?.request?.persist_to_db) }}</strong></div>
            <div v-if="!jdTask?.result.storage_receipt"><span>写入处理条数</span><strong>{{ jdTask?.result.persisted_count ?? '等待任务完成' }}</strong></div>
            <div><span>并发</span><strong>{{ jdTask?.result.llm_concurrency ?? 20 }}</strong></div>
          </div>
        </div>
        <StorageReceiptCard
          v-if="jdTask?.result.storage_receipt"
          :task-id="jdTask.task_id"
          :initial="jdTask.result.storage_receipt"
        />

        <el-collapse v-model="jdTaskDetailPanels" class="output-collapse">
          <el-collapse-item name="jd-output">
            <template #title>
              <div class="collapse-title">
                <strong>查看输出明细</strong>
                <span>任务目录、标准化、去重、图谱写入</span>
              </div>
            </template>
            <div v-if="jdTask?.result.source_counts" class="source-counts compact-tags" data-testid="jd-source-counts">
              <el-tag v-for="(count, source) in jdTask.result.source_counts" :key="source" effect="light" size="small">
                {{ source }} {{ count }}
              </el-tag>
            </div>
            <el-table :data="jdResultRows" size="small" table-layout="fixed" data-testid="jd-output-table">
              <el-table-column prop="item" label="输出" width="160" />
              <el-table-column prop="value" label="路径 / 结果" show-overflow-tooltip />
            </el-table>
          </el-collapse-item>
        </el-collapse>
      </section>

      <section class="panel task-panel">
        <div class="panel-header">
          <div>
            <h2 class="panel-title">Evidence 任务进度</h2>
            <p class="muted">{{ evidenceTask?.message ?? '尚未创建任务' }}</p>
          </div>
          <span class="muted task-id">{{ evidenceTask?.task_id ?? 'no task' }}</span>
        </div>
        <div class="task-summary">
          <div class="task-summary-head">
            <div class="task-state" :class="evidenceStatusTone">
              <span class="state-dot" />
              <span>{{ evidenceTask?.status ?? 'idle' }}</span>
            </div>
            <el-tag size="small" effect="light">{{ evidenceTask?.stage ?? 'idle' }}</el-tag>
          </div>
          <el-progress :percentage="evidenceTask?.progress ?? 0" data-testid="evidence-update-progress" />
          <div class="task-chip-row">
            <el-tag size="small" effect="light">记录 {{ evidenceTask?.result.raw_records ?? '—' }}</el-tag>
            <el-tag size="small" effect="light">Items {{ evidenceTask?.result.evidence_items ?? '—' }}</el-tag>
            <el-tag size="small" effect="light">来源 {{ evidenceTask?.result.source_counts ? Object.keys(evidenceTask.result.source_counts).length : evidenceForm.sources.length }}</el-tag>
            <el-tag size="small" effect="light">入库 {{ evidenceTask?.result.persisted_count ?? '—' }}</el-tag>
          </div>
          <div class="task-mini-grid">
            <div><span>入库策略</span><strong>{{ formatStorageMode(evidenceTask?.result.persist_to_db) }}</strong></div>
            <div><span>关键词</span><strong>{{ splitLines(evidenceForm.keywordsText).length }}</strong></div>
            <div><span>标准化</span><strong>{{ evidenceForm.useLlmNormalizer ? 'Spark X2' : '规则' }}</strong></div>
          </div>
        </div>
        <el-collapse v-model="evidenceTaskDetailPanels" class="output-collapse">
          <el-collapse-item name="evidence-output">
            <template #title>
              <div class="collapse-title">
                <strong>查看输出明细</strong>
                <span>raw、processed、evidence_items、summary</span>
              </div>
            </template>
            <div v-if="evidenceTask?.result.source_counts" class="source-counts compact-tags" data-testid="evidence-source-counts">
              <el-tag v-for="(count, source) in evidenceTask.result.source_counts" :key="source" effect="light" size="small">
                {{ source }} {{ count }}
              </el-tag>
            </div>
            <el-table :data="evidenceResultRows" size="small" table-layout="fixed" data-testid="evidence-output-table">
              <el-table-column prop="item" label="输出" width="160" />
              <el-table-column prop="value" label="路径 / 结果" show-overflow-tooltip />
            </el-table>
          </el-collapse-item>
        </el-collapse>
      </section>
    </div>

    <section class="panel log-panel">
      <div class="panel-header">
        <h2 class="panel-title">任务日志</h2>
        <span class="muted">采集脚本和治理链路输出</span>
      </div>
      <div class="log-grid">
        <article class="log-card">
          <div class="log-card-header">
            <h3>JD 日志</h3>
            <span v-if="hiddenJdLogCount" class="muted">已省略较早的 {{ hiddenJdLogCount }} 条，仅显示最近 {{ logDisplayLimit }} 条</span>
          </div>
          <div class="log-scroll">
            <el-empty v-if="!visibleJdLogs.length" description="暂无日志" />
            <el-timeline v-else data-testid="llm-update-logs">
              <el-timeline-item
                v-for="log in visibleJdLogs"
                :key="log.id"
                :timestamp="log.created_at"
                :type="log.level === 'error' ? 'danger' : log.level === 'warning' ? 'warning' : 'primary'"
              >
                <pre>{{ log.message }}</pre>
              </el-timeline-item>
            </el-timeline>
          </div>
        </article>
        <article class="log-card">
          <div class="log-card-header">
            <h3>Evidence 日志</h3>
            <span v-if="hiddenEvidenceLogCount" class="muted">已省略较早的 {{ hiddenEvidenceLogCount }} 条，仅显示最近 {{ logDisplayLimit }} 条</span>
          </div>
          <div class="log-scroll">
            <el-empty v-if="!visibleEvidenceLogs.length" description="暂无日志" />
            <el-timeline v-else data-testid="evidence-update-logs">
              <el-timeline-item
                v-for="log in visibleEvidenceLogs"
                :key="log.id"
                :timestamp="log.created_at"
                :type="log.level === 'error' ? 'danger' : log.level === 'warning' ? 'warning' : 'primary'"
              >
                <pre>{{ log.message }}</pre>
              </el-timeline-item>
            </el-timeline>
          </div>
        </article>
      </div>
    </section>
  </div>
</template>

<style scoped>
.llm-update-page {
  gap: 16px;
}

.page-grid.grid-2 {
  align-items: stretch;
}

.update-hero {
  display: grid;
  grid-template-columns: minmax(260px, 1fr) minmax(360px, 520px);
  align-items: center;
  gap: 18px;
}

.update-hero .page-lead {
  margin-bottom: 6px;
}

.draft-status {
  margin: 0 0 12px;
  color: var(--color-text-secondary);
  font-size: 12px;
}

.storage-policy {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 14px;
  border: 1px solid #dbe7f7;
  border-radius: 8px;
  background: linear-gradient(135deg, #f8fbff, #f3f8ff);
}

.storage-policy > div {
  min-width: 0;
  display: grid;
  gap: 3px;
}

.storage-policy strong {
  color: var(--color-text-primary);
  font-size: 13px;
}

.storage-policy span {
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}

.hero-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(90px, 1fr));
  gap: 10px;
}

.mini-metric {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #f8fafc;
}

.mini-metric span {
  display: block;
  color: var(--color-text-secondary);
  font-size: 12px;
}

.mini-metric strong {
  display: block;
  margin-top: 8px;
  font-size: 22px;
  line-height: 1.1;
}

.source-overview {
  padding-bottom: 14px;
}

.status-stack,
.source-counts,
.switch-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.source-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.source-summary > div {
  min-width: 0;
  display: grid;
  gap: 4px;
  padding: 11px 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface-soft);
}

.source-summary strong {
  font-size: 12px;
  color: var(--color-text-primary);
}

.source-summary span {
  overflow-wrap: anywhere;
  color: var(--color-text-secondary);
}

.config-panel {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.wide-select {
  width: 100%;
}

.select-option {
  display: grid;
  gap: 2px;
  line-height: 1.25;
}

.select-option strong {
  color: var(--color-text-primary);
  font-size: 13px;
}

.select-option small {
  color: var(--color-text-secondary);
  font-size: 11px;
}

.selection-strip {
  max-height: 56px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
  overflow-y: auto;
  padding-right: 4px;
}

.source-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(128px, 1fr));
  width: 100%;
  gap: 8px;
}

.source-grid :deep(.el-radio-button),
.source-grid :deep(.el-checkbox-button) {
  min-width: 0;
}

.source-grid :deep(.el-radio-button__inner),
.source-grid :deep(.el-checkbox-button__inner) {
  width: 100%;
  height: 64px;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  padding: 10px 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  text-align: left;
  white-space: normal;
  box-shadow: none;
}

.source-grid :deep(.el-radio-button:first-child .el-radio-button__inner),
.source-grid :deep(.el-checkbox-button:first-child .el-checkbox-button__inner),
.source-grid :deep(.el-radio-button:last-child .el-radio-button__inner),
.source-grid :deep(.el-checkbox-button:last-child .el-checkbox-button__inner) {
  border-radius: 6px;
}

.source-option {
  display: grid;
  gap: 4px;
  line-height: 1.25;
}

.source-option strong {
  color: inherit;
  font-size: 14px;
}

.source-option small {
  color: var(--color-text-secondary);
  font-size: 11px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 24px;
}

.compact-grid {
  gap: 10px 18px;
}

.compact-select {
  width: 100%;
}

.advanced-collapse {
  margin: 8px 0 14px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  overflow: hidden;
  background: linear-gradient(135deg, #fbfdff, #f7faff);
}

.advanced-collapse :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 48px;
  padding: 0 14px;
  border-bottom-color: var(--color-border);
  background: transparent;
}

.advanced-collapse :deep(.el-collapse-item__content) {
  padding: 14px;
}

.advanced-collapse :deep(.el-collapse-item:last-child) {
  margin-bottom: 0;
}

.collapse-title {
  min-width: 0;
  display: grid;
  gap: 2px;
  line-height: 1.35;
}

.collapse-title strong {
  color: var(--color-text-primary);
  font-size: 14px;
}

.collapse-title span {
  color: var(--color-text-secondary);
  font-size: 12px;
}

.ocr-panel {
  margin: 2px 0 0;
  padding-top: 14px;
  border-top: 1px solid var(--color-border);
}

.ocr-panel-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.ocr-panel-title {
  min-width: 0;
  display: grid;
  gap: 4px;
}

.ocr-panel-title strong {
  color: var(--color-text-primary);
  font-size: 14px;
}

.ocr-panel-title span {
  max-width: 640px;
  color: var(--color-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}

.ocr-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 18px;
}

.ocr-grid .wide {
  grid-column: 1 / -1;
}

.switch-row {
  min-height: 32px;
  align-items: center;
  gap: 18px;
}

.task-panel {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.task-id {
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-meta {
  margin: 12px 0;
}

.source-counts {
  margin: 12px 0;
}

.task-summary {
  display: grid;
  gap: 12px;
  padding: 14px;
  border: 1px solid rgba(120, 151, 201, 0.22);
  border-radius: 14px;
  background:
    radial-gradient(circle at 12% 0%, rgba(99, 102, 241, 0.11), transparent 30%),
    linear-gradient(135deg, #fbfdff 0%, #f6f9ff 100%);
}

.task-summary-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.task-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  color: var(--color-text-primary);
  font-size: 14px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.state-dot {
  width: 9px;
  height: 9px;
  flex: 0 0 auto;
  border-radius: 999px;
  background: #94a3b8;
  box-shadow: 0 0 0 5px rgba(148, 163, 184, 0.14);
}

.task-state.success .state-dot {
  background: #16a34a;
  box-shadow: 0 0 0 5px rgba(22, 163, 74, 0.14);
}

.task-state.warning .state-dot {
  background: #f59e0b;
  box-shadow: 0 0 0 5px rgba(245, 158, 11, 0.16);
}

.task-state.danger .state-dot {
  background: #ef4444;
  box-shadow: 0 0 0 5px rgba(239, 68, 68, 0.14);
}

.task-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.task-mini-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.task-mini-grid > div {
  min-width: 0;
  display: grid;
  gap: 4px;
  padding: 10px;
  border: 1px solid rgba(133, 154, 184, 0.16);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.72);
}

.task-mini-grid span {
  color: var(--color-text-secondary);
  font-size: 12px;
}

.task-mini-grid strong {
  overflow: hidden;
  color: var(--color-text-primary);
  font-size: 13px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.output-collapse {
  margin-top: 12px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  overflow: hidden;
  background: #fff;
}

.output-collapse :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 46px;
  padding: 0 14px;
  background: #fbfdff;
}

.output-collapse :deep(.el-collapse-item__content) {
  max-height: 330px;
  overflow: auto;
  padding: 12px 14px 14px;
}

.compact-tags {
  margin-top: 0;
}

.log-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px;
  align-items: stretch;
}

.log-grid h3 {
  margin: 0 0 12px;
  color: var(--color-text-primary);
  font-size: 15px;
}

.log-card {
  min-width: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 14px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: var(--color-surface-soft);
}

.log-card-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.log-card-header h3 {
  margin: 0 0 12px;
}

.log-card-header .muted {
  text-align: right;
  font-size: 12px;
}

.log-scroll {
  max-height: 340px;
  overflow-y: auto;
  padding-right: 6px;
  scrollbar-gutter: stable;
}

.log-scroll :deep(.el-empty) {
  padding: 24px 0;
}

.log-scroll :deep(.el-timeline) {
  margin: 0;
}

pre {
  max-height: 180px;
  margin: 6px 0 0;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.6;
  font-size: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fff;
  border: 1px solid rgba(126, 144, 171, 0.18);
}

@media (max-width: 1180px) {
  .update-hero,
  .source-summary {
    grid-template-columns: minmax(0, 1fr);
  }

  .hero-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 920px) {
  .form-grid,
  .ocr-grid,
  .log-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .ocr-grid .wide {
    grid-column: auto;
  }

  .ocr-panel-header {
    display: grid;
  }

  .storage-policy {
    align-items: flex-start;
    flex-direction: column;
  }

  .log-scroll {
    max-height: 280px;
  }
}
</style>
