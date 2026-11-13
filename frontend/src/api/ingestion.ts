import { apiGet, apiPost, mockOrRequest, wait } from './client'
import { tasks } from '@/mocks/mockData'
import { demoStorageReceipt } from '@/mocks/dataProvenance'
import type { CleaningReport, DatasetUploadResult, IngestionTaskResult } from '@/types/domain'

export interface IngestionOptions {
  deduplicate: boolean
  filter_soft_skills: boolean
  normalize_skills: boolean
  discover_emerging_roles: boolean
  write_graph: boolean
  use_llm_normalizer?: boolean
  persist_to_db: boolean
  llm_concurrency?: number
}

export interface CreateIngestionTaskPayload {
  dataset_id: string
  options: IngestionOptions
}

interface BackendDatasetUploadResult {
  dataset_id: string
  name?: string
  file_name?: string
  filename?: string
  file_type: string
  file_size?: number
  size?: number
  record_count?: number
  status?: string
  created_at: string
}

function normalizeDatasetUploadResult(value: BackendDatasetUploadResult): DatasetUploadResult {
  return {
    dataset_id: value.dataset_id,
    filename: value.filename ?? value.file_name ?? value.name ?? value.dataset_id,
    file_type: value.file_type,
    size: value.size ?? value.file_size ?? 0,
    record_count: value.record_count,
    status: value.status,
    created_at: value.created_at,
  }
}

function normalizeIngestionTaskResult(value: IngestionTaskResult): IngestionTaskResult {
  return {
    task_id: value.task_id,
    status: value.status,
    total_records: value.total_records,
    created_at: value.created_at,
    report_id: value.report_id ?? value.result?.report_id,
    dataset_id: value.dataset_id ?? value.result?.dataset_id,
    result: value.result,
  }
}

export async function uploadDataset(file: File, onProgress?: (progress: number) => void, signal?: AbortSignal): Promise<DatasetUploadResult> {
  return mockOrRequest(async () => {
    await wait(240)
    onProgress?.(100)
    return {
      dataset_id: `dataset_${Date.now()}`,
      filename: file.name,
      file_type: file.name.split('.').pop()?.toLowerCase() ?? 'unknown',
      size: file.size,
      created_at: new Date().toISOString(),
    }
  }, async () => {
    const formData = new FormData()
    formData.append('file', file)
    const result = await apiPost<BackendDatasetUploadResult>('/datasets/upload', formData, {
      signal,
      onUploadProgress: (event) => {
        if (!event.total) return
        onProgress?.(Math.round((event.loaded / event.total) * 100))
      },
    })
    return normalizeDatasetUploadResult(result)
  })
}

export async function createIngestionTask(payload: CreateIngestionTaskPayload): Promise<IngestionTaskResult> {
  return mockOrRequest<IngestionTaskResult>(async () => {
    await wait(260)
    const task = tasks[0]
    return {
      task_id: task.id,
      status: 'success',
      total_records: 10000,
      created_at: task.created_at,
      report_id: 'clean_001',
      dataset_id: payload.dataset_id,
      result: {
        report_id: 'clean_001',
        dataset_id: payload.dataset_id,
        storage_receipt: demoStorageReceipt(task.id, payload.options.persist_to_db, 10000),
      },
    }
  }, async () => normalizeIngestionTaskResult(
    await apiPost<IngestionTaskResult>('/ingestion/tasks', payload),
  ))
}

export async function getCleaningReport(reportId = 'clean_001'): Promise<CleaningReport> {
  return mockOrRequest(async () => {
    await wait()
    return {
      report_id: reportId,
      raw_count: 10000,
      invalid_format_count: 320,
      exact_duplicate_count: 1200,
      near_duplicate_count: 930,
      template_count: 260,
      expired_count: 180,
      soft_noise_count: 40,
      valid_count: 7070,
      independent_evidence_cluster_count: 4810,
      source_stats: [
        { source: '企业官网', valid_rate: 0.82, total: 3200 },
        { source: '招聘平台', valid_rate: 0.68, total: 6100 },
      ],
    }
  }, async () => apiGet<CleaningReport>(`/cleaning/reports/${reportId}`))
}

export type InsightRiskLevel = 'critical' | 'warning' | 'info'

export interface CleaningReportInsight {
  report_id?: string
  headline: string
  summary: string
  quality_score: number
  confidence: 'low' | 'medium' | 'high'
  risk_signals: Array<{ level: InsightRiskLevel; title: string; detail: string }>
  observations: string[]
  recommendations: string[]
  source: 'llm' | 'heuristic'
  fallback_reason?: string
  generated_at?: number
}

export async function getCleaningReportInsight(
  reportId: string,
  options: { refresh?: boolean; signal?: AbortSignal } = {},
): Promise<CleaningReportInsight> {
  const params = options.refresh ? '?refresh=true' : ''
  return apiGet<CleaningReportInsight>(`/cleaning/reports/${reportId}/insight${params}`, {
    signal: options.signal,
  })
}

export function getEmptyCleaningReport(): CleaningReport {
  return {
    raw_count: 10000,
    invalid_format_count: 0,
    exact_duplicate_count: 0,
    near_duplicate_count: 0,
    template_count: 0,
    expired_count: 0,
    soft_noise_count: 0,
    valid_count: 0,
    independent_evidence_cluster_count: 0,
  }
}
