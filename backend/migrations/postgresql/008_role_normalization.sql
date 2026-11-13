BEGIN;

CREATE TABLE IF NOT EXISTS core.role_aliases (
  alias_id TEXT PRIMARY KEY CHECK (alias_id ~ '^alias_[a-z0-9_]+$'),
  role_id TEXT NOT NULL REFERENCES core.roles(role_id) ON DELETE CASCADE,
  alias TEXT NOT NULL CHECK (length(trim(alias)) > 0),
  normalized_alias TEXT NOT NULL CHECK (length(trim(normalized_alias)) > 0),
  source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('canonical', 'manual', 'expert', 'historical', 'rag_llm')),
  confidence NUMERIC(6,4) NOT NULL DEFAULT 1 CHECK (confidence BETWEEN 0 AND 1),
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('candidate', 'active', 'rejected')),
  taxonomy_version TEXT NOT NULL DEFAULT 'role-taxonomy-v1',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (role_id, normalized_alias, taxonomy_version)
);

CREATE TABLE IF NOT EXISTS core.jd_role_assignments (
  assignment_id TEXT PRIMARY KEY CHECK (assignment_id ~ '^assign_[a-z0-9_]+$'),
  record_id TEXT NOT NULL REFERENCES core.normalized_jds(record_id) ON DELETE CASCADE,
  role_id TEXT NOT NULL REFERENCES core.roles(role_id) ON DELETE CASCADE,
  assignment_type TEXT NOT NULL DEFAULT 'primary' CHECK (assignment_type IN ('primary', 'secondary')),
  raw_title TEXT NOT NULL,
  normalized_title TEXT NOT NULL,
  confidence NUMERIC(6,4) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  assignment_method TEXT NOT NULL CHECK (assignment_method IN ('canonical_exact', 'alias_exact', 'title_similarity', 'rag_llm', 'manual')),
  audit_status TEXT NOT NULL DEFAULT 'pending' CHECK (audit_status IN ('pending', 'approved', 'rejected')),
  rationale TEXT NOT NULL DEFAULT '',
  taxonomy_version TEXT NOT NULL DEFAULT 'role-taxonomy-v1',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (record_id, role_id, taxonomy_version)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_jd_role_primary_approved
  ON core.jd_role_assignments(record_id, taxonomy_version)
  WHERE assignment_type = 'primary' AND audit_status = 'approved';

CREATE INDEX IF NOT EXISTS idx_role_aliases_lookup
  ON core.role_aliases(normalized_alias, status, taxonomy_version);

CREATE UNIQUE INDEX IF NOT EXISTS uq_role_aliases_active_global
  ON core.role_aliases(normalized_alias, taxonomy_version)
  WHERE status = 'active';

CREATE INDEX IF NOT EXISTS idx_jd_role_assignments_role_window
  ON core.jd_role_assignments(role_id, audit_status, assignment_type, record_id);

CREATE INDEX IF NOT EXISTS idx_jd_role_assignments_review
  ON core.jd_role_assignments(audit_status, confidence DESC, created_at DESC);

COMMIT;
