<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { watchDebounced } from '@vueuse/core'
import { ElMessage } from 'element-plus'
import { changeLibraryJdStatus, listLibraryJds } from '@/api/jdLibrary'
import DataState from '@/components/DataState.vue'
import type { AsyncStatus, PageResult } from '@/types/api'
import type { JdLibraryQuery, JdLibraryRecord, JdLibraryStatus } from '@/types/jdLibrary'
import JdLibraryEditDialog from './JdLibraryEditDialog.vue'
import { jdLibraryCopy as text } from './copy'

const emit = defineEmits<{ updated: [] }>()
const pageSize = 20
const page = ref(1)
const statusFilter = ref<JdLibraryQuery['status']>('active')
const freshness = ref<JdLibraryQuery['freshness']>('all')
const search = ref('')
const keyword = ref('')
const result = shallowRef<PageResult<JdLibraryRecord>>()
const state = ref<AsyncStatus>('loading')
const loadError = ref('')
const selected = ref<JdLibraryRecord[]>([])
const changeIds = ref<string[]>([])
const changeTo = ref<JdLibraryStatus>('archived')
const dialog = ref(false)
const editing = shallowRef<JdLibraryRecord>()
const saving = ref(false)
const reason = ref('')
const actionError = ref('')
let request: AbortController | undefined
let disposed = false

const busy = computed(() => dialog.value || Boolean(editing.value) || saving.value)
const archiveCount = computed(() => selected.value.filter((row) => row.status === 'active').length)
const restoreCount = computed(() => selected.value.length - archiveCount.value)
const isArchive = computed(() => changeTo.value === 'archived')
const confirmLabel = computed(() => isArchive.value
  ? text.archiveConfirm(changeIds.value.length)
  : text.restoreConfirm(changeIds.value.length))

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  state.value = 'loading'
  selected.value = []
  try {
    const data = await listLibraryJds({
      page: page.value, page_size: pageSize, keyword: keyword.value,
      status: statusFilter.value, freshness: freshness.value,
    }, current.signal)
    if (current.signal.aborted) return
    const lastPage = Math.max(1, data.total_pages)
    if (page.value > lastPage) {
      page.value = lastPage
      return
    }
    result.value = data
    state.value = data.items.length ? 'success' : 'empty'
  } catch (error) {
    if (current.signal.aborted) return
    loadError.value = error instanceof Error ? error.message : text.loadError
    state.value = 'error'
  }
}

function startChange(next: JdLibraryStatus) {
  changeTo.value = next
  changeIds.value = selected.value.filter((row) => row.status !== next).map((row) => row.record_id)
  reason.value = ''
  actionError.value = ''
  dialog.value = true
}

async function confirmChange() {
  const recordIds = changeIds.value
  if (saving.value || !recordIds.length || (isArchive.value && !reason.value.trim())) return
  saving.value = true
  actionError.value = ''
  try {
    const changed = await changeLibraryJdStatus({
      record_ids: recordIds,
      status: changeTo.value,
      reason: reason.value.trim(),
    })
    ElMessage.success(text.updated(changed.changed_count))
    dialog.value = false
    if (!disposed) await load()
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : text.mutationError
  } finally {
    saving.value = false
  }
}

function refreshAfterEdit(saved: boolean) {
  editing.value = undefined
  if (saved) emit('updated')
  void load()
}

watchDebounced(search, (value) => {
  keyword.value = value.trim()
}, { debounce: 300 })
watch([keyword, statusFilter, freshness], () => { page.value = 1 }, { flush: 'sync' })
watch([keyword, statusFilter, freshness, page], load, { immediate: true })
onBeforeUnmount(() => {
  disposed = true
  request?.abort()
})
</script>

<template>
  <section
    class="panel jd-library"
    data-testid="jd-library"
  >
    <h3>{{ text.title }}</h3>
    <div class="library-toolbar">
      <el-input
        v-model="search"
        :placeholder="text.search"
        :aria-label="text.search"
        :maxlength="100"
        :disabled="busy"
        clearable
        data-testid="jd-library-search"
      />
      <el-select
        v-model="statusFilter"
        :aria-label="text.status"
        :disabled="busy"
        data-testid="jd-library-status"
      >
        <el-option
          v-for="(label, value) in text.statuses"
          :key="value"
          :label="label"
          :value="value"
        />
      </el-select>
      <el-select
        v-model="freshness"
        :aria-label="text.freshnessLabel"
        :disabled="busy"
        data-testid="jd-library-freshness"
      >
        <el-option
          v-for="(label, value) in text.freshness"
          :key="value"
          :label="label"
          :value="value"
        />
      </el-select>
    </div>

    <DataState
      :status="state"
      :empty-text="text.empty"
      :error-text="loadError"
      retryable
      @retry="load"
    >
      <div class="library-actions">
        <el-button
          type="warning"
          plain
          :disabled="!archiveCount || busy"
          data-testid="jd-library-archive"
          @click="startChange('archived')"
        >
          {{ text.archive }} ({{ archiveCount }})
        </el-button>
        <el-button
          :disabled="!restoreCount || busy"
          data-testid="jd-library-restore"
          @click="startChange('active')"
        >
          {{ text.restore }} ({{ restoreCount }})
        </el-button>
      </div>
      <el-table
        :data="result?.items ?? []"
        row-key="record_id"
        data-testid="jd-library-table"
        @selection-change="selected = $event"
      >
        <el-table-column
          type="selection"
          width="44"
        />
        <el-table-column
          :label="text.job"
          prop="title"
          min-width="150"
        />
        <el-table-column
          :label="text.company"
          prop="company"
          min-width="110"
        />
        <el-table-column
          :label="text.city"
          prop="city"
          min-width="90"
        />
        <el-table-column
          :label="text.source"
          prop="source_name"
          min-width="90"
        />
        <el-table-column
          :label="text.date"
          min-width="118"
        >
          <template #default="{ row }">
            {{ row.published_at || row.crawled_at?.slice(0, 10) || text.missing }}
          </template>
        </el-table-column>
        <el-table-column
          :label="text.freshnessLabel"
          min-width="115"
        >
          <template #default="{ row }: { row: JdLibraryRecord }">
            <el-tag :type="row.freshness === 'expired' ? 'warning' : 'info'">
              {{ text.freshness[row.freshness] }}
            </el-tag>
            <span
              v-if="row.age_days != null && row.age_days >= 0"
              class="library-age"
            >{{ text.days(row.age_days) }}</span>
          </template>
        </el-table-column>
        <el-table-column
          :label="text.status"
          min-width="105"
        >
          <template #default="{ row }: { row: JdLibraryRecord }">
            {{ text.statuses[row.status] }}
            <span
              v-if="row.reason"
              class="library-reason"
            >{{ row.reason }}</span>
          </template>
        </el-table-column>
        <el-table-column
          :label="text.actions"
          width="152"
        >
          <template #default="{ row }: { row: JdLibraryRecord }">
            <div class="library-row-actions">
              <el-button
                link
                type="primary"
                :disabled="busy"
                data-testid="jd-library-edit"
                @click="editing = row"
              >
                {{ text.edit }}
              </el-button>
              <RouterLink
                v-if="row.source_task_id"
                :to="{ name: 'dataProvenance', query: { batch: row.source_task_id } }"
                data-testid="jd-library-provenance"
              >
                {{ text.history }}
              </RouterLink>
            </div>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-if="(result?.total_pages ?? 0) > 1"
        v-model:current-page="page"
        :page-size="pageSize"
        :total="result?.total ?? 0"
        :disabled="busy"
        layout="prev, pager, next"
        small
        data-testid="jd-library-pagination"
      />
    </DataState>

    <JdLibraryEditDialog
      v-if="editing"
      :record="editing"
      @close="editing = undefined"
      @refresh="refreshAfterEdit(false)"
      @saved="refreshAfterEdit(true)"
    />
    <el-dialog
      v-model="dialog"
      :title="confirmLabel"
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      :show-close="!saving"
      width="min(90vw, 480px)"
      data-testid="jd-library-confirm-dialog"
    >
      <p v-if="!isArchive">
        {{ text.restoreHint }}
      </p>
      <el-input
        v-model="reason"
        :disabled="saving"
        :aria-label="isArchive ? text.archiveReason : text.restoreReason"
        :placeholder="isArchive ? text.archiveReason : text.restoreReason"
        :maxlength="200"
        type="textarea"
        data-testid="jd-library-reason"
      />
      <el-alert
        v-if="actionError"
        :title="actionError"
        :closable="false"
        type="error"
        data-testid="jd-library-action-error"
      />
      <template #footer>
        <el-button
          :disabled="saving"
          data-testid="jd-library-cancel"
          @click="dialog = false"
        >
          {{ text.cancel }}
        </el-button>
        <el-button
          :type="isArchive ? 'warning' : 'primary'"
          :loading="saving"
          :disabled="isArchive && !reason.trim()"
          data-testid="jd-library-confirm"
          @click="confirmChange"
        >
          {{ text.confirm }}
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.jd-library { min-width: 0; padding: 20px; }
.jd-library h3 { margin: 0; }
.jd-library p { color: var(--color-text-secondary, #667085); }
.library-toolbar, .library-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.library-toolbar { margin-block: 14px; }
.library-toolbar .el-input { width: min(100%, 300px); }
.library-toolbar .el-select { width: 132px; }
.library-actions { margin-bottom: 12px; }
.library-actions .el-button { margin-left: 0; }
.library-row-actions { display: flex; align-items: center; gap: 16px; white-space: nowrap; }
.library-row-actions > * { display: inline-flex; align-items: center; min-height: 32px; }
.library-row-actions .el-button { box-shadow: none; }
.library-row-actions a:hover, .library-row-actions a:focus-visible { text-decoration: underline; }
.library-age, .library-reason { font-size: 12px; }
.library-age, .library-reason { display: block; color: var(--color-text-secondary, #667085); }
.el-pagination { margin-top: 12px; }
</style>
