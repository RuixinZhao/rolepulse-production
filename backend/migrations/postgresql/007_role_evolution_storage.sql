BEGIN;

CREATE INDEX IF NOT EXISTS idx_normalized_jds_evolution_window
  ON core.normalized_jds(normalized_title, published_at DESC)
  WHERE cleaning_status = 'valid' AND is_latest_version = true;

CREATE TABLE IF NOT EXISTS core.evolution_runs (
  run_id TEXT PRIMARY KEY CHECK (run_id ~ '^evo_run_[a-z0-9_]+$'),
  role_id TEXT NOT NULL CHECK (role_id ~ '^role_[a-z0-9_]+$'),
  algorithm_version TEXT NOT NULL,
  window_days INTEGER NOT NULL CHECK (window_days > 0),
  previous_window_start DATE,
  previous_window_end DATE,
  current_window_start DATE,
  current_window_end DATE,
  matched_record_count INTEGER NOT NULL DEFAULT 0,
  previous_effective_jd_count NUMERIC(12,4) NOT NULL DEFAULT 0,
  current_effective_jd_count NUMERIC(12,4) NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK (status IN ('candidate', 'insufficient_signal', 'approved', 'rejected')),
  review_required BOOLEAN NOT NULL DEFAULT true,
  parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
  summary JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  reviewed_at TIMESTAMPTZ,
  reviewed_by TEXT
);

CREATE TABLE IF NOT EXISTS core.role_evolution_events (
  event_id TEXT PRIMARY KEY CHECK (event_id ~ '^evo_event_[a-z0-9_]+$'),
  run_id TEXT NOT NULL REFERENCES core.evolution_runs(run_id) ON DELETE CASCADE,
  role_id TEXT NOT NULL CHECK (role_id ~ '^role_[a-z0-9_]+$'),
  skill_id TEXT NOT NULL CHECK (skill_id ~ '^skill_[a-z0-9_]+$'),
  skill_name TEXT NOT NULL,
  change_kind TEXT NOT NULL CHECK (change_kind IN ('add', 'remove', 'enhance', 'decrease')),
  weight_before NUMERIC(6,4) NOT NULL CHECK (weight_before BETWEEN 0 AND 1),
  weight_after NUMERIC(6,4) NOT NULL CHECK (weight_after BETWEEN 0 AND 1),
  confidence NUMERIC(6,4) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  independent_company_count INTEGER NOT NULL DEFAULT 0,
  evidence_count INTEGER NOT NULL DEFAULT 0,
  audit_status TEXT NOT NULL DEFAULT 'pending' CHECK (audit_status IN ('pending', 'approved', 'rejected')),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS core.role_evolution_event_evidences (
  event_id TEXT NOT NULL REFERENCES core.role_evolution_events(event_id) ON DELETE CASCADE,
  record_id TEXT NOT NULL REFERENCES core.normalized_jds(record_id) ON DELETE CASCADE,
  evidence_id TEXT REFERENCES core.evidence_items(evidence_id) ON DELETE SET NULL,
  contribution_weight NUMERIC(8,6),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (event_id, record_id)
);

CREATE INDEX IF NOT EXISTS idx_evolution_runs_role_created
  ON core.evolution_runs(role_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_role_evolution_events_role_status
  ON core.role_evolution_events(role_id, audit_status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_role_evolution_event_evidences_record
  ON core.role_evolution_event_evidences(record_id);

COMMIT;
