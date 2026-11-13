import type { DataLibraryOverview, ProvenanceDetail, StorageReceipt } from '@/types/dataProvenance'

export const demoLibraryOverview: DataLibraryOverview = {
  jd: {
    total: 480,
    valid: 312,
    duplicate: 141,
    company_count: 53,
    source_count: 13,
    source_layers: [
      { layer: 'leading_company', count: 282 },
      { layer: 'manual_upload', count: 138 },
      { layer: 'platform', count: 60 },
    ],
    companies: [
      { name: '示例企业', count: 74 },
      { name: '示例研发中心', count: 62 },
      { name: '示例技术公司', count: 53 },
      ...Array.from({ length: 50 }, (_, index) => ({
        name: `示例来源公司 ${index + 1}`,
        count: 5,
      })),
    ],
  },
  graphs: { role_count: 24, version_count: 31, published: 25, draft: 6 },
}

export const demoProvenance: ProvenanceDetail = {
  task_id: 'llm_update_000000000001',
  kind: 'crawl',
  report_id: 'clean_demo',
  dataset_id: 'dataset_demo',
  created_at: '2026-08-29T07:11:00Z',
  raw_count: 2,
  valid_count: 1,
  invalid_format_count: 0,
  exact_duplicate_count: 1,
  near_duplicate_count: 0,
  template_count: 0,
  expired_count: 0,
  soft_noise_count: 0,
  history_version_count: 0,
  acquisition: { raw_record_count: 3, upload_file_type: null, normalization_failed_count: 1, retry_recovered_count: 0, retry_failed_count: 1 },
  source_stats: [
    { source_name: '示例企业招聘页', raw_count: 2, valid_count: 1, valid_rate: 0.5, domains: ['example.com'] },
  ],
  records_available: true,
  quality_signals: {
    record_count: 2,
    complete_core_fields_count: 2,
    source_domain_count: 2,
    cross_source_group_count: 0,
  },
  records: ['demo_01', 'demo_02'].map((record_id, index) => ({
    record_id,
    job_title: '后端开发工程师',
    normalized_title: '后端开发工程师',
    company_name: '示例企业',
    source_name: '示例企业招聘页',
    source_url: 'https://example.com/jobs/backend',
    published_at: '2026-08-25T00:00:00Z',
    crawled_at: '2026-08-29T07:00:00Z',
    updated_at: '2026-08-29T07:11:00Z',
    reference_time: '2026-08-25T00:00:00Z',
    reference_time_source: 'published_at',
    freshness_status: 'fresh',
    freshness_weight: 1,
    freshness_warnings: [],
    quality_score: index === 0 ? 0.96 : 0.8,
    cleaning_status: index === 0 ? 'valid' : 'exact_duplicate',
    compliance_status: 'public_page_collected',
    abnormal_text_reasons: [],
    soft_noise_count: 0,
    discard_reason: null,
    duplicate_group_id: 'dup_demo',
    history_version_number: 1,
    previous_record_id: null,
    is_latest_version: true,
  })),
  duplicate_groups: [{
    group_id: 'dup_demo',
    duplicate_type: 'exact_duplicate',
    relation_type: 'exact_duplicate',
    similarity: 1,
    primary_record_id: 'demo_01',
    record_ids: ['demo_01', 'demo_02'],
    detection_stage: 'batch',
    reason: '示例记录的规范化文本一致',
    independence_weight: 0,
  }],
  duplicate_stage_counts: { batch: 1 },
  freshness_counts: { fresh: 2 },
  raw_artifact_count: 1,
  has_database_export: true,
  graph_artifact_count: 1,
}


export function demoStorageReceipt(taskId: string, persist: boolean, plannedCount: number): StorageReceipt {
  return {
    task_id: taskId,
    status: persist ? 'verified' : 'file_only',
    planned_count: persist ? plannedCount : 0,
    stored_count: persist ? plannedCount : null,
    matched_count: persist ? plannedCount : null,
    checked_at: persist ? '2026-08-29T07:12:00Z' : null,
  }
}
