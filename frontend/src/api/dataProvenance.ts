import { apiGet, mockOrRequest } from '@/api/client'
import { demoLibraryOverview, demoProvenance, demoStorageReceipt } from '@/mocks/dataProvenance'
import type { DataLibraryOverview, ProvenanceBatch, ProvenanceDetail, ProvenanceExecution, StorageReceipt } from '@/types/dataProvenance'

export function getDataLibraryOverview() {
  return mockOrRequest<DataLibraryOverview>(
    () => demoLibraryOverview,
    () => apiGet('/data-provenance/overview'),
  )
}

export function listProvenanceBatches(signal?: AbortSignal) {
  return mockOrRequest<ProvenanceBatch[]>(
    () => [demoProvenance],
    () => apiGet('/data-provenance/batches', { signal }),
  )
}

export function getProvenanceBatch(taskId: string, signal?: AbortSignal) {
  return mockOrRequest<ProvenanceDetail>(
    () => {
      if (taskId !== demoProvenance.task_id) throw new Error('治理批次未找到')
      return demoProvenance
    },
    () => apiGet(`/data-provenance/batches/${encodeURIComponent(taskId)}`, { signal }),
  )
}


export function getStorageReceipt(taskId: string, signal?: AbortSignal) {
  return mockOrRequest<StorageReceipt>(
    () => {
      if (taskId !== demoProvenance.task_id) throw new Error('治理批次未找到')
      return {
        ...demoStorageReceipt(taskId, true, demoProvenance.records.length),
        write_status: 'committed',
        matched_record_ids: demoProvenance.records.map((row) => row.record_id),
        valid_stored_count: demoProvenance.valid_count,
        samples: demoProvenance.records.map((row) => ({
          record_id: row.record_id,
          title: row.normalized_title ?? '',
          cleaning_status: row.cleaning_status ?? '',
        })),
      }
    },
    () => apiGet(`/data-provenance/batches/${encodeURIComponent(taskId)}/storage-receipt`, { signal }),
  )
}


export function getProvenanceExecution(taskId: string, signal?: AbortSignal) {
  return mockOrRequest<ProvenanceExecution>(
    () => ({ history_candidate_count: null, history_lookup_degraded: null }),
    () => apiGet(`/data-provenance/batches/${encodeURIComponent(taskId)}/execution`, { signal }),
  )
}
