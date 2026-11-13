import { demoStorageReceipt } from '@/mocks/dataProvenance'
import type { StorageReceipt } from '@/types/dataProvenance'
import { apiGet, apiPost, mockOrRequest, wait } from './client'

const mockPersistenceByTask = new Map<string, boolean>()

export type LlmUpdateSource =
  | 'ncss'
  | 'bytedance'
  | 'dji'
  | 'oppo'
  | 'bilibili'
  | 'vivo'
  | 'didi'
  | 'ctrip'
  | 'tencent'
  | 'jingdong'
  | 'baidu'
  | 'meituan'
  | 'xiaomi'
  | 'alibaba'
  | 'netease'
  | 'kuaishou'
  | 'huawei'
  | 'deepseek'
  | 'unitree'
  | 'catl'
  | 'byd'
  | 'sf'
  | 'lenovo'
  | 'zte'
  | 'moonshot'
  | 'iflytek'
  | 'inspur'
  | 'mihoyo'
  | 'cambricon'
  | 'sensetime'
  | 'hikvision'
  | 'minimax'
  | 'zhipu'
  | 'hypergryph'
  | 'pwrd'
  | 'lilith'
  | 'shengqu'
  | 'papegames'
  | 'yostar'
  | 'kurogame'
  | 'xiaohongshu'
  | 'antgroup'
  | 'honor'
  | 'h3c'
  | 'smic'
  | 'gbits'
  | 'chinatelecom'
  | 'chinamobile'
  | 'icbc'
  | 'bankcomm'
  | 'ccb'
  | 'amap'
  | 'haier'

export interface LlmUpdatePayload {
  source?: LlmUpdateSource
  sources?: LlmUpdateSource[]
  keywords: string[]
  detail_urls?: string[]
  detail_urls_file?: string
  discover_from?: string[]
  pages: number
  page_size: number
  crawl_limit: number
  per_source_limit?: number
  crawl_delay: number
  crawl_jitter?: number
  normalize_limit?: number
  llm_concurrency?: number
  normalize_delay?: number
  timeout?: number
  max_retries?: number
  max_tokens?: number
  model?: string
  base_url?: string
  enable_ocr?: boolean
  ocr_images?: string[]
  ocr_image_dir?: string
  ocr_screenshot_url?: string
  persist_to_db?: boolean
}

export interface LlmUpdateLog {
  id: string
  level: 'info' | 'warning' | 'error'
  message: string
  created_at: string
}

export interface LlmUpdateTask {
  task_id: string
  id: string
  type: 'llm_update'
  status: 'pending' | 'running' | 'success' | 'failed'
  stage: string
  progress: number
  message: string
  result: {
    task_dir?: string
    raw_output_path?: string
    normalized_output_path?: string
    cleaned_output_path?: string
    deduplicated_output_path?: string
    freshness_output_path?: string
    internal_governed_output_path?: string
    final_output_path?: string
    governed_output_path?: string
    governed_records_output_path?: string
    knowledge_graph_output_path?: string
    knowledge_graph_output_paths?: string[]
    report_output_path?: string
    dataset_id?: string
    report_id?: string
    record_count?: number
    valid_count?: number
    source_count?: number
    per_source_limit?: number
    target_record_count?: number
    source_counts?: Record<string, number>
    source_errors?: Record<string, string>
    raw_output_paths?: string[]
    normalized_output_paths?: string[]
    normalization_failed_paths?: string[]
    retry_normalized_output_paths?: string[]
    retry_failed_paths?: string[]
    normalization_failed_count?: number
    retry_record_count?: number
    retry_failed_count?: number
    llm_concurrency?: number
    persist_to_db?: boolean
    persisted_count?: number
    storage_receipt?: StorageReceipt
    storage_result?: {
      enabled?: boolean
      status: string
      reason?: string
      record_count?: number
      [key: string]: unknown
    }
    normalization_failed_counts?: Record<string, number>
    retry_failed_counts?: Record<string, number>
  }
  request?: {
    task_dir?: string
    raw_output_path?: string
    raw_output_paths?: string[]
    normalized_output_path?: string
    normalized_output_paths?: string[]
    normalization_failed_paths?: string[]
    retry_normalized_output_paths?: string[]
    retry_failed_paths?: string[]
    sources?: LlmUpdateSource[]
    per_source_limit?: number
    persist_to_db?: boolean
  }
  logs: LlmUpdateLog[]
  error?: string | null
  created_at: string
  updated_at: string
}

export async function createLlmUpdateTask(payload: LlmUpdatePayload): Promise<LlmUpdateTask> {
  return mockOrRequest<LlmUpdateTask>(async () => {
    await wait(300)
    const now = new Date().toISOString()
    const taskId = `llm_update_${Date.now()}`
    const sources = payload.sources?.length ? payload.sources : [payload.source ?? 'ncss']
    mockPersistenceByTask.set(taskId, payload.persist_to_db ?? true)
    return {
      task_id: taskId,
      id: taskId,
      type: 'llm_update',
      status: 'running',
      stage: 'crawling',
      progress: 12,
      message: `Mock ${sources.length} source JD update task created.`,
      result: {},
      request: {
        task_dir: `Data/${taskId}`,
        raw_output_path: sources.length === 1 ? `Data/${taskId}/raw/${sources[0]}_raw_jobs.txt` : `Data/${taskId}/raw`,
        raw_output_paths: sources.map((source) => `Data/${taskId}/raw/${source}_raw_jobs.txt`),
        normalized_output_path: `Data/${taskId}/normalized/normalized_jds.json`,
        normalized_output_paths: sources.map((source) => `Data/${taskId}/normalized/${source}_normalized_jds.json`),
        normalization_failed_paths: sources.map((source) => `Data/${taskId}/failed/${source}_normalization_failed_jds.jsonl`),
        retry_normalized_output_paths: sources.map((source) => `Data/${taskId}/retry/${source}_retry_normalized_jds.json`),
        retry_failed_paths: sources.map((source) => `Data/${taskId}/failed/${source}_retry_failed_jds.jsonl`),
        sources,
        per_source_limit: payload.per_source_limit ?? 10,
        persist_to_db: payload.persist_to_db ?? true,
      },
      logs: [{ id: 'mock_log_1', level: 'info', message: 'Mock: crawler started.', created_at: now }],
      created_at: now,
      updated_at: now,
    }
  }, async () => apiPost<LlmUpdateTask>('/llm-updates/tasks', payload))
}

export async function getLlmUpdateTask(taskId: string): Promise<LlmUpdateTask> {
  return mockOrRequest<LlmUpdateTask>(async () => {
    await wait(240)
    const now = new Date().toISOString()
    const persistToDb = mockPersistenceByTask.get(taskId) ?? true
    return {
      task_id: taskId,
      id: taskId,
      type: 'llm_update',
      status: 'success',
      stage: 'completed',
      progress: 100,
      message: 'Mock LLM update completed.',
      result: {
        task_dir: `Data/${taskId}`,
        raw_output_path: `Data/${taskId}/raw`,
        raw_output_paths: [`Data/${taskId}/raw/ncss_raw_jobs.txt`],
        normalized_output_path: `Data/${taskId}/normalized/normalized_jds.json`,
        normalized_output_paths: [`Data/${taskId}/normalized/ncss_normalized_jds.json`],
        normalization_failed_paths: [`Data/${taskId}/failed/ncss_normalization_failed_jds.jsonl`],
        retry_normalized_output_paths: [`Data/${taskId}/retry/ncss_retry_normalized_jds.json`],
        retry_failed_paths: [`Data/${taskId}/failed/ncss_retry_failed_jds.jsonl`],
        cleaned_output_path: `Data/${taskId}/cleaned/cleaned_jds.json`,
        deduplicated_output_path: `Data/${taskId}/governed/deduplicated_jds.json`,
        freshness_output_path: `Data/${taskId}/governed/freshness_scored_jds.json`,
        internal_governed_output_path: `Data/${taskId}/governed/_internal_governed_records.json`,
        final_output_path: `Data/${taskId}/governed/governed_jds.json`,
        governed_output_path: `Data/${taskId}/governed/governed_jds.json`,
        governed_records_output_path: `Data/${taskId}/governed/governed_jd_records.json`,
        knowledge_graph_output_path: `Data/${taskId}/graph/job_knowledge_graph.json`,
        knowledge_graph_output_paths: [`Data/${taskId}/graph/job_knowledge_graph.json`],
        report_output_path: `Data/${taskId}/reports/governance_report.json`,
        source_count: 11,
        per_source_limit: 10,
        target_record_count: 110,
        source_counts: {
          ncss: 10,
          bytedance: 10,
          tencent: 10,
          jingdong: 10,
          baidu: 10,
          meituan: 10,
          xiaomi: 10,
          alibaba: 10,
          netease: 10,
          kuaishou: 10,
          huawei: 10,
        },
        normalization_failed_count: 3,
        retry_record_count: 2,
        retry_failed_count: 1,
        persist_to_db: persistToDb,
        persisted_count: persistToDb ? 110 : 0,
        storage_receipt: demoStorageReceipt(taskId, persistToDb, 110),
        storage_result: persistToDb
          ? { enabled: true, status: 'success', normalized_jd_count: 110 }
          : { enabled: false, status: 'skipped', reason: 'persist_to_db=false' },
      },
      logs: [
        { id: 'mock_log_1', level: 'info', message: 'Mock: crawler started.', created_at: now },
        { id: 'mock_log_2', level: 'info', message: 'Mock: normalizer completed.', created_at: now },
      ],
      created_at: now,
      updated_at: now,
    }
  }, async () => apiGet<LlmUpdateTask>(`/llm-updates/tasks/${taskId}`))
}
