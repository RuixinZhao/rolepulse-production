export interface ProvenanceBatch {
  task_id: string
  kind: 'crawl' | 'upload'
  report_id: string
  dataset_id: string
  created_at: string
  raw_count: number
  valid_count: number
  invalid_format_count: number
  exact_duplicate_count: number
  near_duplicate_count: number
  template_count: number
  expired_count: number
  soft_noise_count: number
  history_version_count: number | null
}

export interface ProvenanceSource {
  source_name: string
  raw_count: number
  valid_count: number
  valid_rate: number
  domains: string[]
}

export interface ProvenanceRecord {
  record_id: string
  job_title: string | null
  normalized_title: string | null
  company_name: string | null
  normalized_company_name?: string | null
  city?: string | null
  normalized_city?: string | null
  source_name: string | null
  source_url: string | null
  published_at: string | null
  crawled_at: string | null
  updated_at: string | null
  reference_time: string | null
  reference_time_source: string | null
  freshness_status: string | null
  freshness_weight: number | null
  freshness_warnings: string[] | null
  quality_score: number | null
  cleaning_status: string | null
  compliance_status: string | null
  abnormal_text_reasons: string[] | null
  soft_noise_count: number | null
  discard_reason: string | null
  duplicate_group_id: string | null
  history_version_number: number | null
  previous_record_id: string | null
  is_latest_version: boolean | null
}

export interface ProvenanceDuplicateGroup {
  group_id: string
  duplicate_type: string | null
  relation_type: string | null
  similarity: number | null
  primary_record_id: string | null
  record_ids: string[] | null
  detection_stage: string | null
  reason: string | null
  independence_weight: number | null
  reason_code?: string | null
  evidence?: Partial<Record<'title_score' | 'full_text_score' | 'minhash_score' | 'simhash_distance', number | null>> & { identity_conflict?: boolean | null }
}

export interface ProvenanceAcquisition {
  raw_record_count: number | null
  upload_file_type: string | null
  normalization_failed_count: number | null
  retry_recovered_count: number | null
  retry_failed_count: number | null
  retry_failure_reasons?: Record<string, number>
}

export interface ProvenanceDetail extends ProvenanceBatch {
  acquisition: ProvenanceAcquisition
  source_stats: ProvenanceSource[]
  records_available: boolean
  records: ProvenanceRecord[]
  duplicate_groups: ProvenanceDuplicateGroup[]
  duplicate_stage_counts: Record<string, number> | null
  freshness_counts: Record<string, number>
  quality_signals?: {
    record_count: number
    complete_core_fields_count: number
    source_domain_count: number
    cross_source_group_count: number | null
  } | null
  raw_artifact_count: number
  has_database_export: boolean
  graph_artifact_count: number
}

export interface StorageReceipt {
  task_id: string
  status: 'verified' | 'pending' | 'not_found' | 'mismatch' | 'file_only' | 'write_failed' | 'unavailable'
  planned_count: number | null
  stored_count: number | null
  matched_count: number | null
  checked_at: string | null
  write_status?: 'committed' | 'file_only' | 'failed' | 'unknown'
  matched_record_ids?: string[]
  valid_stored_count?: number
  samples?: Array<{ record_id: string; title: string; cleaning_status: string }>
}


export interface ProvenanceExecution {
  history_candidate_count: number | null
  history_lookup_degraded: boolean | null
}

export interface DataLibraryOverview {
  jd: {
    total: number
    valid: number
    duplicate: number
    company_count: number
    source_count: number
    companies: { name: string; count: number }[]
    source_layers: { layer: string; count: number }[]
  } | null
  graphs: {
    role_count: number
    version_count: number
    published: number
    draft: number
  } | null
}
