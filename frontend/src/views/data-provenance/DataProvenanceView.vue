<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useMock } from '@/api/client'
import { getProvenanceBatch, getProvenanceExecution, listProvenanceBatches } from '@/api/dataProvenance'
import DataState from '@/components/DataState.vue'
import StorageReceiptCard from '@/components/StorageReceiptCard.vue'
import type { AsyncStatus } from '@/types/api'
import type { ProvenanceBatch, ProvenanceDetail, ProvenanceExecution, ProvenanceRecord, StorageReceipt } from '@/types/dataProvenance'
import { copy, overviewCopy, provenanceTitle } from './copy'
import ProvenanceCharts from './ProvenanceCharts.vue'

const props = defineProps<{ requestedBatchId?: string }>()
const batches = shallowRef<ProvenanceBatch[]>([])
const batchId = ref('')
const detail = shallowRef<ProvenanceDetail>()
const listStatus = ref<AsyncStatus>('loading')
const detailStatus = ref<AsyncStatus>('loading')
const source = ref('')
const cleaningStatus = ref('')
const keyword = ref('')
const page = ref(1)
const pageSize = 10
const selected = shallowRef<ProvenanceRecord>()
const drawerOpen = ref(false)
const workspace = ref<HTMLElement>()
const tab = ref<keyof typeof copy.tabs>('records')
const issue = ref('')
const freshness = ref('')
const stored = ref('')
const dateFrom = ref('')
const dateTo = ref('')
const receipt = shallowRef<StorageReceipt>()
const execution = shallowRef<ProvenanceExecution>()
const executionStatus = ref<AsyncStatus>('idle')
const retryExecution = ref(0)
let listRequest: AbortController | undefined
let detailRequest: AbortController | undefined

async function loadBatches() {
  listRequest?.abort()
  detailRequest?.abort()
  const request = new AbortController()
  listRequest = request
  listStatus.value = 'loading'
  try {
    const result = await listProvenanceBatches(request.signal)
    if (request.signal.aborted) return
    batches.value = result
    const nextId = batchId.value || props.requestedBatchId || batches.value[0]?.task_id || ''
    listStatus.value = nextId ? 'success' : 'empty'
    if (nextId && nextId === batchId.value) void loadDetail(nextId)
    else batchId.value = nextId
  } catch {
    if (!request.signal.aborted) listStatus.value = 'error'
  }
}

async function loadDetail(id = batchId.value) {
  detailRequest?.abort()
  if (!id) return
  const request = new AbortController()
  detailRequest = request
  detail.value = undefined
  receipt.value = undefined
  execution.value = undefined
  drawerOpen.value = false
  detailStatus.value = 'loading'
  try {
    const result = await getProvenanceBatch(id, request.signal)
    if (request.signal.aborted) return
    detail.value = result
    page.value = 1
    detailStatus.value = 'success'
  } catch {
    if (!request.signal.aborted) detailStatus.value = 'error'
  }
}

function clearFilters() {
  source.value = ''
  cleaningStatus.value = ''
  keyword.value = ''
  issue.value = ''
  freshness.value = ''
  stored.value = ''
  dateFrom.value = ''
  dateTo.value = ''
  page.value = 1
}

watch(batchId, (id) => {
  clearFilters()
  void loadDetail(id)
})
watch(() => props.requestedBatchId, (requested) => {
  if (requested && listStatus.value === 'success') batchId.value = requested
})
watch([source, cleaningStatus, keyword, issue, freshness, stored, dateFrom, dateTo], () => { page.value = 1 })
watch([tab, detail, retryExecution], async ([active, batch], _previous, onCleanup) => {
  if (active !== 'flow' || !batch || execution.value) return
  const request = new AbortController()
  onCleanup(() => request.abort())
  executionStatus.value = 'loading'
  try {
    const result = await getProvenanceExecution(batch.task_id, request.signal)
    if (request.signal.aborted) return
    execution.value = result
    executionStatus.value = 'success'
  } catch {
    if (!request.signal.aborted) executionStatus.value = 'error'
  }
})
onMounted(loadBatches)
onUnmounted(() => {
  listRequest?.abort()
  detailRequest?.abort()
})

const number = new Intl.NumberFormat('zh-CN')
const dateTime = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Shanghai',
})
const formatDate = (value: string | null) => {
  if (!value) return copy.missing
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? value : dateTime.format(parsed)
}
const formatCount = (value?: number | null) => value == null ? copy.missing : number.format(value)
const formatRate = (value: number | null) => value === null ? copy.missing : `${(value * 100).toFixed(1)}%`
const statusLabel = (status: string | null) => status ? copy.statuses[status] ?? status : copy.missing
const relationLabel = (relation: string | null) => relation ? copy.relations[relation] ?? statusLabel(relation) : copy.missing
const detectionLabel = (stage: string | null) => {
  if (stage === 'batch' || stage === 'database_incremental') return copy.stages[stage][0]
  return stage || copy.missing
}
const duplicateCount = (batch: ProvenanceBatch) => batch.exact_duplicate_count + batch.near_duplicate_count
const rate = (batch: Pick<ProvenanceBatch, 'raw_count'>, value: number) => batch.raw_count > 0 ? value / batch.raw_count : null
const validRate = (batch: Pick<ProvenanceBatch, 'raw_count' | 'valid_count'>) => rate(batch, batch.valid_count)
const summary = computed(() => {
  const batch = detail.value
  if (!batch) return []
  return [
    { key: 'valid_count', label: copy.valid, value: formatCount(batch.valid_count) },
    { key: 'excluded_count', label: copy.excluded, value: formatCount(batch.raw_count - batch.valid_count) },
    { key: 'valid_rate', label: copy.validShare, value: formatRate(validRate(batch)) },
  ]
})
const funnel = computed(() => {
  const batch = detail.value
  if (!batch) return []
  return [
    { key: 'raw_record_count', label: copy.raw, value: batch.acquisition?.raw_record_count ?? null },
    { key: 'raw_count', label: copy.normalized, value: batch.raw_count },
    { key: 'valid_count', label: copy.valid, value: batch.valid_count },
  ]
})
const funnelMaximum = computed(() => Math.max(1, ...funnel.value.map((step) => step.value ?? 0)))
const risks = computed(() => {
  const batch = detail.value
  return batch ? [
    { key: 'duplicate', label: copy.duplicateRows, count: duplicateCount(batch) },
    { key: 'expired', label: copy.metrics.expired_count, count: batch.expired_count },
    { key: 'invalid', label: copy.metrics.invalid_format_count, count: batch.invalid_format_count },
  ] : []
})
const issueLabels = {
  excluded: copy.excluded, duplicate: copy.duplicateRows, history: copy.historyDuplicates, expired: copy.metrics.expired_count,
  invalid: copy.metrics.invalid_format_count, text: copy.textRisk,
}
const rankedSources = computed(() => [...(detail.value?.source_stats ?? [])]
  .sort((a, b) => b.raw_count - a.raw_count || a.source_name.localeCompare(b.source_name, 'zh-CN')))
const statuses = computed(() => [...new Set((detail.value?.records ?? []).flatMap((row) => row.cleaning_status ? [row.cleaning_status] : []))])
const freshnessStatuses = computed(() => [...new Set((detail.value?.records ?? []).map((row) => row.freshness_status ?? 'unrecorded'))])
const matchedIds = computed(() => receipt.value?.matched_record_ids ? new Set(receipt.value.matched_record_ids) : null)
const isDuplicate = (row: ProvenanceRecord) => row.cleaning_status === 'exact_duplicate' || row.cleaning_status === 'near_duplicate'
const storageState = (row: ProvenanceRecord) => {
  if (receipt.value?.status === 'file_only') return 'file_only'
  if (!matchedIds.value) return 'unknown'
  return matchedIds.value.has(row.record_id) ? 'stored' : 'missing'
}
const invalidDates = computed(() => Boolean(dateFrom.value && dateTo.value && dateFrom.value > dateTo.value))
const duplicateRelations = computed(() => new Map(detail.value?.duplicate_groups.map((group) => [group.group_id, group])))
const isHistoricalDuplicate = (row: ProvenanceRecord) => Boolean(
  isDuplicate(row) && row.duplicate_group_id
  && duplicateRelations.value.get(row.duplicate_group_id)?.detection_stage === 'database_incremental',
)
const filteredRecords = computed(() => {
  if (invalidDates.value) return []
  const query = keyword.value.trim().toLowerCase()
  const first = dateFrom.value ? Date.parse(`${dateFrom.value}T00:00:00+08:00`) : null
  const last = dateTo.value ? Date.parse(`${dateTo.value}T00:00:00+08:00`) + 86_400_000 : null
  return (detail.value?.records ?? []).filter((row) => {
    if (first !== null || last !== null) {
      const at = Date.parse(row.crawled_at ?? '')
      if (!Number.isFinite(at) || (first !== null && at < first) || (last !== null && at >= last)) return false
    }
    return (!source.value || (row.source_name || 'unknown') === source.value)
      && (!cleaningStatus.value || row.cleaning_status === cleaningStatus.value)
      && (!freshness.value || (row.freshness_status ?? 'unrecorded') === freshness.value)
      && (!stored.value || storageState(row) === stored.value)
      && (issue.value !== 'excluded' || Boolean(row.cleaning_status && row.cleaning_status !== 'valid'))
      && (issue.value !== 'duplicate' || isDuplicate(row))
      && (issue.value !== 'history' || isHistoricalDuplicate(row))
      && (issue.value !== 'expired' || row.freshness_status === 'expired')
      && (issue.value !== 'invalid' || row.cleaning_status === 'invalid_format')
      && (issue.value !== 'text' || Boolean(row.abnormal_text_reasons?.length))
      && (!query || [row.job_title, row.normalized_title, row.company_name, row.record_id]
        .some((field) => field?.toLowerCase().includes(query)))
  })
})
function rowRisks(row: ProvenanceRecord) {
  const result: string[] = []
  const group = row.duplicate_group_id ? duplicateRelations.value.get(row.duplicate_group_id) : undefined
  if (isDuplicate(row)) {
    const reason = group?.reason_code ? copy.duplicateReasons[group.reason_code] : undefined
    result.push(group?.relation_type === 'CROSS_SOURCE_REPOST' ? copy.relations.CROSS_SOURCE_REPOST : reason || copy.duplicateReasonUnknown)
  }
  if (row.freshness_status && !['fresh', 'unrecorded'].includes(row.freshness_status)) result.push(statusLabel(row.freshness_status))
  if (row.abnormal_text_reasons?.length) result.push(copy.textRisk)
  return result
}
const rows = computed(() => filteredRecords.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const relatedGroups = computed(() => {
  const row = selected.value
  if (!row) return []
  return detail.value?.duplicate_groups.filter((group) =>
    group.group_id === row.duplicate_group_id || group.record_ids?.includes(row.record_id),
  ) ?? []
})
const originalUrl = computed(() => {
  if (!selected.value?.source_url) return ''
  try {
    const url = new URL(selected.value.source_url)
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : ''
  } catch {
    return ''
  }
})
const recordFields = computed(() => {
  const row = selected.value
  if (!row) return []
  return [
    [copy.recordId, row.record_id],
    [copy.originalTitle, row.job_title],
    [copy.company, row.company_name],
    [copy.source, row.source_name],
    [copy.published, formatDate(row.published_at)],
    [copy.crawled, formatDate(row.crawled_at)],
    [copy.updated, formatDate(row.updated_at)],
    [copy.cleaning, statusLabel(row.cleaning_status)],
    [copy.compliance, statusLabel(row.compliance_status)],
    [copy.expertReview, copy.reviewUnknown],
    [copy.quality, row.quality_score?.toFixed(2)],
    [copy.textIssues, row.abnormal_text_reasons?.join('、')],
    [copy.noise, row.soft_noise_count],
    [copy.discard, row.discard_reason],
    [copy.freshness, statusLabel(row.freshness_status)],
    [copy.reference, formatDate(row.reference_time)],
    [copy.referenceSource, row.reference_time_source && (copy.timeSources[row.reference_time_source] ?? row.reference_time_source)],
    [copy.weight, row.freshness_weight?.toFixed(2)],
    [copy.warnings, row.freshness_warnings?.map((warning) => copy.freshnessWarnings[warning] ?? warning).join('、')],
    [copy.version, [row.history_version_number, row.is_latest_version === null ? null : row.is_latest_version ? copy.latest : copy.historical].filter(Boolean).join(' · ')],
    [copy.previous, row.previous_record_id],
  ]
})

async function openRecords() {
  tab.value = 'records'
  await nextTick()
  workspace.value?.focus()
}
function filterBySource(name: string) {
  clearFilters()
  source.value = name
  void openRecords()
}
function filterIssue(reason: string) {
  clearFilters()
  issue.value = reason
  void openRecords()
}
function selectLatest() {
  const latest = batches.value[0]?.task_id
  if (!latest) return
  tab.value = 'records'
  clearFilters()
  if (batchId.value !== latest) batchId.value = latest
  else void loadDetail(latest)
}
function setReceipt(value: StorageReceipt) {
  if (value.task_id === detail.value?.task_id) receipt.value = value
}
async function exportReport() {
  const batch = detail.value
  if (!batch) return
  try {
    await ElMessageBox.confirm(copy.exportPrompt, copy.export, {
      confirmButtonText: copy.exportConfirm, cancelButtonText: copy.cancel,
    })
  } catch {
    return
  }
  const csv = [
    [copy.archive, batch.task_id], [copy.report, batch.report_id], [copy.current, formatDate(batch.created_at)],
    ...funnel.value.map((item) => [item.label, item.value ?? '']),
    [copy.excluded, batch.raw_count - batch.valid_count],
    [copy.validShare, formatRate(validRate(batch))], [copy.scope, ''],
    [copy.duplicateRows, duplicateCount(batch)], [copy.metrics.expired_count, batch.expired_count],
    [copy.risksOverlap, ''], [copy.metrics.invalid_format_count, batch.invalid_format_count],
  ].map((row) => row.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `jobgraph-${batch.task_id}.csv`
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function openEvidence(row: ProvenanceRecord) {
  selected.value = row
  drawerOpen.value = true
}
</script>

<template>
  <div
    class="provenance"
    data-testid="data-provenance"
  >
    <header class="panel hero">
      <div class="hero-heading">
        <div>
          <p class="eyebrow">
            {{ copy.kicker }}
          </p>
          <h1>{{ provenanceTitle }}</h1>
        </div>
        <div class="actions">
          <el-tag
            v-if="useMock"
            type="warning"
          >
            {{ copy.sample }}
          </el-tag>
          <RouterLink
            class="el-button"
            :to="{ name: 'dataCenter' }"
            data-testid="provenance-back-to-overview"
          >
            {{ overviewCopy.back }}
          </RouterLink>
        </div>
      </div>
      <div class="actions">
        <label for="provenance-batch">{{ copy.archive }}</label>
        <select
          id="provenance-batch"
          v-model="batchId"
          :disabled="listStatus !== 'success'"
          data-testid="provenance-batch"
        >
          <option
            value=""
            disabled
          >
            {{ copy.pickBatch }}
          </option>
          <option
            v-for="(batch, index) in batches"
            :key="batch.task_id"
            :value="batch.task_id"
          >
            {{ formatDate(batch.created_at) }} · {{ copy.kinds[batch.kind] }}{{ index === 0 ? ` · ${copy.latestBatchTag}` : '' }}
          </option>
        </select>
        <el-button
          type="primary"
          :disabled="listStatus !== 'success'"
          data-testid="provenance-latest"
          @click="selectLatest"
        >
          {{ copy.latestBatch }}
        </el-button>
        <el-button
          :disabled="listStatus === 'loading'"
          data-testid="provenance-refresh"
          @click="loadBatches"
        >
          {{ copy.refresh }}
        </el-button>
      </div>
    </header>

    <DataState
      :status="listStatus"
      :empty-text="copy.empty"
      :error-text="copy.listError"
      retryable
      @retry="loadBatches"
    >
      <DataState
        :status="detailStatus"
        :error-text="copy.detailError"
        retryable
        @retry="loadDetail()"
      >
        <template v-if="detail">
          <section
            class="panel summary-panel"
            data-testid="provenance-overview"
          >
            <div class="summary-layout">
              <dl class="metrics">
                <div
                  v-for="metric in summary"
                  :key="metric.key"
                  :data-testid="`provenance-metric-${metric.key}`"
                >
                  <dt>{{ metric.label }}</dt>
                  <dd>{{ metric.value }}</dd>
                </div>
              </dl>
              <div class="intake">
                <span>{{ copy.raw }} <strong data-testid="provenance-metric-raw_record_count">{{ formatCount(detail.acquisition?.raw_record_count) }}</strong></span>
                <span aria-hidden="true">→</span>
                <span>{{ copy.normalized }} <strong data-testid="provenance-metric-raw_count">{{ formatCount(detail.raw_count) }}</strong></span>
              </div>
            </div>
            <div class="attention">
              <h2>{{ copy.attention }}</h2>
              <div class="actions">
                <button
                  v-for="risk in risks"
                  :key="risk.key"
                  type="button"
                  class="risk-button"
                  :disabled="!risk.count || !detail.records_available"
                  :data-testid="`provenance-risk-${risk.key}`"
                  @click="filterIssue(risk.key)"
                >
                  {{ risk.label }} <strong>{{ formatCount(risk.count) }}</strong><span aria-hidden="true">→</span>
                </button>
                <button
                  type="button"
                  class="risk-button storage-button"
                  data-testid="provenance-toggle-receipt"
                  @click="tab = 'receipt'"
                >
                  {{ receipt ? copy.storageStatus[receipt.status] : copy.checkStorage }} <span aria-hidden="true">→</span>
                </button>
              </div>
            </div>
          </section>

          <section
            class="panel workspace"
            aria-labelledby="provenance-workspace"
          >
            <div class="workspace-heading">
              <h2
                id="provenance-workspace"
                ref="workspace"
                tabindex="-1"
              >
                {{ copy.workspace }}
              </h2>
              <div class="actions">
                <RouterLink
                  :to="{ name: 'ingestion' }"
                  data-testid="provenance-open-ingestion"
                >
                  {{ copy.ingestion }}
                </RouterLink>
                <button
                  type="button"
                  class="link-button"
                  data-testid="provenance-export"
                  @click="exportReport"
                >
                  {{ copy.export }}
                </button>
              </div>
            </div>
            <nav
              class="workspace-tabs"
              :aria-label="copy.workspace"
            >
              <button
                v-for="(label, key) in copy.tabs"
                :key="key"
                type="button"
                :aria-pressed="tab === key"
                :data-testid="`provenance-tab-${key}`"
                @click="tab = key"
              >
                {{ label }}
              </button>
            </nav>

            <section
              v-if="tab === 'records'"
              data-testid="provenance-records"
            >
              <DataState
                v-if="!detail.records_available"
                status="empty"
                :empty-text="copy.recordsMissing"
              />
              <template v-else>
                <div class="record-toolbar">
                  <div class="actions">
                    <label for="provenance-issue">{{ copy.issue }}</label>
                    <select
                      id="provenance-issue"
                      v-model="issue"
                      data-testid="provenance-issue-filter"
                    >
                      <option value="">
                        {{ copy.noFilter }}
                      </option>
                      <option
                        v-for="(label, key) in issueLabels"
                        :key="key"
                        :value="key"
                      >
                        {{ label }}
                      </option>
                    </select>
                    <input
                      v-model="keyword"
                      type="search"
                      :placeholder="copy.search"
                      :aria-label="copy.search"
                      data-testid="provenance-search"
                    >
                    <button
                      type="button"
                      class="link-button"
                      data-testid="provenance-clear-filters"
                      @click="clearFilters"
                    >
                      {{ copy.clearFilters }}
                    </button>
                  </div>
                  <div class="actions">
                    <select
                      v-model="source"
                      :aria-label="copy.source"
                      data-testid="provenance-source-select"
                    >
                      <option value="">
                        {{ copy.allSources }}
                      </option>
                      <option
                        v-for="item in rankedSources"
                        :key="item.source_name"
                        :value="item.source_name"
                      >
                        {{ item.source_name }}
                      </option>
                    </select>
                    <select
                      v-model="cleaningStatus"
                      :aria-label="copy.cleaning"
                      data-testid="provenance-status-select"
                    >
                      <option value="">
                        {{ copy.allStatuses }}
                      </option>
                      <option
                        v-for="status in statuses"
                        :key="status"
                        :value="status"
                      >
                        {{ statusLabel(status) }}
                      </option>
                    </select>
                    <select
                      v-model="freshness"
                      :aria-label="copy.freshness"
                      data-testid="provenance-freshness-filter"
                    >
                      <option value="">
                        {{ copy.freshness }}
                      </option>
                      <option
                        v-for="status in freshnessStatuses"
                        :key="status"
                        :value="status"
                      >
                        {{ statusLabel(status) }}
                      </option>
                    </select>
                    <select
                      v-model="stored"
                      :aria-label="copy.storage"
                      data-testid="provenance-storage-filter"
                    >
                      <option value="">
                        {{ copy.storage }}
                      </option>
                      <option
                        v-for="(label, key) in copy.storageFilter"
                        :key="key"
                        :value="key"
                      >
                        {{ label }}
                      </option>
                    </select>
                  </div>
                  <details>
                    <summary data-testid="provenance-date-filter">
                      {{ copy.crawled }}
                    </summary>
                    <div class="actions date-fields">
                      <label>{{ copy.dateFrom }} <input
                        v-model="dateFrom"
                        type="date"
                        data-testid="provenance-date-from"
                      ></label>
                      <label>{{ copy.dateTo }} <input
                        v-model="dateTo"
                        type="date"
                        data-testid="provenance-date-to"
                      ></label>
                    </div>
                    <p
                      v-if="invalidDates"
                      role="alert"
                    >
                      {{ copy.invalidDates }}
                    </p>
                  </details>
                  <span
                    class="muted"
                    aria-live="polite"
                    data-testid="provenance-filtered-count"
                  >{{ formatCount(filteredRecords.length) }} {{ copy.count }}</span>
                </div>
                <DataState
                  v-if="!rows.length"
                  status="empty"
                  :empty-text="copy.recordsEmpty"
                />
                <div
                  v-else
                  class="table-wrap"
                >
                  <table>
                    <thead><tr><th>{{ copy.title }}</th><th>{{ copy.source }}</th><th>{{ copy.cleaning }}</th><th>{{ copy.riskColumn }}</th><th>{{ copy.operation }}</th></tr></thead>
                    <tbody>
                      <tr
                        v-for="row in rows"
                        :key="row.record_id"
                        data-testid="provenance-record-row"
                      >
                        <td><strong>{{ row.normalized_title || row.job_title || copy.missing }}</strong><small>{{ row.company_name || copy.missing }}</small></td>
                        <td>{{ row.source_name || copy.missing }}</td>
                        <td>
                          <span
                            class="cleaning-chip"
                            :class="{ 'is-valid': row.cleaning_status === 'valid' }"
                          >
                            {{ statusLabel(row.cleaning_status) }}
                          </span>
                        </td>
                        <td>{{ rowRisks(row).join('、') || copy.noRisk }}</td>
                        <td>
                          <button
                            type="button"
                            class="link-button"
                            data-testid="provenance-open-record"
                            @click="openEvidence(row)"
                          >
                            {{ copy.detail }}
                          </button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <el-pagination
                  v-if="filteredRecords.length > pageSize"
                  v-model:current-page="page"
                  :page-size="pageSize"
                  :total="filteredRecords.length"
                  layout="prev, pager, next"
                  data-testid="provenance-pagination"
                />
              </template>
            </section>

            <section
              v-else-if="tab === 'sources'"
              data-testid="provenance-sources"
            >
              <ProvenanceCharts :sources="rankedSources" />
              <details
                v-if="rankedSources.length"
                class="secondary-details"
              >
                <summary data-testid="provenance-toggle-source-details">
                  {{ copy.sourceDetails }}
                </summary>
                <p class="muted">
                  {{ copy.sourceIntro }}
                </p>
                <div class="table-wrap source-table">
                  <table>
                    <thead><tr><th>{{ copy.source }}</th><th>{{ copy.entry }}</th><th>{{ copy.input }}</th><th>{{ copy.valid }}</th><th>{{ copy.rate }}</th><th>{{ copy.operation }}</th></tr></thead>
                    <tbody>
                      <tr
                        v-for="item in rankedSources"
                        :key="item.source_name"
                      >
                        <td><strong>{{ item.source_name }}</strong></td><td>{{ item.domains?.join('、') || copy.missing }}</td>
                        <td>{{ formatCount(item.raw_count) }}</td><td>{{ formatCount(item.valid_count) }}</td><td>{{ formatRate(item.valid_rate) }}</td>
                        <td>
                          <button
                            type="button"
                            class="link-button"
                            data-testid="provenance-filter-source"
                            :disabled="!detail.records_available"
                            @click="filterBySource(item.source_name)"
                          >
                            {{ copy.filterSource }}
                          </button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </details>
              <section
                v-if="detail.quality_signals"
                class="section-note"
              >
                <h3>{{ copy.qualitySignals }}</h3>
                <dl class="facts">
                  <div>
                    <dt>
                      <el-tooltip
                        :content="copy.completeFieldsNote"
                        :trigger="['hover', 'focus']"
                        :enterable="false"
                        :show-after="0"
                        :hide-after="0"
                        placement="top"
                      >
                        <span
                          class="field-definition"
                          tabindex="0"
                          data-testid="provenance-complete-fields"
                        >{{ copy.completeFields }}</span>
                      </el-tooltip>
                    </dt>
                    <dd>{{ formatCount(detail.quality_signals.complete_core_fields_count) }} / {{ formatCount(detail.quality_signals.record_count) }}</dd>
                  </div>
                  <div><dt>{{ copy.withDomain }}</dt><dd>{{ formatCount(detail.quality_signals.source_domain_count) }} / {{ formatCount(detail.quality_signals.record_count) }}</dd></div>
                  <div><dt>{{ copy.crossSource }}</dt><dd>{{ formatCount(detail.quality_signals.cross_source_group_count) }}</dd></div>
                </dl>
              </section>
            </section>

            <section
              v-else-if="tab === 'flow'"
              data-testid="provenance-process"
            >
              <h3>{{ copy.runSummary }}</h3>
              <ol
                class="funnel"
                data-testid="provenance-funnel"
              >
                <li
                  v-for="step in funnel"
                  :key="step.key"
                >
                  <span>{{ step.label }}</span>
                  <div
                    class="funnel-track"
                    aria-hidden="true"
                  >
                    <span :style="{ width: `${(step.value ?? 0) / funnelMaximum * 100}%` }" />
                  </div>
                  <strong>{{ formatCount(step.value) }}</strong>
                </li>
              </ol>
              <div class="actions section-note">
                <strong>{{ copy.acquisition }}</strong><el-tag effect="plain">
                  {{ copy.kinds[detail.kind] }}{{ detail.acquisition?.upload_file_type ? ` · ${detail.acquisition.upload_file_type.toUpperCase()}` : '' }}
                </el-tag>
              </div>
              <dl class="facts">
                <div>
                  <dt>{{ copy.rawFiles }}</dt>
                  <dd>{{ formatCount(detail.raw_artifact_count) }}</dd>
                </div>
                <div data-testid="provenance-normalization-failed">
                  <dt>{{ copy.normalizationFailed }}</dt>
                  <dd>{{ formatCount(detail.acquisition?.normalization_failed_count) }}</dd>
                </div>
              </dl>
              <dl
                class="facts"
                data-testid="provenance-stage-database_incremental"
              >
                <div><dt>{{ copy.stages.batch[0] }} · {{ copy.group }}</dt><dd>{{ formatCount(detail.duplicate_stage_counts ? (detail.duplicate_stage_counts.batch ?? 0) : null) }}</dd></div>
                <div><dt>{{ copy.stages.database_incremental[0] }} · {{ copy.group }}</dt><dd>{{ formatCount(detail.duplicate_stage_counts ? (detail.duplicate_stage_counts.database_incremental ?? 0) : null) }}</dd></div>
                <div><dt>{{ copy.historyCandidates }}</dt><dd>{{ formatCount(execution?.history_candidate_count) }}</dd></div>
                <div><dt>{{ copy.stages.output[0] }}</dt><dd>{{ detail.graph_artifact_count }} {{ copy.stages.output[2] }}</dd></div>
              </dl>
              <p
                v-if="execution?.history_lookup_degraded"
                class="muted"
              >
                {{ copy.executionDegraded }}
              </p>
              <p
                v-else-if="execution?.history_candidate_count === 0"
                class="muted"
              >
                {{ copy.noCandidates }}
              </p>
              <p
                v-else-if="executionStatus !== 'loading' && execution?.history_candidate_count == null"
                class="muted"
              >
                {{ copy.executionUnavailable }}
              </p>
              <DataState
                v-if="executionStatus === 'loading' || executionStatus === 'error'"
                :status="executionStatus"
                :error-text="copy.executionUnavailable"
                retryable
                @retry="retryExecution++"
              />
              <dl class="facts">
                <div><dt>{{ copy.metrics.template_count }}</dt><dd>{{ formatCount(detail.template_count) }}</dd></div>
                <div><dt>{{ copy.metrics.history_version_count }}</dt><dd>{{ formatCount(detail.history_version_count) }}</dd></div>
              </dl>
              <details class="secondary-details">
                <summary data-testid="provenance-toggle-rules">
                  {{ copy.rules }}
                </summary>
                <h3>{{ copy.ruleSummary }}</h3>
                <dl class="rule-list">
                  <div
                    v-for="([name, explanation], key) in copy.stages"
                    :key="key"
                  >
                    <dt>{{ name }}</dt><dd>{{ explanation }}</dd>
                  </div>
                </dl>
                <p class="muted">
                  {{ copy.detailId }} · {{ copy.report }} {{ detail.report_id }} · {{ copy.dataset }} {{ detail.dataset_id }}
                </p>
              </details>
            </section>

            <section
              v-show="tab === 'receipt'"
              data-testid="provenance-storage-receipt"
            >
              <StorageReceiptCard
                :key="detail.task_id"
                :task-id="detail.task_id"
                archived
                @resolved="setReceipt"
              />
              <RouterLink
                :to="{ name: 'graphGovernance' }"
                data-testid="provenance-open-graph"
              >
                {{ copy.graph }}
              </RouterLink>
            </section>
          </section>
        </template>
      </DataState>
    </DataState>

    <el-drawer
      v-model="drawerOpen"
      :title="copy.evidence"
      size="min(560px, 100vw)"
      destroy-on-close
    >
      <div
        v-if="selected"
        data-testid="provenance-record-detail"
      >
        <h2>{{ selected.normalized_title || selected.job_title || copy.missing }}</h2>
        <a
          v-if="originalUrl"
          :href="originalUrl"
          target="_blank"
          rel="noopener noreferrer"
          data-testid="provenance-source-link"
        >{{ copy.sourceLink }}</a>
        <h3>{{ copy.fieldChanges }}</h3>
        <table class="field-diff">
          <thead><tr><th>{{ copy.field }}</th><th>{{ copy.before }}</th><th>{{ copy.after }}</th></tr></thead>
          <tbody>
            <tr><th>{{ copy.title }}</th><td>{{ selected.job_title || copy.missing }}</td><td>{{ selected.normalized_title || copy.missing }}</td></tr>
            <tr><th>{{ copy.company }}</th><td>{{ selected.company_name || copy.missing }}</td><td>{{ selected.normalized_company_name || copy.missing }}</td></tr>
            <tr><th>{{ copy.city }}</th><td>{{ selected.city || copy.missing }}</td><td>{{ selected.normalized_city || copy.missing }}</td></tr>
          </tbody>
        </table>
        <dl class="evidence-fields">
          <template
            v-for="[label, value] in recordFields"
            :key="label"
          >
            <dt>{{ label }}</dt><dd>{{ value === 0 ? 0 : value || copy.missing }}</dd>
          </template>
        </dl>
        <h3>{{ copy.duplicates }}</h3>
        <p v-if="!relatedGroups.length">
          {{ copy.noDuplicate }}
        </p>
        <div
          v-for="group in relatedGroups"
          :key="group.group_id"
          class="duplicate"
          data-testid="provenance-duplicate"
        >
          <strong>{{ statusLabel(group.duplicate_type) }} · {{ group.group_id }}</strong>
          <p>{{ copy.relation }} {{ relationLabel(group.relation_type) }} · {{ copy.similarity }} {{ formatRate(group.similarity) }}</p>
          <p>{{ copy.primary }} {{ group.primary_record_id || copy.missing }} · {{ copy.independence }} {{ group.independence_weight ?? copy.missing }}</p>
          <p>{{ copy.detectionStage }} {{ detectionLabel(group.detection_stage) }}</p>
          <p>{{ copy.members }} {{ group.record_ids?.join('、') || copy.missing }}</p>
          <p>{{ copy.reason }} {{ (group.reason_code && copy.duplicateReasons[group.reason_code]) || group.reason || copy.missing }}</p>
          <dl
            v-if="group.evidence"
            class="evidence-fields"
          >
            <template
              v-for="(label, key) in copy.scoreLabels"
              :key="key"
            >
              <template v-if="group.evidence[key] != null">
                <dt>{{ label }}</dt>
                <dd>{{ key === 'simhash_distance' ? formatCount(group.evidence[key]) : formatRate(group.evidence[key] ?? null) }}</dd>
              </template>
            </template>
          </dl>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.provenance { display: grid; gap: 14px; font-size: 14px; }
.provenance .panel { min-width: 0; }
.hero { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; background: linear-gradient(110deg, #fff 55%, #eff6ff); }
.hero-heading, .workspace-heading { display: flex; align-items: center; gap: 12px; }
.workspace-heading { justify-content: space-between; flex-wrap: wrap; }
h1, h2, h3, p, dl { margin: 0; }
h1 { font-size: 27px; line-height: 1.3; margin-top: 3px; }
h2 { font-size: 17px; }
h3 { font-size: 16px; }
p { line-height: 1.6; }
.eyebrow { color: var(--color-primary); font-size: 12px; font-weight: 700; }
.actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.actions a { color: var(--color-primary); }
select, input { max-width: 100%; min-height: 36px; padding: 5px 9px; border: 1px solid #d5deeb; border-radius: 6px; background: #fff; color: inherit; font: inherit; }
.summary-layout { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.metrics { display: flex; flex-wrap: wrap; align-items: center; gap: 14px 26px; }
.metrics > div { min-width: 80px; }
.metrics > div:first-child { background: #eaf7f0; padding: 8px 16px; border-radius: 8px; }
.metrics dt, .intake { color: #415671; }
.metrics dd { margin: 2px 0 0; font-size: 25px; font-weight: 750; line-height: 1.25; font-variant-numeric: tabular-nums; }
.metrics > div:first-child dd { color: #087849; font-size: 32px; }
.intake { display: flex; flex-wrap: wrap; gap: 8px 12px; }
.attention { display: grid; gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--color-border); }
.risk-button { display: inline-flex; align-items: center; gap: 8px; min-height: 34px; padding: 4px 9px; border: 1px solid #f2d5a3; border-radius: 6px; background: #fff8eb; color: #8c5007; font: inherit; cursor: pointer; }
.risk-button:disabled { cursor: default; border-color: var(--color-border); background: #f7f9fc; color: var(--color-text-secondary); }
.risk-button:not(:disabled):hover { border-color: #ae6408; }
.storage-button { border-color: #cdddf7; color: #154e98; background: #f3f7ff; }
.storage-button:not(:disabled):hover { border-color: var(--color-primary); }
.workspace-tabs { display: flex; gap: 4px 10px; flex-wrap: wrap; margin: 10px 0 16px; border-bottom: 1px solid var(--color-border); }
.workspace-tabs button { padding: 9px 10px; background: transparent; color: var(--color-text-secondary); border: 0; border-bottom: 2px solid transparent; cursor: pointer; font: inherit; }
.workspace-tabs button:hover { color: var(--color-primary); }
.workspace-tabs button[aria-pressed='true'] { color: #075abf; border-bottom-color: var(--color-primary); font-weight: 700; }
.record-toolbar { display: grid; gap: 8px; margin-bottom: 10px; }
.record-toolbar summary, .secondary-details summary { width: fit-content; cursor: pointer; color: #184d91; font-weight: 650; }
.date-fields { margin-top: 8px; }
.date-fields label { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; text-align: left; }
th, td { padding: 9px 10px; border-bottom: 1px solid var(--color-border); }
thead th { background: #f4f7fb; }
td small { display: block; color: var(--color-text-secondary); }
.cleaning-chip { display: inline-block; padding: 3px 7px; border-radius: 5px; background: #edf2f9; color: #355171; font-size: 13px; }
.cleaning-chip.is-valid { background: #eaf7f0; color: #087849; }
td:last-child { min-width: 84px; }
.link-button { padding: 3px; border: 0; background: transparent; color: var(--color-primary); font: inherit; cursor: pointer; }
.link-button:hover { text-decoration: underline; }
.link-button:disabled { color: var(--color-text-secondary); cursor: default; }
.el-pagination { margin-top: 10px; }
.section-note { margin-top: 12px; }
.source-table { max-height: 390px; overflow: auto; margin-top: 8px; }
.source-table thead th { position: sticky; top: 0; }
.facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 8px; margin: 10px 0; }
.facts div { padding: 8px 10px; border-radius: 8px; background: #f4f7fb; }
.facts dt { color: var(--color-text-secondary); }
.facts dd { margin: 3px 0 0; font-weight: 650; }
.field-definition { cursor: help; text-decoration: underline dotted; text-underline-offset: 3px; }
.secondary-details { padding-top: 10px; margin-top: 12px; border-top: 1px solid var(--color-border); }
.secondary-details[open] summary { margin-bottom: 10px; }
.funnel { display: grid; gap: 8px; padding: 0; list-style: none; max-width: 660px; }
.funnel li { display: grid; grid-template-columns: 70px minmax(0, 1fr) auto; align-items: center; gap: 8px; }
.funnel-track { height: 16px; background: #edf2f9; border-radius: 4px; }
.funnel-track span { display: block; height: 100%; border-radius: 4px; background: #367dde; }
.funnel li:last-child .funnel-track span { background: #16a765; }
.funnel strong { min-width: 52px; text-align: right; font-size: 18px; }
.rule-list div { margin: 8px 0; }
.rule-list dt { font-weight: 650; }
.rule-list dd { margin: 2px 0 0; color: var(--color-text-secondary); }
.field-diff { margin-top: 6px; overflow-wrap: anywhere; table-layout: fixed; }
.evidence-fields { display: grid; grid-template-columns: 128px minmax(0, 1fr); gap: 8px; margin: 14px 0 20px; }
.evidence-fields dt { color: var(--color-text-secondary); }
.evidence-fields dd { margin: 0; overflow-wrap: anywhere; }
.duplicate { padding: 10px; margin-top: 8px; background: #f4f7fb; border-radius: 8px; overflow-wrap: anywhere; }
@media (max-width: 540px) {
  .metrics { gap: 10px; }
  .metrics > div { min-width: 0; }
  .metrics dd { font-size: 21px; }
  .metrics > div:first-child { padding-inline: 8px; }
  .metrics > div:first-child dd { font-size: 26px; }
  .workspace-tabs { gap: 0 3px; }
  .workspace-tabs button { padding: 8px 5px; }
}
</style>
