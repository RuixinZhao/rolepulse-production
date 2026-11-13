-- Internal audit relations and bounded candidate indexes for Evidence governance.
-- This does not change the public knowledge-graph Evidence contract.

CREATE TABLE IF NOT EXISTS core.evidence_duplicate_relations (
  relation_id TEXT PRIMARY KEY,
  dataset_id TEXT NOT NULL REFERENCES core.datasets(dataset_id) ON DELETE CASCADE,
  record_source_document_id TEXT NOT NULL REFERENCES core.source_documents(source_document_id) ON DELETE CASCADE,
  matched_source_document_id TEXT NOT NULL REFERENCES core.source_documents(source_document_id) ON DELETE CASCADE,
  primary_source_document_id TEXT REFERENCES core.source_documents(source_document_id) ON DELETE SET NULL,
  relation_type TEXT NOT NULL CHECK (relation_type IN (
    'EXACT_DUPLICATE',
    'NEAR_DUPLICATE',
    'CROSS_SOURCE_REPOST',
    'CONTENT_REUSE',
    'TEMPLATE_REUSE',
    'DERIVED_SOURCE'
  )),
  final_score NUMERIC(6,4) CHECK (final_score IS NULL OR (final_score >= 0 AND final_score <= 1)),
  reason_code TEXT NOT NULL,
  independence_cluster_id TEXT REFERENCES core.evidence_clusters(cluster_id) ON DELETE SET NULL,
  probable_direction TEXT,
  detector_stage TEXT NOT NULL,
  detector_version TEXT NOT NULL,
  evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (record_source_document_id <> matched_source_document_id)
);

CREATE INDEX IF NOT EXISTS idx_evidence_duplicate_relations_dataset
  ON core.evidence_duplicate_relations(dataset_id, relation_type);

CREATE INDEX IF NOT EXISTS idx_evidence_duplicate_relations_record
  ON core.evidence_duplicate_relations(record_source_document_id);

CREATE INDEX IF NOT EXISTS idx_evidence_duplicate_relations_matched
  ON core.evidence_duplicate_relations(matched_source_document_id);

CREATE INDEX IF NOT EXISTS idx_source_documents_evidence_candidates
  ON core.source_documents(source_layer, crawled_at DESC)
  WHERE source_layer = 'technology';

CREATE INDEX IF NOT EXISTS idx_source_documents_domain_crawled
  ON core.source_documents(source_domain, crawled_at DESC)
  WHERE source_domain IS NOT NULL;
