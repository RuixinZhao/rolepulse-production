BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS ops;
SET search_path TO core, ops, public;

CREATE TABLE IF NOT EXISTS core.data_sources (
  source_id TEXT PRIMARY KEY,
  taxonomy_id TEXT,
  source_name TEXT NOT NULL,
  source_type TEXT NOT NULL,
  source_mode TEXT NOT NULL DEFAULT 'static' CHECK (source_mode IN ('dynamic', 'static')),
  source_layer TEXT NOT NULL DEFAULT 'platform' CHECK (source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload')),
  source_domain TEXT,
  base_url TEXT,
  compliance_status TEXT NOT NULL DEFAULT 'unknown',
  crawler_name TEXT,
  parser_version TEXT,
  refresh_policy TEXT,
  crawl_frequency_days INTEGER CHECK (crawl_frequency_days IS NULL OR crawl_frequency_days >= 0),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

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

ALTER TABLE core.data_sources
  ADD CONSTRAINT fk_data_sources_taxonomy
  FOREIGN KEY (taxonomy_id)
  REFERENCES core.source_taxonomy_nodes(taxonomy_id)
  ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS core.datasets (
  dataset_id TEXT PRIMARY KEY,
  source_id TEXT REFERENCES core.data_sources(source_id) ON DELETE SET NULL,
  taxonomy_id TEXT REFERENCES core.source_taxonomy_nodes(taxonomy_id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  source_type TEXT NOT NULL,
  source_mode TEXT NOT NULL DEFAULT 'static' CHECK (source_mode IN ('dynamic', 'static')),
  source_layer TEXT CHECK (source_layer IS NULL OR source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload')),
  file_name TEXT,
  file_type TEXT,
  file_size_bytes BIGINT,
  record_count INTEGER NOT NULL DEFAULT 0 CHECK (record_count >= 0),
  status TEXT NOT NULL DEFAULT 'uploaded',
  raw_records JSONB,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ops.ingestion_tasks (
  task_id TEXT PRIMARY KEY,
  task_type TEXT NOT NULL,
  dataset_id TEXT REFERENCES core.datasets(dataset_id) ON DELETE SET NULL,
  parent_task_id TEXT REFERENCES ops.ingestion_tasks(task_id) ON DELETE SET NULL,
  status TEXT NOT NULL CHECK (status IN ('pending', 'running', 'success', 'failed', 'cancelled')),
  stage TEXT,
  progress INTEGER NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 100),
  message TEXT,
  total_records INTEGER NOT NULL DEFAULT 0 CHECK (total_records >= 0),
  processed_records INTEGER NOT NULL DEFAULT 0 CHECK (processed_records >= 0),
  options JSONB NOT NULL DEFAULT '{}'::jsonb,
  result JSONB NOT NULL DEFAULT '{}'::jsonb,
  error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS ops.task_events (
  event_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id TEXT NOT NULL REFERENCES ops.ingestion_tasks(task_id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  stage TEXT,
  progress INTEGER CHECK (progress IS NULL OR (progress >= 0 AND progress <= 100)),
  processed_records INTEGER,
  total_records INTEGER,
  message TEXT,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ops.task_logs (
  log_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES ops.ingestion_tasks(task_id) ON DELETE CASCADE,
  level TEXT NOT NULL,
  stage TEXT,
  message TEXT NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ops.artifacts (
  artifact_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id TEXT REFERENCES ops.ingestion_tasks(task_id) ON DELETE SET NULL,
  dataset_id TEXT REFERENCES core.datasets(dataset_id) ON DELETE SET NULL,
  artifact_type TEXT NOT NULL,
  storage_uri TEXT NOT NULL,
  storage_backend TEXT NOT NULL DEFAULT 'local_file',
  sha256 TEXT,
  file_size_bytes BIGINT,
  record_count INTEGER,
  media_type TEXT,
  schema_version TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (storage_uri)
);

CREATE TABLE IF NOT EXISTS core.source_documents (
  source_document_id TEXT PRIMARY KEY,
  dataset_id TEXT REFERENCES core.datasets(dataset_id) ON DELETE CASCADE,
  source_id TEXT REFERENCES core.data_sources(source_id) ON DELETE SET NULL,
  taxonomy_id TEXT REFERENCES core.source_taxonomy_nodes(taxonomy_id) ON DELETE SET NULL,
  source_mode TEXT NOT NULL DEFAULT 'static' CHECK (source_mode IN ('dynamic', 'static')),
  source_layer TEXT CHECK (source_layer IS NULL OR source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload')),
  source_name TEXT,
  source_domain TEXT,
  source_url TEXT,
  normalized_source_url TEXT,
  source_job_key TEXT,
  platform_job_id TEXT,
  company_name TEXT,
  job_title TEXT,
  published_at DATE,
  crawled_at TIMESTAMPTZ,
  date_confidence TEXT,
  raw_hash TEXT,
  normalized_hash TEXT,
  content_hash TEXT,
  raw_text TEXT,
  raw_snapshot_artifact_id UUID REFERENCES ops.artifacts(artifact_id) ON DELETE SET NULL,
  compliance_status TEXT NOT NULL DEFAULT 'unknown',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.source_document_taxonomies (
  source_document_id TEXT NOT NULL REFERENCES core.source_documents(source_document_id) ON DELETE CASCADE,
  taxonomy_id TEXT NOT NULL REFERENCES core.source_taxonomy_nodes(taxonomy_id) ON DELETE CASCADE,
  relation_type TEXT NOT NULL CHECK (relation_type IN ('primary', 'platform', 'technology', 'leading_company', 'dynamic_topic')),
  confidence NUMERIC(6,4) NOT NULL DEFAULT 1 CHECK (confidence >= 0 AND confidence <= 1),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (source_document_id, taxonomy_id, relation_type)
);

CREATE TABLE IF NOT EXISTS core.normalized_jds (
  record_id TEXT PRIMARY KEY,
  source_document_id TEXT REFERENCES core.source_documents(source_document_id) ON DELETE SET NULL,
  dataset_id TEXT NOT NULL REFERENCES core.datasets(dataset_id) ON DELETE CASCADE,
  source_task_id TEXT REFERENCES ops.ingestion_tasks(task_id) ON DELETE SET NULL,
  taxonomy_id TEXT REFERENCES core.source_taxonomy_nodes(taxonomy_id) ON DELETE SET NULL,
  source_mode TEXT NOT NULL DEFAULT 'static' CHECK (source_mode IN ('dynamic', 'static')),
  source_layer TEXT CHECK (source_layer IS NULL OR source_layer IN ('dynamic_source', 'platform', 'technology', 'leading_company', 'manual_upload')),
  source_name TEXT,
  source_domain TEXT,
  source_url TEXT,
  normalized_source_url TEXT,
  source_job_key TEXT,
  company_name TEXT,
  normalized_company_name TEXT,
  company_group TEXT,
  company_normalization_method TEXT,
  company_normalization_confidence NUMERIC(5,4),
  platform_job_id TEXT,
  job_title TEXT NOT NULL,
  normalized_title TEXT,
  recruitment_type TEXT,
  city TEXT,
  province TEXT,
  normalized_city TEXT,
  district TEXT,
  location_type TEXT,
  location_confidence NUMERIC(5,4),
  locations JSONB NOT NULL DEFAULT '[]'::jsonb,
  salary TEXT,
  salary_min NUMERIC(12,2),
  salary_max NUMERIC(12,2),
  salary_period TEXT,
  salary_is_negotiable BOOLEAN NOT NULL DEFAULT false,
  normalized_salary TEXT,
  salary_confidence NUMERIC(5,4),
  industry TEXT,
  job_category TEXT,
  domain TEXT,
  published_at DATE,
  crawled_at TIMESTAMPTZ,
  date_confidence TEXT,
  responsibilities JSONB NOT NULL DEFAULT '[]'::jsonb,
  requirements JSONB NOT NULL DEFAULT '[]'::jsonb,
  education TEXT,
  normalized_education TEXT,
  experience TEXT,
  experience_min_years INTEGER,
  experience_max_years INTEGER,
  experience_label TEXT,
  requirement_normalization_confidence NUMERIC(5,4),
  skills JSONB NOT NULL DEFAULT '[]'::jsonb,
  raw_text TEXT,
  normalized_text TEXT,
  raw_hash TEXT,
  normalized_hash TEXT,
  content_hash TEXT,
  simhash BIGINT,
  minhash_signature BIGINT[],
  sentence_tokens TEXT[],
  responsibility_tokens TEXT[],
  requirement_tokens TEXT[],
  paragraph_signature TEXT[],
  template_signature TEXT,
  invalid_char_count INTEGER NOT NULL DEFAULT 0,
  abnormal_text_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
  template_score NUMERIC(5,4),
  soft_noise_count INTEGER NOT NULL DEFAULT 0,
  compliance_status TEXT NOT NULL DEFAULT 'unknown',
  cleaning_status TEXT NOT NULL DEFAULT 'valid',
  duplicate_group_id TEXT,
  discard_reason TEXT,
  quality_score NUMERIC(5,4),
  is_recruitment_agency BOOLEAN NOT NULL DEFAULT false,
  source_independence_weight NUMERIC(6,4) NOT NULL DEFAULT 1,
  source_cluster_key TEXT,
  history_key TEXT,
  history_version_number INTEGER NOT NULL DEFAULT 1,
  previous_record_id TEXT REFERENCES core.normalized_jds(record_id) ON DELETE SET NULL,
  next_record_id TEXT,
  is_latest_version BOOLEAN NOT NULL DEFAULT true,
  raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.cleaning_reports (
  report_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES ops.ingestion_tasks(task_id) ON DELETE CASCADE,
  dataset_id TEXT NOT NULL REFERENCES core.datasets(dataset_id) ON DELETE CASCADE,
  raw_count INTEGER NOT NULL DEFAULT 0,
  invalid_format_count INTEGER NOT NULL DEFAULT 0,
  exact_duplicate_count INTEGER NOT NULL DEFAULT 0,
  near_duplicate_count INTEGER NOT NULL DEFAULT 0,
  template_count INTEGER NOT NULL DEFAULT 0,
  expired_count INTEGER NOT NULL DEFAULT 0,
  soft_noise_count INTEGER NOT NULL DEFAULT 0,
  valid_count INTEGER NOT NULL DEFAULT 0,
  independent_evidence_cluster_count INTEGER NOT NULL DEFAULT 0,
  source_stats JSONB NOT NULL DEFAULT '[]'::jsonb,
  time_window_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
  history_version_count INTEGER NOT NULL DEFAULT 0,
  recruitment_agency_count INTEGER NOT NULL DEFAULT 0,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.duplicate_clusters (
  group_id TEXT PRIMARY KEY,
  report_id TEXT REFERENCES core.cleaning_reports(report_id) ON DELETE CASCADE,
  dataset_id TEXT NOT NULL REFERENCES core.datasets(dataset_id) ON DELETE CASCADE,
  duplicate_type TEXT NOT NULL,
  similarity NUMERIC(6,4) NOT NULL CHECK (similarity >= 0 AND similarity <= 1),
  primary_record_id TEXT REFERENCES core.normalized_jds(record_id) ON DELETE SET NULL,
  reason TEXT,
  source_domains TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  company_names TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.duplicate_cluster_members (
  group_id TEXT NOT NULL REFERENCES core.duplicate_clusters(group_id) ON DELETE CASCADE,
  record_id TEXT NOT NULL REFERENCES core.normalized_jds(record_id) ON DELETE CASCADE,
  member_role TEXT NOT NULL DEFAULT 'duplicate',
  similarity_to_primary NUMERIC(6,4),
  reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (group_id, record_id)
);

CREATE TABLE IF NOT EXISTS core.evidence_clusters (
  cluster_id TEXT PRIMARY KEY,
  dataset_id TEXT NOT NULL REFERENCES core.datasets(dataset_id) ON DELETE CASCADE,
  report_id TEXT REFERENCES core.cleaning_reports(report_id) ON DELETE SET NULL,
  source_cluster_key TEXT NOT NULL,
  primary_record_id TEXT REFERENCES core.normalized_jds(record_id) ON DELETE SET NULL,
  record_count INTEGER NOT NULL DEFAULT 0,
  independent_source_count INTEGER NOT NULL DEFAULT 0,
  independent_company_count INTEGER NOT NULL DEFAULT 0,
  independence_weight NUMERIC(6,4) NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'active',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.evidence_items (
  evidence_id TEXT PRIMARY KEY CHECK (evidence_id ~ '^ev_[a-z0-9_]+$'),
  evidence_cluster_id TEXT REFERENCES core.evidence_clusters(cluster_id) ON DELETE SET NULL,
  source_document_id TEXT REFERENCES core.source_documents(source_document_id) ON DELETE SET NULL,
  record_id TEXT REFERENCES core.normalized_jds(record_id) ON DELETE SET NULL,
  source_type TEXT NOT NULL CHECK (source_type IN ('jd', 'report', 'interview', 'other')),
  source_ref TEXT NOT NULL CHECK (length(trim(source_ref)) > 0),
  source_name TEXT,
  company TEXT,
  observed_at DATE NOT NULL,
  excerpt TEXT NOT NULL CHECK (length(trim(excerpt)) > 0 AND char_length(excerpt) <= 200),
  stance TEXT NOT NULL DEFAULT 'support' CHECK (stance IN ('support', 'oppose')),
  confidence NUMERIC(6,4) NOT NULL DEFAULT 0.5 CHECK (confidence >= 0 AND confidence <= 1),
  status TEXT NOT NULL DEFAULT 'active',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.knowledge_graph_snapshots (
  graph_id TEXT PRIMARY KEY CHECK (graph_id ~ '^[a-z0-9_]+_v[0-9]+$'),
  task_id TEXT REFERENCES ops.ingestion_tasks(task_id) ON DELETE SET NULL,
  dataset_id TEXT REFERENCES core.datasets(dataset_id) ON DELETE SET NULL,
  artifact_id UUID REFERENCES ops.artifacts(artifact_id) ON DELETE SET NULL,
  schema_version TEXT NOT NULL DEFAULT '2.0' CHECK (schema_version = '2.0'),
  role_id TEXT NOT NULL CHECK (role_id ~ '^role_[a-z0-9_]+$'),
  content_version INTEGER NOT NULL DEFAULT 1 CHECK (content_version >= 1),
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published')),
  effective_from DATE,
  version_meta JSONB NOT NULL DEFAULT '{}'::jsonb,
  graph_payload JSONB NOT NULL CHECK (
    graph_payload ?& ARRAY[
      'schema_version',
      'graph_id',
      'version_meta',
      'role',
      'responsibilities',
      'skills',
      'requirements',
      'prerequisites',
      'responsibility_skills',
      'related_roles',
      'evidences',
      'emerging_metrics'
    ]
  ),
  emerging_metrics JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.roles (
  role_id TEXT PRIMARY KEY CHECK (role_id ~ '^role_[a-z0-9_]+$'),
  current_graph_id TEXT REFERENCES core.knowledge_graph_snapshots(graph_id) ON DELETE SET NULL,
  node_type TEXT NOT NULL DEFAULT 'role' CHECK (node_type = 'role'),
  name TEXT NOT NULL CHECK (length(trim(name)) > 0),
  normalized_name TEXT,
  definition TEXT NOT NULL CHECK (length(trim(definition)) > 0),
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published')),
  experience_years_min INTEGER,
  experience_years_max INTEGER,
  education_min TEXT CHECK (education_min IS NULL OR education_min IN ('none', 'associate', 'bachelor', 'master', 'phd')),
  industries TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (
    experience_years_min IS NULL
    OR experience_years_max IS NULL
    OR experience_years_max >= experience_years_min
  )
);

CREATE TABLE IF NOT EXISTS core.role_versions (
  role_version_id TEXT PRIMARY KEY,
  role_id TEXT NOT NULL REFERENCES core.roles(role_id) ON DELETE CASCADE,
  graph_id TEXT REFERENCES core.knowledge_graph_snapshots(graph_id) ON DELETE SET NULL,
  content_version INTEGER NOT NULL CHECK (content_version >= 1),
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published')),
  based_on_version_id TEXT REFERENCES core.role_versions(role_version_id) ON DELETE SET NULL,
  based_on_graph_id TEXT REFERENCES core.knowledge_graph_snapshots(graph_id) ON DELETE SET NULL,
  effective_from DATE,
  change_summary JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(change_summary) = 'array'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (role_id, content_version)
);

CREATE TABLE IF NOT EXISTS core.skills (
  skill_id TEXT PRIMARY KEY CHECK (skill_id ~ '^skill_[a-z0-9_]+$'),
  node_type TEXT NOT NULL DEFAULT 'skill' CHECK (node_type = 'skill'),
  name TEXT NOT NULL CHECK (length(trim(name)) > 0),
  aliases TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  category TEXT NOT NULL CHECK (category IN ('programming_language', 'framework', 'tool', 'foundation', 'domain', 'soft_skill')),
  skill_type TEXT,
  alignment_status TEXT NOT NULL DEFAULT 'candidate',
  confidence NUMERIC(6,4),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.responsibilities (
  responsibility_id TEXT PRIMARY KEY CHECK (responsibility_id ~ '^resp_[a-z0-9_]+$'),
  role_id TEXT NOT NULL REFERENCES core.roles(role_id) ON DELETE CASCADE,
  node_type TEXT NOT NULL DEFAULT 'responsibility' CHECK (node_type = 'responsibility'),
  name TEXT NOT NULL CHECK (length(trim(name)) > 0),
  description TEXT NOT NULL CHECK (length(trim(description)) > 0),
  evidence_ids TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.role_skill_requirements (
  requirement_id TEXT PRIMARY KEY CHECK (requirement_id ~ '^req_[a-z0-9_]+$'),
  role_version_id TEXT NOT NULL REFERENCES core.role_versions(role_version_id) ON DELETE CASCADE,
  role_id TEXT NOT NULL REFERENCES core.roles(role_id) ON DELETE CASCADE,
  skill_id TEXT NOT NULL REFERENCES core.skills(skill_id) ON DELETE CASCADE,
  required_level INTEGER NOT NULL CHECK (required_level BETWEEN 1 AND 4),
  requirement_type TEXT NOT NULL DEFAULT 'required' CHECK (requirement_type IN ('required', 'optional')),
  weight NUMERIC(6,4) NOT NULL DEFAULT 0.5 CHECK (weight >= 0 AND weight <= 1),
  evidence_ids TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  audit_status TEXT NOT NULL DEFAULT 'pending',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (role_version_id, role_id, skill_id)
);

CREATE TABLE IF NOT EXISTS core.responsibility_skills (
  responsibility_skill_id TEXT PRIMARY KEY CHECK (responsibility_skill_id ~ '^rs_[a-z0-9_]+$'),
  responsibility_id TEXT NOT NULL REFERENCES core.responsibilities(responsibility_id) ON DELETE CASCADE,
  skill_id TEXT NOT NULL REFERENCES core.skills(skill_id) ON DELETE CASCADE,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (responsibility_id, skill_id)
);

CREATE TABLE IF NOT EXISTS core.skill_prerequisites (
  prerequisite_id TEXT PRIMARY KEY CHECK (prerequisite_id ~ '^pre_[a-z0-9_]+$'),
  from_skill_id TEXT NOT NULL REFERENCES core.skills(skill_id) ON DELETE CASCADE,
  to_skill_id TEXT NOT NULL REFERENCES core.skills(skill_id) ON DELETE CASCADE,
  evidence_ids TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (from_skill_id <> to_skill_id),
  UNIQUE (from_skill_id, to_skill_id)
);

CREATE TABLE IF NOT EXISTS core.related_roles (
  related_role_id TEXT PRIMARY KEY CHECK (related_role_id ~ '^rel_[a-z0-9_]+$'),
  from_role_id TEXT NOT NULL REFERENCES core.roles(role_id) ON DELETE CASCADE,
  to_role_id TEXT NOT NULL CHECK (to_role_id ~ '^role_[a-z0-9_]+$'),
  relation_type TEXT NOT NULL CHECK (relation_type IN ('similar_to', 'transition_to', 'evolved_from')),
  similarity NUMERIC(6,4) CHECK (similarity IS NULL OR (similarity >= 0 AND similarity <= 1)),
  note TEXT NOT NULL DEFAULT '',
  evidence_ids TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (from_role_id, to_role_id, relation_type)
);

CREATE TABLE IF NOT EXISTS core.graph_nodes (
  graph_id TEXT NOT NULL REFERENCES core.knowledge_graph_snapshots(graph_id) ON DELETE CASCADE,
  node_id TEXT NOT NULL,
  node_type TEXT NOT NULL,
  name TEXT NOT NULL,
  status TEXT,
  confidence NUMERIC(6,4),
  importance NUMERIC(6,4),
  properties JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (graph_id, node_id)
);

CREATE TABLE IF NOT EXISTS core.graph_edges (
  graph_id TEXT NOT NULL REFERENCES core.knowledge_graph_snapshots(graph_id) ON DELETE CASCADE,
  edge_id TEXT NOT NULL,
  source_node_id TEXT NOT NULL,
  target_node_id TEXT NOT NULL,
  edge_type TEXT NOT NULL,
  confidence NUMERIC(6,4),
  importance NUMERIC(6,4),
  evidence_ids TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  properties JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (graph_id, edge_id)
);

CREATE TABLE IF NOT EXISTS ops.llm_runs (
  llm_run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id TEXT REFERENCES ops.ingestion_tasks(task_id) ON DELETE SET NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  base_url TEXT,
  prompt_version TEXT,
  input_artifact_id UUID REFERENCES ops.artifacts(artifact_id) ON DELETE SET NULL,
  output_artifact_id UUID REFERENCES ops.artifacts(artifact_id) ON DELETE SET NULL,
  input_count INTEGER NOT NULL DEFAULT 0,
  success_count INTEGER NOT NULL DEFAULT 0,
  failure_count INTEGER NOT NULL DEFAULT 0,
  max_retries INTEGER,
  timeout_seconds INTEGER,
  token_usage JSONB NOT NULL DEFAULT '{}'::jsonb,
  issues JSONB NOT NULL DEFAULT '[]'::jsonb,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS ops.audit_logs (
  audit_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_id TEXT,
  actor_role TEXT,
  action TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id TEXT NOT NULL,
  before_payload JSONB,
  after_payload JSONB,
  reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_datasets_status_created ON core.datasets(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_data_sources_taxonomy ON core.data_sources(taxonomy_id, source_mode, source_layer);
CREATE INDEX IF NOT EXISTS idx_source_taxonomy_parent ON core.source_taxonomy_nodes(parent_taxonomy_id, taxonomy_level, sort_order);
CREATE INDEX IF NOT EXISTS idx_source_taxonomy_kind_level ON core.source_taxonomy_nodes(taxonomy_kind, taxonomy_level, is_active);
CREATE INDEX IF NOT EXISTS idx_tasks_status_created ON ops.ingestion_tasks(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_task_events_task_created ON ops.task_events(task_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_artifacts_task_type ON ops.artifacts(task_id, artifact_type);

CREATE INDEX IF NOT EXISTS idx_source_documents_url ON core.source_documents(normalized_source_url);
CREATE INDEX IF NOT EXISTS idx_source_documents_hash ON core.source_documents(content_hash);
CREATE INDEX IF NOT EXISTS idx_source_documents_company_title ON core.source_documents(company_name, job_title);
CREATE INDEX IF NOT EXISTS idx_source_documents_taxonomy ON core.source_documents(taxonomy_id, source_mode, source_layer);
CREATE INDEX IF NOT EXISTS idx_source_document_taxonomies_taxonomy ON core.source_document_taxonomies(taxonomy_id, relation_type);

CREATE INDEX IF NOT EXISTS idx_normalized_jds_dataset_status ON core.normalized_jds(dataset_id, cleaning_status);
CREATE INDEX IF NOT EXISTS idx_normalized_jds_taxonomy ON core.normalized_jds(taxonomy_id, source_mode, source_layer);
CREATE INDEX IF NOT EXISTS idx_normalized_jds_title_trgm ON core.normalized_jds USING gin (normalized_title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_normalized_jds_company_trgm ON core.normalized_jds USING gin (normalized_company_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_normalized_jds_raw_payload ON core.normalized_jds USING gin (raw_payload jsonb_path_ops);
CREATE INDEX IF NOT EXISTS idx_normalized_jds_history_latest ON core.normalized_jds(history_key, is_latest_version);
CREATE INDEX IF NOT EXISTS idx_normalized_jds_source_cluster ON core.normalized_jds(source_cluster_key);

CREATE INDEX IF NOT EXISTS idx_duplicate_clusters_report ON core.duplicate_clusters(report_id, similarity DESC);
CREATE INDEX IF NOT EXISTS idx_duplicate_members_record ON core.duplicate_cluster_members(record_id);
CREATE INDEX IF NOT EXISTS idx_evidence_clusters_dataset ON core.evidence_clusters(dataset_id, status);
CREATE INDEX IF NOT EXISTS idx_evidence_items_cluster ON core.evidence_items(evidence_cluster_id);
CREATE INDEX IF NOT EXISTS idx_evidence_items_source_type ON core.evidence_items(source_type, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_evidence_items_excerpt_trgm ON core.evidence_items USING gin (excerpt gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_roles_name_trgm ON core.roles USING gin (name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_skills_name_trgm ON core.skills USING gin (name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_skills_category ON core.skills(category);
CREATE INDEX IF NOT EXISTS idx_requirements_role_skill ON core.role_skill_requirements(role_id, skill_id);
CREATE INDEX IF NOT EXISTS idx_requirements_type_level ON core.role_skill_requirements(requirement_type, required_level);
CREATE INDEX IF NOT EXISTS idx_skill_prerequisites_from ON core.skill_prerequisites(from_skill_id);
CREATE INDEX IF NOT EXISTS idx_skill_prerequisites_to ON core.skill_prerequisites(to_skill_id);
CREATE INDEX IF NOT EXISTS idx_related_roles_from ON core.related_roles(from_role_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_related_roles_to ON core.related_roles(to_role_id, relation_type);

CREATE INDEX IF NOT EXISTS idx_graph_nodes_type ON core.graph_nodes(graph_id, node_type);
CREATE INDEX IF NOT EXISTS idx_graph_edges_source ON core.graph_edges(graph_id, source_node_id);
CREATE INDEX IF NOT EXISTS idx_graph_edges_target ON core.graph_edges(graph_id, target_node_id);

CREATE OR REPLACE VIEW ops.v_task_recovery AS
SELECT
  task_id,
  task_type,
  dataset_id,
  status,
  stage,
  progress,
  message,
  total_records,
  processed_records,
  result,
  error,
  created_at,
  updated_at
FROM ops.ingestion_tasks;

CREATE OR REPLACE VIEW core.v_cleaning_report_summary AS
SELECT
  cr.report_id,
  cr.task_id,
  cr.dataset_id,
  d.name AS dataset_name,
  d.source_mode,
  d.source_layer,
  cr.raw_count,
  cr.valid_count,
  cr.invalid_format_count,
  cr.exact_duplicate_count,
  cr.near_duplicate_count,
  cr.template_count,
  cr.expired_count,
  cr.soft_noise_count,
  cr.independent_evidence_cluster_count,
  CASE WHEN cr.raw_count = 0 THEN 0 ELSE round(cr.valid_count::numeric / cr.raw_count, 4) END AS valid_rate,
  cr.created_at
FROM core.cleaning_reports cr
LEFT JOIN core.datasets d ON d.dataset_id = cr.dataset_id;

CREATE OR REPLACE VIEW core.v_record_evidence_trace AS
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
LEFT JOIN core.evidence_clusters ec
  ON ec.source_cluster_key = jd.source_cluster_key
LEFT JOIN core.evidence_items ei
  ON ei.record_id = jd.record_id OR ei.evidence_cluster_id = ec.cluster_id;

COMMIT;
