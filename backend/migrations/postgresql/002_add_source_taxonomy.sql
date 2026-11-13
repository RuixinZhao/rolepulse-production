-- Add source taxonomy support for existing development databases.
-- New empty databases already receive the same structure from 001_init_jobgraph_storage.sql.

CREATE TABLE IF NOT EXISTS core.source_taxonomy_nodes (
  taxonomy_id TEXT PRIMARY KEY,
  parent_taxonomy_id TEXT REFERENCES core.source_taxonomy_nodes(taxonomy_id) ON DELETE SET NULL,
  taxonomy_name TEXT NOT NULL,
  normalized_name TEXT,
  taxonomy_kind TEXT NOT NULL CHECK (taxonomy_kind IN ('dynamic', 'static')),
  taxonomy_level TEXT NOT NULL CHECK (taxonomy_level IN ('dynamic_source', 'platform', 'technology', 'leading_company')),
  source_domain TEXT,
  base_url TEXT,
  technology_domain TEXT,
  company_name TEXT,
  is_active BOOLEAN NOT NULL DEFAULT true,
  sort_order INTEGER NOT NULL DEFAULT 0,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE core.data_sources ADD COLUMN IF NOT EXISTS taxonomy_id TEXT;
ALTER TABLE core.data_sources ADD COLUMN IF NOT EXISTS source_mode TEXT NOT NULL DEFAULT 'static';
ALTER TABLE core.data_sources ADD COLUMN IF NOT EXISTS source_layer TEXT NOT NULL DEFAULT 'platform';
ALTER TABLE core.data_sources ADD COLUMN IF NOT EXISTS refresh_policy TEXT;
ALTER TABLE core.data_sources ADD COLUMN IF NOT EXISTS crawl_frequency_days INTEGER;

ALTER TABLE core.datasets ADD COLUMN IF NOT EXISTS taxonomy_id TEXT;
ALTER TABLE core.datasets ADD COLUMN IF NOT EXISTS source_mode TEXT NOT NULL DEFAULT 'static';
ALTER TABLE core.datasets ADD COLUMN IF NOT EXISTS source_layer TEXT;

ALTER TABLE core.source_documents ADD COLUMN IF NOT EXISTS taxonomy_id TEXT;
ALTER TABLE core.source_documents ADD COLUMN IF NOT EXISTS source_mode TEXT NOT NULL DEFAULT 'static';
ALTER TABLE core.source_documents ADD COLUMN IF NOT EXISTS source_layer TEXT;

ALTER TABLE core.normalized_jds ADD COLUMN IF NOT EXISTS taxonomy_id TEXT;
ALTER TABLE core.normalized_jds ADD COLUMN IF NOT EXISTS source_mode TEXT NOT NULL DEFAULT 'static';
ALTER TABLE core.normalized_jds ADD COLUMN IF NOT EXISTS source_layer TEXT;

CREATE TABLE IF NOT EXISTS core.source_document_taxonomies (
  source_document_id TEXT NOT NULL REFERENCES core.source_documents(source_document_id) ON DELETE CASCADE,
  taxonomy_id TEXT NOT NULL REFERENCES core.source_taxonomy_nodes(taxonomy_id) ON DELETE CASCADE,
  relation_type TEXT NOT NULL CHECK (relation_type IN ('primary', 'platform', 'technology', 'leading_company', 'dynamic_topic')),
  confidence NUMERIC(6,4) NOT NULL DEFAULT 1 CHECK (confidence >= 0 AND confidence <= 1),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (source_document_id, taxonomy_id, relation_type)
);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'fk_data_sources_taxonomy'
  ) THEN
    ALTER TABLE core.data_sources
      ADD CONSTRAINT fk_data_sources_taxonomy
      FOREIGN KEY (taxonomy_id)
      REFERENCES core.source_taxonomy_nodes(taxonomy_id)
      ON DELETE SET NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('datasets_taxonomy_id_fkey', 'fk_datasets_taxonomy')
  ) THEN
    ALTER TABLE core.datasets
      ADD CONSTRAINT fk_datasets_taxonomy
      FOREIGN KEY (taxonomy_id)
      REFERENCES core.source_taxonomy_nodes(taxonomy_id)
      ON DELETE SET NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('source_documents_taxonomy_id_fkey', 'fk_source_documents_taxonomy')
  ) THEN
    ALTER TABLE core.source_documents
      ADD CONSTRAINT fk_source_documents_taxonomy
      FOREIGN KEY (taxonomy_id)
      REFERENCES core.source_taxonomy_nodes(taxonomy_id)
      ON DELETE SET NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('normalized_jds_taxonomy_id_fkey', 'fk_normalized_jds_taxonomy')
  ) THEN
    ALTER TABLE core.normalized_jds
      ADD CONSTRAINT fk_normalized_jds_taxonomy
      FOREIGN KEY (taxonomy_id)
      REFERENCES core.source_taxonomy_nodes(taxonomy_id)
      ON DELETE SET NULL;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('data_sources_source_mode_check', 'chk_data_sources_source_mode')
  ) THEN
    ALTER TABLE core.data_sources
      ADD CONSTRAINT chk_data_sources_source_mode
      CHECK (source_mode IN ('dynamic', 'static'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('data_sources_source_layer_check', 'chk_data_sources_source_layer')
  ) THEN
    ALTER TABLE core.data_sources
      ADD CONSTRAINT chk_data_sources_source_layer
      CHECK (source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('data_sources_crawl_frequency_days_check', 'chk_data_sources_crawl_frequency')
  ) THEN
    ALTER TABLE core.data_sources
      ADD CONSTRAINT chk_data_sources_crawl_frequency
      CHECK (crawl_frequency_days IS NULL OR crawl_frequency_days >= 0);
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('datasets_source_mode_check', 'chk_datasets_source_mode')
  ) THEN
    ALTER TABLE core.datasets
      ADD CONSTRAINT chk_datasets_source_mode
      CHECK (source_mode IN ('dynamic', 'static'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('datasets_source_layer_check', 'chk_datasets_source_layer')
  ) THEN
    ALTER TABLE core.datasets
      ADD CONSTRAINT chk_datasets_source_layer
      CHECK (source_layer IS NULL OR source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('source_documents_source_mode_check', 'chk_source_documents_source_mode')
  ) THEN
    ALTER TABLE core.source_documents
      ADD CONSTRAINT chk_source_documents_source_mode
      CHECK (source_mode IN ('dynamic', 'static'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('source_documents_source_layer_check', 'chk_source_documents_source_layer')
  ) THEN
    ALTER TABLE core.source_documents
      ADD CONSTRAINT chk_source_documents_source_layer
      CHECK (source_layer IS NULL OR source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('normalized_jds_source_mode_check', 'chk_normalized_jds_source_mode')
  ) THEN
    ALTER TABLE core.normalized_jds
      ADD CONSTRAINT chk_normalized_jds_source_mode
      CHECK (source_mode IN ('dynamic', 'static'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname IN ('normalized_jds_source_layer_check', 'chk_normalized_jds_source_layer')
  ) THEN
    ALTER TABLE core.normalized_jds
      ADD CONSTRAINT chk_normalized_jds_source_layer
      CHECK (source_layer IS NULL OR source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload'));
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_data_sources_taxonomy ON core.data_sources(taxonomy_id, source_mode, source_layer);
CREATE INDEX IF NOT EXISTS idx_source_taxonomy_parent ON core.source_taxonomy_nodes(parent_taxonomy_id, taxonomy_level, sort_order);
CREATE INDEX IF NOT EXISTS idx_source_taxonomy_kind_level ON core.source_taxonomy_nodes(taxonomy_kind, taxonomy_level, is_active);
CREATE INDEX IF NOT EXISTS idx_source_documents_taxonomy ON core.source_documents(taxonomy_id, source_mode, source_layer);
CREATE INDEX IF NOT EXISTS idx_source_document_taxonomies_taxonomy ON core.source_document_taxonomies(taxonomy_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_normalized_jds_taxonomy ON core.normalized_jds(taxonomy_id, source_mode, source_layer);

DROP VIEW IF EXISTS core.v_cleaning_report_summary;
DROP VIEW IF EXISTS core.v_record_evidence_trace;

CREATE VIEW core.v_cleaning_report_summary AS
SELECT
  r.report_id,
  r.task_id,
  r.dataset_id,
  d.name AS dataset_name,
  d.source_mode,
  d.source_layer,
  r.raw_count,
  r.valid_count,
  r.invalid_format_count,
  r.exact_duplicate_count,
  r.near_duplicate_count,
  r.template_count,
  r.expired_count,
  r.soft_noise_count,
  r.independent_evidence_cluster_count,
  CASE WHEN r.raw_count = 0 THEN 0 ELSE ROUND((r.valid_count::numeric / r.raw_count::numeric) * 100, 2) END AS valid_rate,
  r.created_at
FROM core.cleaning_reports r
JOIN core.datasets d ON d.dataset_id = r.dataset_id;

CREATE VIEW core.v_record_evidence_trace AS
SELECT
  jd.record_id,
  jd.dataset_id,
  jd.taxonomy_id,
  jd.source_mode,
  jd.source_layer,
  jd.normalized_title,
  jd.company_name,
  jd.cleaning_status,
  jd.duplicate_group_id,
  ec.cluster_id AS evidence_cluster_id,
  ec.independence_weight,
  ei.evidence_id,
  ei.stance,
  ei.confidence,
  ei.excerpt
FROM core.normalized_jds jd
LEFT JOIN core.evidence_clusters ec ON ec.primary_record_id = jd.record_id
LEFT JOIN core.evidence_items ei ON ei.record_id = jd.record_id;
