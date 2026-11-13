-- RAG storage lives in the same PostgreSQL database as core/ops, but in its
-- own schema. This migration intentionally creates only rag.* objects.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE SCHEMA IF NOT EXISTS rag;

CREATE TABLE IF NOT EXISTS rag.settings (
  setting_key TEXT PRIMARY KEY,
  setting_value JSONB NOT NULL DEFAULT '{}'::jsonb,
  description TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rag.documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_ref TEXT NOT NULL CHECK (length(trim(source_ref)) > 0),
  source_locator TEXT,
  knowledge_type VARCHAR(64) NOT NULL CHECK (
    knowledge_type IN (
      'authoritative_standard',
      'internal_policy',
      'jd',
      'technical_evidence',
      'reference'
    )
  ),
  source_platform VARCHAR(64),
  source_object_type VARCHAR(64),
  title TEXT,
  trust_level VARCHAR(32) NOT NULL CHECK (
    trust_level IN ('authoritative', 'governed', 'reference', 'unverified')
  ),
  document_status VARCHAR(32) NOT NULL CHECK (
    document_status IN ('active', 'superseded', 'inactive', 'draft', 'parse_failed')
  ),
  retrieval_eligible BOOLEAN NOT NULL DEFAULT true,
  source_version VARCHAR(128),
  published_at TIMESTAMPTZ,
  observed_at TIMESTAMPTZ,
  effective_from TIMESTAMPTZ,
  effective_to TIMESTAMPTZ,
  content_hash VARCHAR(64),
  duplicate_cluster_id VARCHAR(128),
  independence_cluster_id VARCHAR(128),
  source_updated_at TIMESTAMPTZ,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  indexed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from),
  CHECK (
    NOT (
      trust_level = 'authoritative'
      AND knowledge_type NOT IN ('authoritative_standard', 'internal_policy')
    )
  ),
  CHECK (
    retrieval_eligible = false
    OR (
      trust_level <> 'unverified'
      AND document_status IN ('active', 'superseded', 'draft')
    )
  )
);

CREATE TABLE IF NOT EXISTS rag.chunks (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES rag.documents(id) ON DELETE CASCADE,
  chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
  section_type VARCHAR(64),
  content TEXT NOT NULL CHECK (length(trim(content)) > 0),
  retrieval_text TEXT NOT NULL CHECK (length(trim(retrieval_text)) > 0),
  content_hash VARCHAR(64) NOT NULL CHECK (length(trim(content_hash)) > 0),
  token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
  keywords TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  embedding DOUBLE PRECISION[],
  embedding_dim INTEGER CHECK (embedding_dim IS NULL OR embedding_dim > 0),
  embedding_model VARCHAR(128),
  embedding_version VARCHAR(64),
  embedding_status VARCHAR(32) NOT NULL DEFAULT 'pending' CHECK (
    embedding_status IN ('pending', 'ready', 'failed', 'skipped')
  ),
  embedding_error TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  search_vector TSVECTOR GENERATED ALWAYS AS (
    to_tsvector('simple', coalesce(retrieval_text, ''))
  ) STORED,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (document_id, chunk_index),
  CHECK (
    embedding IS NULL
    OR (
      embedding_dim IS NOT NULL
      AND array_length(embedding, 1) = embedding_dim
    )
  ),
  CHECK (
    (embedding_status = 'ready' AND embedding IS NOT NULL)
    OR embedding_status <> 'ready'
  )
);

CREATE TABLE IF NOT EXISTS rag.source_state (
  source_name TEXT PRIMARY KEY CHECK (length(trim(source_name)) > 0),
  knowledge_type VARCHAR(64) CHECK (
    knowledge_type IS NULL
    OR knowledge_type IN (
      'authoritative_standard',
      'internal_policy',
      'jd',
      'technical_evidence',
      'reference'
    )
  ),
  status VARCHAR(32) NOT NULL DEFAULT 'idle' CHECK (
    status IN ('idle', 'running', 'success', 'failed')
  ),
  last_seen_at TIMESTAMPTZ,
  last_seen_cursor JSONB NOT NULL DEFAULT '{}'::jsonb,
  last_success_at TIMESTAMPTZ,
  last_error TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rag.index_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  job_type VARCHAR(32) NOT NULL CHECK (
    job_type IN ('initial', 'incremental', 'reindex', 'invalidate')
  ),
  source_name TEXT,
  status VARCHAR(32) NOT NULL CHECK (
    status IN ('pending', 'running', 'success', 'failed', 'cancelled')
  ),
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ,
  documents_seen INTEGER NOT NULL DEFAULT 0 CHECK (documents_seen >= 0),
  documents_created INTEGER NOT NULL DEFAULT 0 CHECK (documents_created >= 0),
  documents_updated INTEGER NOT NULL DEFAULT 0 CHECK (documents_updated >= 0),
  documents_skipped INTEGER NOT NULL DEFAULT 0 CHECK (documents_skipped >= 0),
  chunks_created INTEGER NOT NULL DEFAULT 0 CHECK (chunks_created >= 0),
  chunks_deleted INTEGER NOT NULL DEFAULT 0 CHECK (chunks_deleted >= 0),
  error_message TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);

CREATE TABLE IF NOT EXISTS rag.query_audit (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  request_id TEXT,
  query_hash VARCHAR(128) NOT NULL CHECK (length(trim(query_hash)) > 0),
  query_profile VARCHAR(64) NOT NULL CHECK (
    query_profile IN (
      'schema_policy',
      'official_definition',
      'market_demand',
      'technical_trend',
      'evidence_lookup',
      'general_grounding'
    )
  ),
  requested_filters JSONB NOT NULL DEFAULT '{}'::jsonb,
  candidate_count INTEGER NOT NULL DEFAULT 0 CHECK (candidate_count >= 0),
  final_count INTEGER NOT NULL DEFAULT 0 CHECK (final_count >= 0),
  retrieved_document_ids UUID[] NOT NULL DEFAULT ARRAY[]::UUID[],
  retrieved_chunk_ids UUID[] NOT NULL DEFAULT ARRAY[]::UUID[],
  used_source_refs TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  retrieval_scores JSONB NOT NULL DEFAULT '[]'::jsonb,
  independent_source_count INTEGER NOT NULL DEFAULT 0 CHECK (independent_source_count >= 0),
  answerability_status VARCHAR(32) NOT NULL CHECK (
    answerability_status IN ('sufficient', 'partial', 'insufficient')
  ),
  validation_status VARCHAR(32) NOT NULL DEFAULT 'not_validated' CHECK (
    validation_status IN ('not_validated', 'passed', 'failed')
  ),
  warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
  model_name VARCHAR(128),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_documents_source_version
  ON rag.documents(source_ref, COALESCE(source_version, ''));

CREATE INDEX IF NOT EXISTS idx_rag_documents_type_trust_eligible
  ON rag.documents(knowledge_type, trust_level, retrieval_eligible);

CREATE INDEX IF NOT EXISTS idx_rag_documents_status_effective
  ON rag.documents(document_status, effective_from, effective_to);

CREATE INDEX IF NOT EXISTS idx_rag_documents_source_ref
  ON rag.documents(source_ref);

CREATE INDEX IF NOT EXISTS idx_rag_documents_source_platform
  ON rag.documents(source_platform, source_object_type);

CREATE INDEX IF NOT EXISTS idx_rag_documents_published_observed
  ON rag.documents(published_at DESC, observed_at DESC);

CREATE INDEX IF NOT EXISTS idx_rag_documents_duplicate_cluster
  ON rag.documents(duplicate_cluster_id)
  WHERE duplicate_cluster_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_rag_documents_independence_cluster
  ON rag.documents(independence_cluster_id)
  WHERE independence_cluster_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_rag_documents_metadata
  ON rag.documents USING gin (metadata jsonb_path_ops);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_document
  ON rag.chunks(document_id, chunk_index);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_content_hash
  ON rag.chunks(content_hash);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_section_type
  ON rag.chunks(section_type);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_keywords
  ON rag.chunks USING gin (keywords);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_search_vector
  ON rag.chunks USING gin (search_vector);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_model
  ON rag.chunks(embedding_model, embedding_version, embedding_status);

CREATE INDEX IF NOT EXISTS idx_rag_index_jobs_source_status
  ON rag.index_jobs(source_name, status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_rag_query_audit_profile_created
  ON rag.query_audit(query_profile, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_rag_query_audit_request
  ON rag.query_audit(request_id)
  WHERE request_id IS NOT NULL;

CREATE OR REPLACE VIEW rag.v_retrieval_catalog AS
SELECT
  d.id AS document_id,
  c.id AS chunk_id,
  d.source_ref,
  d.source_locator,
  d.knowledge_type,
  d.source_platform,
  d.source_object_type,
  d.title,
  d.trust_level,
  d.document_status,
  d.retrieval_eligible,
  d.source_version,
  d.published_at,
  d.observed_at,
  d.effective_from,
  d.effective_to,
  d.duplicate_cluster_id,
  d.independence_cluster_id,
  c.chunk_index,
  c.section_type,
  c.content,
  c.retrieval_text,
  c.keywords,
  c.embedding_model,
  c.embedding_version,
  c.embedding_status,
  c.metadata AS chunk_metadata,
  d.metadata AS document_metadata
FROM rag.documents d
JOIN rag.chunks c ON c.document_id = d.id
WHERE d.retrieval_eligible = true
  AND d.trust_level <> 'unverified'
  AND d.document_status IN ('active', 'superseded', 'draft');

CREATE OR REPLACE VIEW rag.v_health_summary AS
SELECT
  (SELECT count(*) FROM rag.documents) AS document_count,
  (SELECT count(*) FROM rag.documents WHERE retrieval_eligible = true) AS retrieval_eligible_document_count,
  (SELECT count(*) FROM rag.chunks) AS chunk_count,
  (SELECT count(*) FROM rag.chunks WHERE embedding_status = 'ready') AS embedded_chunk_count,
  (
    SELECT count(*)
    FROM pg_available_extensions
    WHERE name = 'vector'
  ) AS available_pgvector_extension_count;

INSERT INTO rag.settings (setting_key, setting_value, description)
VALUES
  (
    'storage_mode',
    '{"database": "same-db", "schema": "rag", "vector_storage": "double_precision_array"}'::jsonb,
    'RAG storage is logically isolated in the existing PostgreSQL database.'
  ),
  (
    'query_profiles',
    '["schema_policy", "official_definition", "market_demand", "technical_trend", "evidence_lookup", "general_grounding"]'::jsonb,
    'Supported retrieval profiles for the unified RAG layer.'
  ),
  (
    'knowledge_types',
    '["authoritative_standard", "internal_policy", "jd", "technical_evidence", "reference"]'::jsonb,
    'Knowledge source categories admitted by the first RAG version.'
  )
ON CONFLICT (setting_key) DO NOTHING;

COMMIT;
