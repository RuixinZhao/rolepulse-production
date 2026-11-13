<script setup lang="ts">
import { useBackgroundTask, useTaskSubmission } from '@/composables/useBackgroundTask'
import StorageReceiptCard from '@/components/StorageReceiptCard.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { UploadFile, UploadInstance, UploadRawFile } from 'element-plus'
import { ElMessage, genFileId } from 'element-plus'
import { MagicStick } from '@element-plus/icons-vue'
import DataState from '@/components/DataState.vue'
import MetricCard from '@/components/MetricCard.vue'
import {
  createIngestionTask,
  getCleaningReport,
  getCleaningReportInsight,
  uploadDataset,
  type CleaningReportInsight,
  type IngestionOptions,
} from '@/api/ingestion'
import { useAsync } from '@/composables/useAsync'
import { useFileUpload } from '@/composables/useFileUpload'
import { useTaskStore } from '@/stores/task'
import { cancelTask, retryTask } from '@/api/tasks'
import { useBackgroundTaskStore, taskIsActive } from '@/stores/backgroundTasks'
import type { AsyncStatus } from '@/types/api'
import type { CleaningReport, DatasetUploadResult, Metric, TaskItem } from '@/types/domain'

const taskStore = useTaskStore()
const active = ref(0)
const dataset = ref<DatasetUploadResult | null>(null)
const background = useBackgroundTaskStore()
const submitTask = useTaskSubmission()
const currentTask = useBackgroundTask('upload')
const report = ref<CleaningReport | null>(null)
const reportStatus = ref<AsyncStatus>('idle')
const reportError = ref('')
const insight = ref<CleaningReportInsight | null>(null)
const insightStatus = ref<AsyncStatus>('idle')
const insightError = ref('')
const insightLoading = ref(false)
let insightRequestId = 0
let insightAbort: AbortController | null = null
const textInput = ref('')
const uploadRef = ref<UploadInstance>()
const previewUrl = ref('')
const pollWarning = computed(() => [...background.entries].reverse().find(e => e.kind === 'upload')?.warning ?? '')
const clock = ref(Date.now())
const { status, errorText, run } = useAsync()
const clockTimer = window.setInterval(() => {
  clock.value = Date.now()
}, 1000)

const upload = useFileUpload<DatasetUploadResult>({
  allowedExtensions: [
    '.json', '.csv', '.txt', '.md', '.xlsx', '.xls', '.pdf', '.docx', '.doc',
    '.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff',
  ],
  allowedMimeTypes: [
    'application/json',
    'text/csv',
    'text/plain',
    'text/markdown',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.ms-excel',
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/msword',
    'image/png',
    'image/jpeg',
    'image/webp',
    'image/bmp',
    'image/tiff',
  ],
  maxSizeMb: 30,
})
const canUpload = upload.canUpload
const selectedFile = computed(() => upload.selectedFile.value)
const selectedExtension = computed(() => {
  const name = selectedFile.value?.name ?? ''
  const extension = name.includes('.') ? name.split('.').pop() : ''
  return extension?.toLowerCase() ?? ''
})
const imageExtensions = new Set(['png', 'jpg', 'jpeg', 'webp', 'bmp', 'tif', 'tiff'])
const isSelectedImage = computed(() => imageExtensions.has(selectedExtension.value))
const fileTypeLabel = computed(() => {
  if (isSelectedImage.value) return selectedExtension.value.toUpperCase()
  if (selectedExtension.value === 'doc') return 'DOC'
  if (selectedExtension.value === 'docx') return 'DOCX'
  if (selectedExtension.value === 'pdf') return 'PDF'
  if (['xls', 'xlsx'].includes(selectedExtension.value)) return selectedExtension.value.toUpperCase()
  return selectedExtension.value.toUpperCase() || 'FILE'
})
const fileTypeClass = computed(() => {
  if (selectedExtension.value === 'pdf') return 'is-pdf'
  if (['doc', 'docx'].includes(selectedExtension.value)) return 'is-word'
  if (['xls', 'xlsx', 'csv'].includes(selectedExtension.value)) return 'is-sheet'
  if (isSelectedImage.value) return 'is-image'
  return 'is-data'
})
const selectedFileSize = computed(() => formatFileSize(selectedFile.value?.size ?? 0))

const options = ref<IngestionOptions>({
  deduplicate: true,
  filter_soft_skills: true,
  normalize_skills: true,
  discover_emerging_roles: true,
  write_graph: true,
  use_llm_normalizer: true,
  persist_to_db: true,
  llm_concurrency: 20,
})

const taskProgress = computed(() => currentTask.value?.progress ?? upload.state.progress)
const taskThroughput = computed(() => {
  if (!currentTask.value) return 0
  const startedAt = Date.parse(currentTask.value.created_at)
  if (Number.isNaN(startedAt)) return 0
  const endAt = ['success', 'failed', 'cancelled'].includes(currentTask.value.status)
    ? Date.parse(currentTask.value.updated_at ?? '') || clock.value
    : clock.value
  const minutes = Math.max(1 / 60, (endAt - startedAt) / 60000)
  const processed = Math.max(0, Math.round((taskProgress.value / 100) * (report.value?.raw_count ?? 0)))
  return Math.max(0, Math.round(processed / minutes))
})
const taskProcessedJds = computed(() => {
  const raw = report.value?.raw_count ?? 0
  return Math.max(0, Math.round((taskProgress.value / 100) * raw))
})
const taskSuccessRate = computed(() => {
  if (!report.value || !report.value.raw_count) return 0
  return Math.round((report.value.valid_count / report.value.raw_count) * 1000) / 10
})
const taskCanStart = computed(() => Boolean(dataset.value?.dataset_id || textInput.value.trim()))
const taskStageLabel = computed(() => {
  const labels: Record<string, string> = {
    upload_received: '等待任务调度',
    raw_prepared: '准备原始数据',
    llm_normalizing: 'LLM 字段标准化',
    retrying_llm_normalization: '重试失败的 LLM 请求',
    governing: '清洗、去重与时效治理',
    persisting: '写入数据库',
    completed: '任务完成',
    failed: '任务失败',
    cancelled: '任务已取消',
  }
  return labels[currentTask.value?.stage ?? ''] ?? '等待创建任务'
})
const taskStatusLabel = computed(() => {
  const labels: Record<TaskItem['status'], string> = {
    pending: '等待中',
    running: '运行中',
    success: '已完成',
    failed: '失败',
    cancelled: '已取消',
  }
  return currentTask.value ? labels[currentTask.value.status] : '未开始'
})
const taskElapsed = computed(() => {
  if (!currentTask.value) return '00:00'
  const startedAt = Date.parse(currentTask.value.created_at)
  if (Number.isNaN(startedAt)) return '00:00'
  const endAt = currentTask.value.status === 'running' || currentTask.value.status === 'pending'
    ? clock.value
    : Date.parse(currentTask.value.updated_at ?? '') || clock.value
  return formatElapsed(Math.max(0, endAt - startedAt))
})
const latestTaskLog = computed(() => taskStore.taskLogs.at(-1)?.message ?? '')
const taskActivityMessage = computed(() => {
  const message = currentTask.value?.message ?? ''
  const heartbeat = message.match(/(\d+)\/(\d+) completed; current wait (\d+)s/)
  if (heartbeat) {
    return `LLM 请求仍在处理中：已完成 ${heartbeat[1]}/${heartbeat[2]}，当前等待 ${heartbeat[3]} 秒。`
  }
  const stageMessages: Record<string, string> = {
    upload_received: '任务已经创建，正在等待后台线程调度。',
    raw_prepared: '正在整理上传文件解析出的原始记录。',
    llm_normalizing: '已提交到 Spark X2，正在等待模型返回；单条数据完成前百分比不会变化。',
    retrying_llm_normalization: '正在以更长超时时间重试失败的 LLM 请求。',
    governing: 'LLM 标准化已完成，正在执行清洗、去重和时效性处理。',
    persisting: '治理文件已经生成，正在写入数据库。',
    completed: '全部处理完成。',
    cancelled: '任务已取消。',
  }
  return stageMessages[currentTask.value?.stage ?? ''] ?? (message || latestTaskLog.value)
})
const reportMetrics = computed<Metric[]>(() => {
  if (!report.value) return []
  return [
    { label: '原始数据', value: report.value.raw_count, tone: 'primary' },
    { label: '格式异常', value: report.value.invalid_format_count, tone: 'warning' },
    { label: '完全重复', value: report.value.exact_duplicate_count, tone: 'warning' },
    { label: '近重复', value: report.value.near_duplicate_count, tone: 'warning' },
    { label: '模板 JD', value: report.value.template_count, tone: 'warning' },
    { label: '过期 JD', value: report.value.expired_count, tone: 'warning' },
    { label: '软性噪声', value: report.value.soft_noise_count, tone: 'warning' },
    { label: '有效数据', value: report.value.valid_count, tone: 'success' },
    { label: '独立证据簇', value: report.value.independent_evidence_cluster_count, tone: 'primary' },
  ]
})

const reportHighlight = computed(() => {
  if (!report.value) return null
  const raw = Math.max(1, report.value.raw_count)
  const retention = (report.value.valid_count / raw) * 100
  const rejected = raw - report.value.valid_count
  return {
    valid: report.value.valid_count,
    retention,
    clusters: report.value.independent_evidence_cluster_count,
    rejected,
  }
})

const insightConfidenceLabel = computed(() => {
  const conf = insight.value?.confidence
  if (conf === 'high') return '高'
  if (conf === 'low') return '低'
  return '中'
})

const insightScoreBand = computed(() => {
  const score = insight.value?.quality_score ?? 0
  if (score >= 85) return 'excellent'
  if (score >= 70) return 'good'
  if (score >= 50) return 'fair'
  return 'poor'
})

const insightGeneratedAtLabel = computed(() => {
  const ts = insight.value?.generated_at
  if (!ts) return ''
  const date = new Date(ts * 1000)
  const pad = (n: number) => `${n}`.padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
})

function handleFileChange(uploadFile: UploadFile) {
  if (!uploadFile.raw) return
  const accepted = upload.setFile(uploadFile.raw)
  if (accepted) {
    setPreviewFile(uploadFile.raw)
    dataset.value = null
    active.value = 1
  }
}

function handleFileExceed(files: File[]) {
  const file = files[0] as UploadRawFile | undefined
  if (!file) return
  uploadRef.value?.clearFiles()
  file.uid = genFileId()
  uploadRef.value?.handleStart(file)
}

function setPreviewFile(file: File) {
  releasePreviewUrl()
  const extension = file.name.split('.').pop()?.toLowerCase() ?? ''
  if (file.type.startsWith('image/') || imageExtensions.has(extension)) {
    previewUrl.value = URL.createObjectURL(file)
  }
}

function clearSelectedFile() {
  uploadRef.value?.clearFiles()
  upload.reset()
  releasePreviewUrl()
  dataset.value = null
  active.value = 0
}

function releasePreviewUrl() {
  if (!previewUrl.value) return
  URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
}

function formatFileSize(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function formatElapsed(durationMs: number) {
  const seconds = Math.floor(durationMs / 1000)
  const minutes = Math.floor(seconds / 60)
  return `${String(minutes).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

async function uploadSelectedDataset() {
  const result = await upload.upload(uploadDataset)
  if (!result) return
  dataset.value = result
  active.value = 2
  ElMessage.success('数据集上传完成')
}

async function createTask() {
  if (background.submitting.upload || (currentTask.value && taskIsActive(currentTask.value.status))) return
  if (!dataset.value && textInput.value.trim()) {
    const inlineFile = new File([textInput.value.trim()], 'inline_jd.txt', { type: 'text/plain' })
    dataset.value = await uploadDataset(inlineFile)
  }
  const datasetId = dataset.value?.dataset_id
  if (!datasetId) {
    ElMessage.warning('请先上传数据集或粘贴 JD 文本')
    return
  }
  await run(() => submitTask('upload', async () => {
    const taskResult = await createIngestionTask({ dataset_id: datasetId, options: options.value })
    return {
      id: taskResult.task_id,
      name: 'JD 清洗与去重',
      status: taskResult.status,
      progress: taskResult.status === 'success' ? 100 : 8,
      result: taskResult.result ?? (
        taskResult.report_id ? { report_id: taskResult.report_id, dataset_id: taskResult.dataset_id } : undefined
      ),
      created_at: taskResult.created_at,
    }
  }))
}

watch(currentTask, task => {
  if (!task) return
  active.value = task.status === 'success' ? 3 : 2
  if (task.status === 'success' && task.result?.report_id !== report.value?.report_id) {
    void loadReport(task.result?.report_id)
  }
}, { immediate: true })

async function loadReport(reportId?: string) {
  reportStatus.value = 'loading'
  reportError.value = ''
  try {
    if (!reportId) {
      throw new Error('清洗报告 ID 不存在，请确认任务是否完成')
    }
    report.value = await getCleaningReport(reportId)
    reportStatus.value = report.value ? 'success' : 'empty'
    active.value = 3
  } catch (error) {
    reportStatus.value = 'error'
    reportError.value = error instanceof Error ? error.message : '清洗报告加载失败'
  }
}

async function loadInsight(reportId: string, options: { refresh?: boolean } = {}) {
  insightRequestId += 1
  const requestToken = insightRequestId
  insightAbort?.abort()
  const abort = new AbortController()
  insightAbort = abort

  if (!options.refresh) {
    insightStatus.value = 'loading'
  }
  insightError.value = ''
  insightLoading.value = true
  try {
    const next = await getCleaningReportInsight(reportId, {
      refresh: options.refresh,
      signal: abort.signal,
    })
    if (requestToken !== insightRequestId) return
    insight.value = next
    insightStatus.value = 'success'
  } catch (error) {
    if (requestToken !== insightRequestId) return
    if (abort.signal.aborted) return
    insightStatus.value = 'error'
    insightError.value = error instanceof Error ? error.message : 'LLM 报告解读加载失败'
  } finally {
    if (requestToken === insightRequestId) {
      insightLoading.value = false
    }
  }
}

async function refreshInsight() {
  const reportId = report.value?.report_id
  if (!reportId) return
  await loadInsight(reportId, { refresh: true })
}

watch(
  () => report.value?.report_id,
  (next, prev) => {
    if (next && next !== prev) {
      void loadInsight(next)
    }
  },
)

async function cancelCurrentTask() {
  if (!currentTask.value) return
  const updated = await cancelTask(currentTask.value.id)
  background.track('upload', updated)
}

async function retryCurrentTask() {
  if (!currentTask.value) return
  await submitTask('upload', () => retryTask(currentTask.value!.id))
}

onBeforeUnmount(() => {
  window.clearInterval(clockTimer)
  releasePreviewUrl()
  insightAbort?.abort()
})
</script>

<template>
  <div class="page-grid">
    <section class="panel workspace-intro">
      <el-steps :active="active" finish-status="success">
        <el-step title="数据源" />
        <el-step title="预览校验" />
        <el-step title="清洗任务" />
        <el-step title="报告审计" />
      </el-steps>
    </section>

    <div class="page-grid grid-2 ingestion-workspace">
      <section class="panel ingestion-panel">
        <div class="ingestion-panel-header">
          <div>
            <h2 class="panel-title">数据接入</h2>
            <p class="muted">上传文件或粘贴 JD 文本，统一进入清洗、标准化和图谱写入流程。</p>
          </div>
          <el-tag effect="light">最大 30MB</el-tag>
        </div>
        <el-upload
          ref="uploadRef"
          class="upload-drop"
          drag
          action="#"
          accept=".json,.csv,.txt,.md,.xlsx,.xls,.pdf,.docx,.doc,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff"
          :auto-upload="false"
          :limit="1"
          :show-file-list="false"
          data-testid="upload-zone"
          @change="handleFileChange"
          @exceed="handleFileExceed"
        >
          <div v-if="selectedFile" class="selected-file-preview" data-testid="selected-file-preview">
            <img
              v-if="isSelectedImage && previewUrl"
              :src="previewUrl"
              :alt="`${selectedFile.name} 缩略图`"
              class="image-thumbnail"
              data-testid="image-thumbnail"
            >
            <div
              v-else
              class="file-type-icon"
              :class="fileTypeClass"
              data-testid="document-type-icon"
            >
              <el-icon><Document /></el-icon>
              <span>{{ fileTypeLabel }}</span>
            </div>
            <div class="selected-file-meta">
              <strong>{{ selectedFile.name }}</strong>
              <span>{{ fileTypeLabel }} · {{ selectedFileSize }}</span>
              <small>点击或拖入另一个文件可替换</small>
            </div>
            <el-button
              class="remove-file-button"
              circle
              plain
              aria-label="移除所选文件"
              data-testid="remove-selected-file"
              @click.stop="clearSelectedFile"
            >
              <el-icon><Close /></el-icon>
            </el-button>
          </div>
          <template v-else>
            <el-icon class="el-icon--upload">
              <UploadFilled />
            </el-icon>
            <div class="el-upload__text">拖拽 JSON、CSV、Excel、PDF、Word 或岗位截图到这里</div>
          </template>
          <template #tip>
            <div class="muted">
              PDF、DOCX 优先提取原文并在必要时 OCR；PNG、JPG、WEBP 等图片直接 OCR，最大 30MB。
            </div>
          </template>
        </el-upload>

        <el-alert
          v-if="upload.state.errorText"
          :title="upload.state.errorText"
          type="error"
          show-icon
          :closable="false"
          data-testid="upload-error"
        />

        <el-input
          v-model="textInput"
          class="text-input"
          type="textarea"
          :rows="6"
          placeholder="也可以粘贴 JD 文本或 JSON 数据"
          data-testid="ingestion-text-input"
        />

        <div class="ingestion-options">
          <span class="section-label">处理选项</span>
          <div class="option-grid">
            <el-checkbox v-model="options.deduplicate">清洗去重</el-checkbox>
            <el-checkbox v-model="options.filter_soft_skills">过滤软性描述</el-checkbox>
            <el-checkbox v-model="options.normalize_skills">技能标准化</el-checkbox>
            <el-checkbox v-model="options.discover_emerging_roles">发现新岗位</el-checkbox>
            <el-checkbox v-model="options.write_graph">写入图谱</el-checkbox>
          </div>
        </div>

        <div class="storage-policy" data-testid="ingestion-storage-policy">
          <div>
            <strong>治理结果入库</strong>
            <span>
              {{ options.persist_to_db
                ? '治理完成后写入 PostgreSQL，同时保留 Data 任务文件。'
                : '只保留 Data 任务文件，不写入 PostgreSQL。' }}
            </span>
          </div>
          <el-switch
            v-model="options.persist_to_db"
            active-text="处理后入库"
            inactive-text="只保留文件"
            data-testid="ingestion-persist-to-db"
          />
        </div>

        <div class="toolbar">
          <el-button
            type="primary"
            :loading="upload.state.uploading"
            :disabled="!canUpload"
            data-testid="upload-dataset"
            @click="uploadSelectedDataset"
          >
            上传数据集
          </el-button>
          <el-button
            :disabled="!upload.state.uploading"
            data-testid="cancel-upload"
            @click="upload.cancel"
          >
            取消上传
          </el-button>
          <el-button
            :disabled="!upload.state.errorText"
            data-testid="retry-upload"
            @click="upload.retry"
          >
            重试上传
          </el-button>
        </div>

        <el-progress
          v-if="upload.state.uploading || upload.state.progress > 0"
          :percentage="upload.state.progress"
          data-testid="upload-progress"
        />
      </section>

      <section class="panel progress-panel">
        <div class="ingestion-panel-header">
          <div>
            <h2 class="panel-title">任务进度</h2>
            <p class="muted">实时查看数据接入后的治理状态。</p>
          </div>
          <el-tag :type="currentTask ? 'success' : 'info'" effect="light">
            {{ currentTask ? taskStatusLabel : '等待任务' }}
          </el-tag>
        </div>
        <DataState :status="status" :error-text="errorText">
          <div class="task-status-card">
            <div class="task-progress-summary">
              <el-progress type="dashboard" :percentage="taskProgress" :width="104" data-testid="ingestion-progress" />
              <div class="task-stage" aria-live="polite">
                <span class="task-stage-label">当前阶段</span>
                <strong data-testid="ingestion-task-stage">{{ taskStageLabel }}</strong>
                <span v-if="currentTask" class="task-elapsed">已用时 {{ taskElapsed }}</span>
              </div>
            </div>

            <el-alert
              v-if="pollWarning"
              :title="pollWarning"
              type="warning"
              show-icon
              :closable="false"
              data-testid="ingestion-poll-warning"
            />

            <div v-if="taskActivityMessage" class="task-live-message" data-testid="ingestion-live-message">
              <span class="live-dot" />
              <span>{{ taskActivityMessage }}</span>
            </div>

            <div class="task-kpi-row">
              <div class="task-kpi">
                <span>已处理 JD</span>
                <strong>{{ taskProcessedJds }} <em>条</em></strong>
              </div>
              <div class="task-kpi">
                <span>处理速率</span>
                <strong>{{ taskThroughput }} <em>条 / 分</em></strong>
              </div>
              <div class="task-kpi">
                <span>有效率</span>
                <strong>{{ report ? taskSuccessRate + ' %' : '—' }}</strong>
              </div>
            </div>

            <div class="task-detail-grid">
              <div>
                <span>数据集</span>
                <strong>{{ dataset?.filename ?? (textInput ? '文本输入' : '等待上传') }}</strong>
              </div>
              <div>
                <span>任务 ID</span>
                <strong>{{ currentTask?.id ?? '尚未创建' }}</strong>
              </div>
              <div>
                <span>状态</span>
                <strong>{{ taskStatusLabel }}</strong>
              </div>
              <div>
                <span>处理阶段</span>
                <strong>{{ taskStageLabel }}</strong>
              </div>
            </div>
          </div>

          <StorageReceiptCard
            v-if="currentTask?.result?.storage_receipt"
            :task-id="currentTask.id"
            :initial="currentTask.result.storage_receipt"
          />

          <div class="toolbar">
            <el-button
              type="primary"
              :disabled="!taskCanStart || Boolean(currentTask && taskIsActive(currentTask.status))"
              :loading="Boolean(background.submitting.upload)"
              data-testid="create-ingestion-task"
              @click="createTask"
            >
              创建清洗任务
            </el-button>
            <el-button
              :disabled="!currentTask || currentTask.status !== 'running'"
              data-testid="cancel-ingestion-task"
              @click="cancelCurrentTask"
            >
              取消任务
            </el-button>
            <el-button
              :disabled="!currentTask || currentTask.status === 'running'"
              data-testid="retry-ingestion-task"
              @click="retryCurrentTask"
            >
              重试任务
            </el-button>
          </div>
        </DataState>
      </section>
    </div>

    <DataState :status="reportStatus" :error-text="reportError" empty-text="等待清洗任务完成">
      <section class="panel report-panel" data-testid="cleaning-report">
        <div class="report-panel-header">
          <div>
            <h2 class="panel-title">清洗报告</h2>
            <p class="muted">查看每条数据如何被过滤、淘汰，最终留下的有效样本。</p>
          </div>
          <div v-if="reportHighlight" class="report-headline">
            <strong>{{ reportHighlight.valid }}</strong>
            <span>条有效 JD · 整体保留率 {{ reportHighlight.retention.toFixed(1) }}%</span>
          </div>
        </div>

        <div v-if="reportHighlight" class="report-kpi-row">
          <div class="report-kpi-card report-kpi-card--primary">
            <span>有效数据</span>
            <strong>{{ reportHighlight.valid }}<em>条</em></strong>
            <small>原始 {{ report?.raw_count }} 条中保留</small>
          </div>
          <div class="report-kpi-card">
            <span>整体保留率</span>
            <strong>{{ reportHighlight.retention.toFixed(1) }}<em>%</em></strong>
            <small>清洗去重后仍可入库</small>
          </div>
          <div class="report-kpi-card">
            <span>独立证据簇</span>
            <strong>{{ reportHighlight.clusters }}<em>个</em></strong>
            <small>用于后续图谱聚合</small>
          </div>
          <div class="report-kpi-card report-kpi-card--warning">
            <span>累计剔除</span>
            <strong>{{ reportHighlight.rejected }}<em>条</em></strong>
            <small>不再进入下游图谱</small>
          </div>
        </div>

        <section class="report-insight" data-testid="report-insight">
          <div class="report-insight-header">
            <div>
              <h3 class="report-section-title report-insight-title">
                <el-icon class="report-insight-icon"><MagicStick /></el-icon>
                AI 智能解读
                <el-tag
                  v-if="insight"
                  :type="insight.source === 'llm' ? 'success' : 'info'"
                  effect="light"
                  size="small"
                >
                  {{ insight.source === 'llm' ? '大模型生成' : '启发式回退' }}
                </el-tag>
                <el-tag v-if="insight" effect="plain" size="small" type="info">
                  置信度：{{ insightConfidenceLabel }}
                </el-tag>
              </h3>
              <p class="muted report-insight-subtitle">
                基于清洗统计调用 Spark X2 做大数据质量分析，附风险提示与可执行建议。
              </p>
            </div>
            <el-button
              :loading="insightLoading"
              :disabled="!report?.report_id || insightLoading"
              type="primary"
              plain
              data-testid="report-insight-refresh"
              @click="refreshInsight"
            >
              {{ insight ? '重新生成' : '生成解读' }}
            </el-button>
          </div>

          <div v-if="insightStatus === 'loading' && !insight" class="report-insight-loading">
            <el-skeleton :rows="4" animated />
            <span>正在让 Spark X2 解读这份清洗报告…</span>
          </div>

          <div v-else-if="insightStatus === 'error' && !insight" class="report-insight-error">
            <el-alert
              :title="insightError || 'AI 解读加载失败'"
              type="warning"
              show-icon
              :closable="false"
            />
            <el-button class="report-insight-retry" type="primary" plain @click="refreshInsight">
              重试
            </el-button>
          </div>

          <template v-else-if="insight">
            <div class="report-insight-headline">
              <div class="report-insight-headline-main">
                <strong>{{ insight.headline }}</strong>
                <span>{{ insight.summary }}</span>
              </div>
              <div
                class="report-insight-score"
                :data-score-band="insightScoreBand"
                data-testid="report-insight-score"
              >
                <span>质量分</span>
                <strong>{{ insight.quality_score }}</strong>
                <small>/ 100</small>
              </div>
            </div>

            <div
              v-if="insight.risk_signals?.length"
              class="report-insight-risks"
              data-testid="report-insight-risks"
            >
              <div
                v-for="(risk, idx) in insight.risk_signals"
                :key="`${risk.level}-${idx}`"
                class="report-insight-risk"
                :data-level="risk.level"
              >
                <el-tag
                  :type="risk.level === 'critical' ? 'danger' : risk.level === 'warning' ? 'warning' : 'info'"
                  effect="dark"
                  size="small"
                >
                  {{ risk.level === 'critical' ? '高危' : risk.level === 'warning' ? '警告' : '提示' }}
                </el-tag>
                <div>
                  <strong>{{ risk.title }}</strong>
                  <span>{{ risk.detail }}</span>
                </div>
              </div>
            </div>

            <div class="report-insight-grid">
              <div class="report-insight-card" data-testid="report-insight-observations">
                <h4>关键观察</h4>
                <ul>
                  <li v-for="(text, idx) in insight.observations" :key="`obs-${idx}`">{{ text }}</li>
                  <li v-if="!insight.observations?.length" class="report-insight-empty">暂无观察</li>
                </ul>
              </div>
              <div class="report-insight-card" data-testid="report-insight-recommendations">
                <h4>行动建议</h4>
                <ul>
                  <li v-for="(text, idx) in insight.recommendations" :key="`rec-${idx}`">{{ text }}</li>
                  <li v-if="!insight.recommendations?.length" class="report-insight-empty">暂无建议</li>
                </ul>
              </div>
            </div>

            <div class="report-insight-footnote">
              <span>
                {{ insight.source === 'llm' ? 'Spark X2 大模型生成' : '启发式规则生成（LLM 暂不可用）' }}
              </span>
              <span v-if="insight.generated_at">
                生成时间：{{ insightGeneratedAtLabel }}
              </span>
            </div>
          </template>
        </section>

        <h3 class="report-section-title">明细指标</h3>
        <div class="report-detail-grid">
          <MetricCard
            v-for="metric in reportMetrics"
            :key="metric.label"
            :metric="metric"
            class="report-detail-card"
          />
        </div>
      </section>
    </DataState>
  </div>
</template>

<style scoped>
.ingestion-workspace {
  grid-template-columns: minmax(520px, 1.08fr) minmax(420px, 0.92fr);
  align-items: start;
}

.ingestion-panel,
.progress-panel {
  min-width: 0;
}

.ingestion-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.ingestion-panel-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.ingestion-panel-header .panel-title {
  margin-bottom: 4px;
}

.ingestion-panel-header .muted {
  margin: 0;
  line-height: 1.6;
}

.upload-drop {
  width: 100%;
}

.upload-drop :deep(.el-upload) {
  width: 100%;
}

.upload-drop :deep(.el-upload-dragger) {
  width: 100%;
  min-height: 245px;
  display: grid;
  place-items: center;
  padding: 28px 30px;
  border-radius: 14px;
  background:
    radial-gradient(circle at 50% 20%, rgba(0, 108, 255, 0.06), transparent 32%),
    linear-gradient(180deg, #f8fbff 0%, #f3f7fd 100%);
}

.upload-drop :deep(.el-upload__tip) {
  margin-top: 8px;
}

.upload-drop :deep(.el-icon--upload) {
  margin-bottom: 12px;
  color: #8ea0b8;
}

.upload-drop :deep(.el-upload__text) {
  color: #40516a;
  font-size: 15px;
  line-height: 1.6;
}

.selected-file-preview {
  position: relative;
  width: min(100%, 680px);
  min-height: 175px;
  display: grid;
  grid-template-columns: 180px minmax(0, 1fr) 40px;
  align-items: center;
  gap: 22px;
  margin: 0 auto;
  padding: 20px;
  text-align: left;
}

.image-thumbnail {
  width: 180px;
  height: 150px;
  display: block;
  border: 1px solid #dfe7f2;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 24px rgb(27 70 130 / 10%);
  object-fit: contain;
}

.file-type-icon {
  position: relative;
  width: 144px;
  height: 156px;
  display: grid;
  place-items: center;
  border: 1px solid #dbe7f5;
  border-radius: 8px;
  color: #006cff;
  background: linear-gradient(145deg, #f7fbff, #edf5ff);
  box-shadow: 0 10px 24px rgb(27 70 130 / 8%);
}

.file-type-icon .el-icon {
  font-size: 76px;
}

.file-type-icon span {
  position: absolute;
  right: 10px;
  bottom: 10px;
  min-width: 48px;
  padding: 4px 7px;
  border-radius: 5px;
  color: #fff;
  background: #006cff;
  font-size: 12px;
  font-weight: 760;
  line-height: 1;
  text-align: center;
}

.file-type-icon.is-pdf {
  color: #d92d20;
  background: linear-gradient(145deg, #fffafa, #fff0ef);
}

.file-type-icon.is-pdf span { background: #d92d20; }
.file-type-icon.is-word { color: #175cd3; }
.file-type-icon.is-word span { background: #175cd3; }

.file-type-icon.is-sheet {
  color: #07883f;
  background: linear-gradient(145deg, #f7fff9, #eaf9ef);
}

.file-type-icon.is-sheet span { background: #07883f; }

.selected-file-meta {
  min-width: 0;
  display: grid;
  gap: 8px;
}

.selected-file-meta strong {
  overflow: hidden;
  color: #172b4d;
  font-size: 17px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.selected-file-meta span,
.selected-file-meta small {
  color: #667085;
}

.remove-file-button {
  align-self: start;
}

.task-progress-summary {
  display: flex;
  align-items: center;
  gap: 24px;
}

.task-stage {
  min-width: 0;
  display: grid;
  gap: 7px;
}

.task-stage-label,
.task-elapsed {
  color: #667085;
  font-size: 13px;
}

.task-stage strong {
  color: #172b4d;
  font-size: 18px;
}

.task-live-message {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin: 12px 0;
  padding: 11px 13px;
  border: 1px solid #dbe8fa;
  border-radius: 7px;
  color: #36506f;
  background: #f7faff;
  font-size: 13px;
  line-height: 1.55;
}

.live-dot {
  flex: 0 0 auto;
  width: 8px;
  height: 8px;
  margin-top: 6px;
  border-radius: 50%;
  background: #16b364;
  box-shadow: 0 0 0 4px rgb(22 179 100 / 10%);
}

.text-input {
  margin: 0;
}

.text-input :deep(.el-textarea__inner) {
  min-height: 176px !important;
  border-radius: 12px;
  resize: vertical;
}

.ingestion-options {
  display: grid;
  gap: 9px;
  padding: 12px 14px;
  border: 1px solid #dbe7f7;
  border-radius: 12px;
  background: #fbfdff;
}

.section-label {
  color: var(--color-text-secondary);
  font-size: 12px;
  font-weight: 700;
}

.option-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.option-grid :deep(.el-checkbox) {
  height: 34px;
  display: flex;
  align-items: center;
  min-width: 0;
  margin-right: 0;
  padding: 0 10px;
  border: 1px solid #dbe7f7;
  border-radius: 9px;
  background: #fff;
}

.option-grid :deep(.el-checkbox__label) {
  overflow: hidden;
  color: #175cd3;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.storage-policy {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 14px;
  border: 1px solid #dbe7f7;
  border-radius: 12px;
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

.storage-policy :deep(.el-switch) {
  flex: 0 0 auto;
  min-width: 148px;
  justify-content: flex-end;
}

.task-status-card {
  display: grid;
  gap: 14px;
  padding: 18px;
  border: 1px solid #dbe7f7;
  border-radius: 14px;
  background:
    radial-gradient(circle at 8% 4%, rgba(0, 108, 255, 0.09), transparent 32%),
    linear-gradient(135deg, #fbfdff, #f6f9ff);
}

.task-detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.task-detail-grid > div {
  min-width: 0;
  display: grid;
  gap: 5px;
  padding: 11px 12px;
  border: 1px solid rgba(126, 144, 171, 0.16);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.78);
}

.task-detail-grid span {
  color: var(--color-text-secondary);
  font-size: 12px;
}

.task-detail-grid strong {
  overflow: hidden;
  color: #172b4d;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-kpi-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.task-kpi {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid rgba(126, 144, 171, 0.16);
  border-radius: 10px;
  background: linear-gradient(135deg, rgba(0, 108, 255, 0.05), rgba(0, 108, 255, 0.01));
}

.task-kpi span {
  color: var(--color-text-secondary);
  font-size: 12px;
}

.task-kpi strong {
  color: #172b4d;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.01em;
}

.task-kpi em {
  color: #667085;
  font-style: normal;
  font-size: 12px;
  font-weight: 500;
  margin-left: 4px;
}

.report-panel {
  display: grid;
  gap: 18px;
}

.report-panel-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.report-panel-header .muted {
  margin: 4px 0 0;
}

.report-headline {
  display: grid;
  justify-items: end;
  gap: 2px;
  padding: 10px 14px;
  border: 1px solid rgba(0, 108, 255, 0.16);
  border-radius: 12px;
  background: linear-gradient(135deg, #f3f8ff, #eaf2ff);
}

.report-headline strong {
  color: #006cff;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.1;
}

.report-headline span {
  color: #536781;
  font-size: 12px;
}

.report-kpi-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.report-kpi-card {
  display: grid;
  gap: 6px;
  padding: 16px 18px;
  border: 1px solid #dbe7f7;
  border-radius: 14px;
  background: linear-gradient(135deg, #fbfdff, #f4f8ff);
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}

.report-kpi-card:hover {
  transform: translateY(-1px);
  box-shadow: 0 10px 24px rgb(27 70 130 / 10%);
}

.report-kpi-card span {
  color: var(--color-text-secondary);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.report-kpi-card strong {
  color: #172b4d;
  font-size: 28px;
  font-weight: 700;
  line-height: 1.05;
  letter-spacing: -0.01em;
}

.report-kpi-card em {
  color: #667085;
  font-style: normal;
  font-size: 13px;
  font-weight: 500;
  margin-left: 4px;
}

.report-kpi-card small {
  color: #667085;
  font-size: 12px;
  line-height: 1.4;
}

.report-kpi-card--primary {
  background: linear-gradient(135deg, #f0f7ff, #e2efff);
  border-color: #b6d4ff;
}

.report-kpi-card--primary strong {
  color: #006cff;
}

.report-kpi-card--warning {
  background: linear-gradient(135deg, #fff7ed, #feeee5);
  border-color: #fed7aa;
}

.report-kpi-card--warning strong {
  color: #b54708;
}

.report-section-title {
  margin: 4px 0 -4px;
  color: var(--color-text-secondary);
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.report-insight {
  display: grid;
  gap: 14px;
  padding: 18px 20px;
  border: 1px solid rgba(0, 108, 255, 0.14);
  border-radius: 14px;
  background: linear-gradient(135deg, #f5f8ff 0%, #eef3ff 100%);
}

.report-insight-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.report-insight-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: #173867;
  font-size: 16px;
}

.report-insight-icon {
  color: #006cff;
  font-size: 18px;
}

.report-insight-subtitle {
  margin: 6px 0 0;
  max-width: 640px;
}

.report-insight-loading {
  display: grid;
  gap: 10px;
  padding: 12px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.78);
  color: var(--color-text-secondary);
  font-size: 13px;
}

.report-insight-error {
  display: grid;
  gap: 10px;
}

.report-insight-retry {
  justify-self: start;
}

.report-insight-headline {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 16px;
  padding: 14px 16px;
  border: 1px solid rgba(255, 255, 255, 0.6);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.9);
  box-shadow: 0 6px 18px rgba(15, 35, 80, 0.06);
}

.report-insight-headline-main {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.report-insight-headline-main strong {
  color: #173867;
  font-size: 16px;
  font-weight: 700;
}

.report-insight-headline-main span {
  color: #475467;
  font-size: 13px;
  line-height: 1.7;
}

.report-insight-score {
  display: grid;
  justify-items: center;
  gap: 2px;
  min-width: 110px;
  padding: 12px 14px;
  border-radius: 12px;
  background: linear-gradient(135deg, #f0f4ff, #e3ebff);
}

.report-insight-score span {
  color: #475467;
  font-size: 12px;
  letter-spacing: 0.06em;
}

.report-insight-score strong {
  color: #006cff;
  font-size: 36px;
  font-weight: 700;
  line-height: 1;
}

.report-insight-score small {
  color: #6b7a99;
  font-size: 11px;
}

.report-insight-score[data-score-band='excellent'] strong { color: #067647; }
.report-insight-score[data-score-band='good'] strong { color: #006cff; }
.report-insight-score[data-score-band='fair'] strong { color: #f79009; }
.report-insight-score[data-score-band='poor'] strong { color: #d92d20; }

.report-insight-risks {
  display: grid;
  gap: 10px;
}

.report-insight-risk {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 12px;
  align-items: start;
  padding: 12px 14px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid transparent;
}

.report-insight-risk[data-level='critical'] {
  border-color: rgba(217, 45, 32, 0.18);
  background: rgba(254, 243, 242, 0.96);
}

.report-insight-risk[data-level='warning'] {
  border-color: rgba(247, 144, 9, 0.22);
  background: rgba(255, 248, 235, 0.96);
}

.report-insight-risk[data-level='info'] {
  border-color: rgba(0, 108, 255, 0.14);
  background: rgba(239, 246, 255, 0.96);
}

.report-insight-risk strong {
  display: block;
  color: #173867;
  font-size: 13px;
  font-weight: 700;
  margin-bottom: 4px;
}

.report-insight-risk span {
  color: #475467;
  font-size: 13px;
  line-height: 1.7;
}

.report-insight-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.report-insight-card {
  display: grid;
  gap: 8px;
  padding: 14px 16px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid rgba(0, 108, 255, 0.1);
}

.report-insight-card h4 {
  margin: 0;
  color: #173867;
  font-size: 14px;
  font-weight: 700;
}

.report-insight-card ul {
  margin: 0;
  padding-left: 18px;
  display: grid;
  gap: 6px;
  color: #344054;
  font-size: 13px;
  line-height: 1.7;
}

.report-insight-empty {
  color: #98a2b3;
  font-style: italic;
}

.report-insight-footnote {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  color: #6b7a99;
  font-size: 12px;
}

@media (max-width: 1280px) {
  .report-insight-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .report-insight-headline {
    grid-template-columns: minmax(0, 1fr);
  }
  .report-insight-score {
    justify-self: start;
  }
}

.report-detail-grid {
  display: grid;
  grid-template-columns: repeat(9, minmax(0, 1fr));
  gap: 8px;
}

.report-detail-card {
  border: 1px solid #e3eaf5;
  border-radius: 10px;
  background: #fbfdff;
}

@media (max-width: 1280px) {
  .report-kpi-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .report-detail-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin: 0;
}

.progress-panel .toolbar {
  margin-top: 14px;
  justify-content: space-between;
}

.ingestion-panel > .toolbar {
  align-items: center;
  padding-top: 2px;
}

@media (max-width: 720px) {
  .ingestion-workspace {
    grid-template-columns: minmax(0, 1fr);
  }

  .ingestion-panel-header,
  .storage-policy {
    display: grid;
  }

  .selected-file-preview {
    grid-template-columns: 96px minmax(0, 1fr) 36px;
    gap: 12px;
    padding: 12px;
  }

  .image-thumbnail,
  .file-type-icon {
    width: 96px;
    height: 96px;
  }

  .file-type-icon .el-icon { font-size: 48px; }
  .task-progress-summary { align-items: flex-start; }

  .option-grid,
  .task-detail-grid,
  .task-kpi-row,
  .report-kpi-row,
  .report-detail-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
