<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import { useMock } from '@/api/client'
import { getStorageReceipt } from '@/api/dataProvenance'
import { useAppStore } from '@/stores/app'
import type { StorageReceipt } from '@/types/dataProvenance'

const props = defineProps<{
  taskId: string
  initial?: StorageReceipt
  archived?: boolean
}>()

const emit = defineEmits<{ resolved: [receipt: StorageReceipt] }>()

const copy = {
  title: '数据入库状态',
  write: '写入结果',
  downstream: '已核实持久化的有效 JD',
  downstreamNote: '此处核实数据保存情况。岗位发现、能力演化和图谱同步各有独立的准入条件。',
  copyDiagnostics: '复制诊断信息',
  copied: '已复制诊断信息',
  copyFailed: '复制失败，请展开核验明细查看。',
  writeStatus: { committed: '已提交写入', file_only: '仅保留文件', failed: '写入失败', unknown: '写入结果待确认' },
  mock: '演示回执',
  planned: '计划入库',
  stored: '数据库实查',
  batch: '批次 ID',
  matched: '与本批匹配',
  checked: '核验时间',
  samples: '数据库回读样本',
  detail: '核验明细',
  recheck: '重新核验',
  queryAgain: '重新查询数据库',
  noWriteReceipt: '本批未留存写入回执',
  checking: '正在核验',
  archive: '查看本批记录',
  empty: '暂无入库核验结果',
  error: '暂时无法读取本批回执，可重新核验。',
  missing: '—',
  statuses: {
    verified: ['已入库并核验', '数据库回读记录与本批计划写入的记录 ID 一致。'],
    pending: ['待核验', '需要完整的批次归档和预期记录 ID 才能完成核验。'],
    not_found: ['本批未查到入库记录', '数据库已查询，当前批次返回 0 条记录。若要核验通过，需先把该批归档补写到当前 PostgreSQL，再重新查询。重新查询只读取数据库。'],
    mismatch: ['核验有差异', '数据库回读记录与本批计划写入的记录 ID 不完全一致。'],
    file_only: ['仅保留文件', '本批选择只保留治理文件。'],
    write_failed: ['入库失败', '本批写入数据库时出现错误。请联系管理员检查写入任务，再确认是否需要重试导入。'],
    unavailable: ['数据库核验不可用', '当前无法连接数据库完成回查。请检查数据库服务及配置，恢复连接后重新核验。'],
  },
} as const

const app = useAppStore()
const latest = shallowRef<StorageReceipt>()
const loading = shallowRef(false)
const copyFeedback = shallowRef('')
const error = shallowRef(false)
const receipt = computed(() => latest.value ?? props.initial)
const canVerify = computed(() => app.activeRole === 'admin' && (!useMock || props.archived))
const canRecheck = computed(() => canVerify.value && receipt.value?.status !== 'file_only')
const showArchive = computed(() => app.activeRole === 'admin' && !props.archived && !useMock)
const timestamp = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'medium', timeZone: 'Asia/Shanghai' })
const checkedAt = computed(() => receipt.value?.checked_at ? timestamp.format(new Date(receipt.value.checked_at)) : copy.missing)
const format = new Intl.NumberFormat('zh-CN')
const count = (value?: number | null) => value == null ? copy.missing : format.format(value)
const writeStatus = computed(() => {
  const value = receipt.value
  if (!value) return copy.missing
  const status = value.write_status ?? (value.status === 'verified' ? 'committed' : value.status === 'file_only' ? 'file_only' : value.status === 'write_failed' ? 'failed' : 'unknown')
  if (status === 'unknown' && props.archived && value.status === 'not_found') return copy.noWriteReceipt
  return copy.writeStatus[status]
})
const label = computed(() => receipt.value ? copy.statuses[receipt.value.status][0] : copy.empty)

let request: AbortController | undefined
async function verify() {
  request?.abort()
  const attempt = new AbortController()
  request = attempt
  loading.value = true
  error.value = false
  try {
    const result = await getStorageReceipt(props.taskId, attempt.signal)
    if (!attempt.signal.aborted) {
      latest.value = result
      emit('resolved', result)
    }
  } catch {
    if (!attempt.signal.aborted) error.value = true
  } finally {
    if (!attempt.signal.aborted) loading.value = false
  }
}

async function copyDiagnostics() {
  const value = receipt.value
  if (!value) return
  const summary = [
    [copy.batch, props.taskId], [copy.title, label.value], [copy.write, writeStatus.value],
    [copy.planned, count(value.planned_count)], [copy.stored, count(value.stored_count)],
    [copy.matched, count(value.matched_count)], [copy.checked, checkedAt.value],
  ].map(([key, detail]) => `${key} ${detail}`).join('\n')
  try {
    await navigator.clipboard.writeText(summary)
    copyFeedback.value = copy.copied
  } catch {
    copyFeedback.value = copy.copyFailed
  }
}

watch([() => props.taskId, canVerify], (_value, _previous, onCleanup) => {
  latest.value = undefined
  copyFeedback.value = ''
  loading.value = false
  error.value = false
  if (canRecheck.value) void verify()
  onCleanup(() => request?.abort())
}, { immediate: true })
</script>

<template>
  <section
    class="receipt"
    data-testid="storage-receipt"
  >
    <header class="receipt-header">
      <h3>{{ copy.title }}</h3>
      <span
        v-if="useMock"
        class="mock-label"
      >{{ copy.mock }}</span>
      <span
        class="receipt-status"
        :class="receipt?.status"
        data-testid="storage-receipt-status"
        aria-live="polite"
      >{{ loading ? copy.checking : label }}</span>
    </header>
    <p v-if="receipt">
      {{ copy.write }} · {{ writeStatus }}
    </p>
    <dl
      v-if="receipt"
      class="receipt-counts"
    >
      <div>
        <dt>{{ copy.planned }}</dt><dd data-testid="storage-receipt-planned">
          {{ count(receipt.planned_count) }}
        </dd>
      </div>
      <div>
        <dt>{{ copy.stored }}</dt><dd data-testid="storage-receipt-stored">
          {{ count(receipt.stored_count) }}
        </dd>
      </div>
    </dl>
    <p v-if="receipt?.status === 'not_found'" class="receipt-next-step" data-testid="storage-receipt-next-step">
      {{ copy.statuses.not_found[1] }}
    </p>
    <div v-if="archived && receipt">
      <strong data-testid="storage-receipt-valid">{{ copy.downstream }} {{ count(receipt.valid_stored_count) }}</strong>
      <p>{{ copy.downstreamNote }}</p>
    </div>
    <p
      v-if="error"
      class="receipt-message"
      role="alert"
      data-testid="storage-receipt-error"
    >
      {{ copy.error }}
    </p>
    <details
      v-if="receipt"
      class="receipt-details"
    >
      <summary data-testid="storage-receipt-details">
        {{ copy.detail }}
      </summary>
      <p v-if="receipt.status !== 'not_found'">{{ copy.statuses[receipt.status][1] }}</p>
      <dl>
        <dt>{{ copy.batch }}</dt><dd>{{ taskId }}</dd>
        <dt>{{ copy.matched }}</dt><dd>{{ count(receipt.matched_count) }}</dd>
        <dt>{{ copy.checked }}</dt><dd>{{ checkedAt }}</dd>
      </dl>
      <el-button
        size="small"
        data-testid="storage-receipt-copy-diagnostics"
        @click="copyDiagnostics"
      >
        {{ copy.copyDiagnostics }}
      </el-button>
      <p
        v-if="copyFeedback"
        role="status"
      >
        {{ copyFeedback }}
      </p>
      <template v-if="receipt.samples?.length">
        <strong>{{ copy.samples }}</strong>
        <ul data-testid="storage-receipt-samples">
          <li
            v-for="sample in receipt.samples"
            :key="sample.record_id"
          >
            {{ sample.title }} <small>{{ sample.record_id }}</small>
          </li>
        </ul>
      </template>
    </details>
    <div
      v-if="canRecheck || showArchive"
      class="receipt-actions"
    >
      <el-button
        v-if="canRecheck"
        size="small"
        :loading="loading"
        data-testid="storage-receipt-recheck"
        @click="verify"
      >
        {{ receipt?.status === 'not_found' ? copy.queryAgain : copy.recheck }}
      </el-button>
      <RouterLink
        v-if="showArchive"
        :to="{ name: 'dataProvenance', query: { batch: taskId } }"
        data-testid="storage-receipt-archive-link"
      >
        {{ copy.archive }}
      </RouterLink>
    </div>
  </section>
</template>

<style scoped>
.receipt { margin-top: 14px; padding: 14px; border: 1px solid var(--color-border); border-radius: 8px; background: #f7faff; min-width: 0; }
.receipt-header, .receipt-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; }
.receipt-header h3 { margin: 0; font-size: 16px; }
.receipt-status, .mock-label { padding: 3px 8px; border-radius: 5px; background: #e8eef8; color: #365274; font-size: 13px; }
.receipt-status.verified { background: #e6f6ee; color: #087849; }
.receipt-status.not_found { background: #fff4de; color: #80510c; }
.receipt-next-step { margin: 8px 0 14px; }
.receipt-status.mismatch, .receipt-status.write_failed { background: #fff1ee; color: #ad372c; }
.receipt-counts { display: flex; gap: 14px 26px; flex-wrap: wrap; margin: 12px 0; }
.receipt-counts dt, .receipt-details dt, small { color: var(--color-text-secondary); }
.receipt-counts dd { margin: 2px 0 0; font-size: 24px; font-weight: 700; }
.receipt-details { margin-top: 10px; }
.receipt-details summary { cursor: pointer; font-weight: 600; }
.receipt-details dl { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 12px; }
.receipt-details dd { margin: 0; overflow-wrap: anywhere; }
.receipt-details ul { padding-left: 18px; overflow-wrap: anywhere; }
.receipt-actions { margin-top: 10px; }
.receipt-actions a { color: var(--color-primary); }
.receipt-message { color: #ad372c; }
</style>
