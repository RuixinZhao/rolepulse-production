import { apiGet, apiPost, mockOrRequest, wait } from './client'

const mockPersistenceByTask = new Map<string, boolean>()

export type ExternalEvidenceSource = 'infoq' | 'github' | 'stackoverflow' | 'cnblogs' | 'juejin'

export interface ExternalEvidencePayload {
  sources: ExternalEvidenceSource[]
  keywords?: string[]
  infoq_keywords?: string[]
  github_queries?: string[]
  github_token_env?: string
  stackoverflow_queries?: string[]
  cnblogs_keywords?: string[]
  juejin_keywords?: string[]
  total_limit?: number
  limit_per_source?: number
  per_page?: number
  pages?: number
  delay?: number
  timeout?: number
  persist_to_db?: boolean
  use_llm_normalizer?: boolean
  llm_concurrency?: number
}

export interface ExternalEvidenceLog {
  id: string
  level: 'info' | 'warning' | 'error'
  message: string
  created_at: string
}

export interface ExternalEvidenceTask {
  task_id: string
  id: string
  type: 'external_evidence'
  status: 'pending' | 'running' | 'success' | 'failed'
  stage: string
  progress: number
  message: string
  result: {
    task_dir?: string
    raw_dir?: string
    processed_dir?: string
    source_documents_path?: string
    evidence_items_path?: string
    summary_path?: string
    raw_records?: number
    evidence_items?: number
    persisted_count?: number
    persist_to_db?: boolean
    source_counts?: Record<string, number>
    source_errors?: Record<string, string>
    failed_counts?: Record<string, number>
    llm_concurrency?: number
    storage_result?: {
      dataset_id: string
      source_document_count: number
      evidence_item_count: number
    }
  }
  logs: ExternalEvidenceLog[]
  error?: string | null
  created_at: string
  updated_at: string
}

export async function createExternalEvidenceTask(payload: ExternalEvidencePayload): Promise<ExternalEvidenceTask> {
  return mockOrRequest<ExternalEvidenceTask>(async () => {
    await wait(300)
    const now = new Date().toISOString()
    const taskId = `external_evidence_${Date.now()}`
    mockPersistenceByTask.set(taskId, payload.persist_to_db ?? true)
    return {
      task_id: taskId,
      id: taskId,
      type: 'external_evidence',
      status: 'running',
      stage: 'collecting',
      progress: 35,
      message: `Mock evidence collection started for ${payload.sources.join(', ')}.`,
      result: {},
      logs: [{ id: 'mock_evidence_log_1', level: 'info', message: 'Mock: evidence collectors started.', created_at: now }],
      created_at: now,
      updated_at: now,
    }
  }, async () => apiPost<ExternalEvidenceTask>('/external-evidence/tasks', payload))
}

export async function getExternalEvidenceTask(taskId: string): Promise<ExternalEvidenceTask> {
  return mockOrRequest<ExternalEvidenceTask>(async () => {
    await wait(240)
    const now = new Date().toISOString()
    const persistToDb = mockPersistenceByTask.get(taskId) ?? true
    return {
      task_id: taskId,
      id: taskId,
      type: 'external_evidence',
      status: 'success',
      stage: 'completed',
      progress: 100,
      message: 'Mock evidence collection completed.',
      result: {
        task_dir: `Data/${taskId}`,
        raw_dir: `Data/${taskId}/raw`,
        processed_dir: `Data/${taskId}/processed`,
        source_documents_path: `Data/${taskId}/processed/source_documents.jsonl`,
        evidence_items_path: `Data/${taskId}/processed/evidence_items.jsonl`,
        summary_path: `Data/${taskId}/summary.json`,
        raw_records: 25,
        evidence_items: 18,
        persist_to_db: persistToDb,
        persisted_count: persistToDb ? 18 : 0,
        source_counts: {
          infoq: 4,
          github: 5,
          stackoverflow: 3,
          cnblogs: 3,
          juejin: 3,
        },
      },
      logs: [
        { id: 'mock_evidence_log_1', level: 'info', message: 'Mock: evidence collectors started.', created_at: now },
        { id: 'mock_evidence_log_2', level: 'info', message: 'Mock: evidence normalizer completed.', created_at: now },
      ],
      created_at: now,
      updated_at: now,
    }
  }, async () => apiGet<ExternalEvidenceTask>(`/external-evidence/tasks/${taskId}`))
}
