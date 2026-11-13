-- Align graph-facing tables with docs/KNOWLEDGE_GRAPH_SCHEMA(1).md.
-- This migration is intentionally backfill-first so existing development data can survive stricter constraints.

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'core'
      AND table_name = 'evidence_items'
      AND column_name = 'company_name'
  ) AND NOT EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'core'
      AND table_name = 'evidence_items'
      AND column_name = 'company'
  ) THEN
    ALTER TABLE core.evidence_items RENAME COLUMN company_name TO company;
  END IF;
END $$;

ALTER TABLE core.evidence_items ADD COLUMN IF NOT EXISTS company TEXT;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'core'
      AND table_name = 'evidence_items'
      AND column_name = 'company_name'
  ) THEN
    UPDATE core.evidence_items
    SET company = COALESCE(company, company_name);
  END IF;
END $$;

UPDATE core.evidence_items
SET
  source_type = CASE WHEN source_type IN ('jd', 'report', 'interview', 'other') THEN source_type ELSE 'jd' END,
  source_ref = COALESCE(NULLIF(trim(source_ref), ''), record_id, source_document_id, evidence_id),
  observed_at = COALESCE(observed_at, CURRENT_DATE),
  excerpt = left(COALESCE(NULLIF(trim(excerpt), ''), evidence_id), 200),
  stance = CASE WHEN stance IN ('support', 'oppose') THEN stance ELSE 'support' END,
  confidence = LEAST(GREATEST(COALESCE(confidence, 0.5), 0), 1);

ALTER TABLE core.evidence_items ALTER COLUMN source_ref SET NOT NULL;
ALTER TABLE core.evidence_items ALTER COLUMN observed_at SET NOT NULL;
ALTER TABLE core.evidence_items DROP COLUMN IF EXISTS company_name;
ALTER TABLE core.evidence_items DROP COLUMN IF EXISTS support_type;
ALTER TABLE core.evidence_items DROP COLUMN IF EXISTS support_score;

UPDATE core.knowledge_graph_snapshots
SET
  schema_version = '2.0',
  role_id = COALESCE(NULLIF(trim(role_id), ''), graph_payload #>> '{role,id}', 'role_unknown'),
  content_version = GREATEST(COALESCE(content_version, 1), 1),
  status = CASE WHEN status IN ('draft', 'published') THEN status ELSE 'draft' END,
  version_meta = CASE WHEN jsonb_typeof(version_meta) = 'object' THEN version_meta ELSE '{}'::jsonb END;

ALTER TABLE core.knowledge_graph_snapshots ALTER COLUMN schema_version SET DEFAULT '2.0';
ALTER TABLE core.knowledge_graph_snapshots ALTER COLUMN role_id SET NOT NULL;

UPDATE core.roles
SET
  name = COALESCE(NULLIF(trim(name), ''), role_id),
  definition = COALESCE(NULLIF(trim(definition), ''), '待补充岗位定义'),
  status = CASE WHEN status IN ('draft', 'published') THEN status ELSE 'draft' END,
  education_min = CASE
    WHEN education_min IN ('none', 'associate', 'bachelor', 'master', 'phd') THEN education_min
    ELSE NULL
  END,
  experience_years_max = CASE
    WHEN experience_years_min IS NOT NULL
      AND experience_years_max IS NOT NULL
      AND experience_years_max < experience_years_min
    THEN experience_years_min
    ELSE experience_years_max
  END;

ALTER TABLE core.roles ADD COLUMN IF NOT EXISTS node_type TEXT NOT NULL DEFAULT 'role';
ALTER TABLE core.roles ALTER COLUMN definition SET NOT NULL;

UPDATE core.role_versions
SET
  content_version = GREATEST(COALESCE(content_version, 1), 1),
  status = CASE WHEN status IN ('draft', 'published') THEN status ELSE 'draft' END,
  change_summary = CASE WHEN jsonb_typeof(change_summary) = 'array' THEN change_summary ELSE '[]'::jsonb END;

ALTER TABLE core.role_versions ADD COLUMN IF NOT EXISTS based_on_graph_id TEXT REFERENCES core.knowledge_graph_snapshots(graph_id) ON DELETE SET NULL;

UPDATE core.skills
SET
  name = COALESCE(NULLIF(trim(name), ''), skill_id),
  category = CASE
    WHEN category IN ('programming_language', 'framework', 'tool', 'foundation', 'domain', 'soft_skill') THEN category
    ELSE 'domain'
  END,
  confidence = CASE WHEN confidence IS NULL THEN NULL ELSE LEAST(GREATEST(confidence, 0), 1) END;

ALTER TABLE core.skills ADD COLUMN IF NOT EXISTS node_type TEXT NOT NULL DEFAULT 'skill';
ALTER TABLE core.skills ALTER COLUMN category SET NOT NULL;

INSERT INTO core.roles (role_id, node_type, name, definition, status)
SELECT 'role_unknown', 'role', '未知岗位', '用于迁移历史孤立职责或要求的占位岗位。', 'draft'
WHERE (
  EXISTS (SELECT 1 FROM core.responsibilities WHERE role_id IS NULL)
  OR EXISTS (
    SELECT 1
    FROM core.role_skill_requirements r
    WHERE NOT EXISTS (SELECT 1 FROM core.roles ro WHERE ro.role_id = r.role_id)
  )
) AND NOT EXISTS (SELECT 1 FROM core.roles WHERE role_id = 'role_unknown');

UPDATE core.responsibilities
SET
  role_id = COALESCE(role_id, 'role_unknown'),
  name = COALESCE(NULLIF(trim(name), ''), responsibility_id),
  description = COALESCE(NULLIF(trim(description), ''), NULLIF(trim(name), ''), '待补充职责说明');

ALTER TABLE core.responsibilities ADD COLUMN IF NOT EXISTS node_type TEXT NOT NULL DEFAULT 'responsibility';
ALTER TABLE core.responsibilities ALTER COLUMN role_id SET NOT NULL;
ALTER TABLE core.responsibilities ALTER COLUMN description SET NOT NULL;

INSERT INTO core.role_versions (role_version_id, role_id, content_version, status, change_summary)
SELECT 'rv_' || role_id || '_v1', role_id, 1, 'draft', '[]'::jsonb
FROM (
  SELECT DISTINCT role_id
  FROM core.role_skill_requirements
  WHERE role_version_id IS NULL
) missing
WHERE NOT EXISTS (
  SELECT 1
  FROM core.role_versions rv
  WHERE rv.role_version_id = 'rv_' || missing.role_id || '_v1'
);

UPDATE core.role_skill_requirements
SET
  role_version_id = COALESCE(role_version_id, 'rv_' || role_id || '_v1'),
  required_level = CASE WHEN required_level BETWEEN 1 AND 4 THEN required_level ELSE 1 END,
  requirement_type = CASE
    WHEN requirement_type = 'preferred' THEN 'optional'
    WHEN requirement_type IN ('required', 'optional') THEN requirement_type
    ELSE 'required'
  END,
  weight = LEAST(GREATEST(COALESCE(weight, 0.5), 0), 1);

ALTER TABLE core.role_skill_requirements ALTER COLUMN role_version_id SET NOT NULL;
ALTER TABLE core.role_skill_requirements ALTER COLUMN required_level SET NOT NULL;

ALTER TABLE core.responsibility_skills ADD COLUMN IF NOT EXISTS responsibility_skill_id TEXT;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'core'
      AND table_name = 'responsibility_skills'
      AND column_name = 'relation_id'
  ) THEN
    UPDATE core.responsibility_skills
    SET responsibility_skill_id = COALESCE(
      NULLIF(responsibility_skill_id, ''),
      NULLIF(relation_id, ''),
      'rs_' || regexp_replace(responsibility_id || '_' || skill_id, '[^a-z0-9_]', '_', 'g')
    );
  ELSE
    UPDATE core.responsibility_skills
    SET responsibility_skill_id = COALESCE(
      NULLIF(responsibility_skill_id, ''),
      'rs_' || regexp_replace(responsibility_id || '_' || skill_id, '[^a-z0-9_]', '_', 'g')
    );
  END IF;
END $$;

ALTER TABLE core.responsibility_skills ALTER COLUMN responsibility_skill_id SET NOT NULL;
ALTER TABLE core.responsibility_skills DROP CONSTRAINT IF EXISTS responsibility_skills_pkey;
ALTER TABLE core.responsibility_skills DROP COLUMN IF EXISTS relation_id;
ALTER TABLE core.responsibility_skills DROP COLUMN IF EXISTS evidence_ids;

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

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('evidence_items_evidence_id_check', 'chk_evidence_items_id')) THEN
    ALTER TABLE core.evidence_items ADD CONSTRAINT chk_evidence_items_id CHECK (evidence_id ~ '^ev_[a-z0-9_]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('evidence_items_source_type_check', 'chk_evidence_items_source_type')) THEN
    ALTER TABLE core.evidence_items ADD CONSTRAINT chk_evidence_items_source_type CHECK (source_type IN ('jd', 'report', 'interview', 'other'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('evidence_items_source_ref_check', 'chk_evidence_items_source_ref')) THEN
    ALTER TABLE core.evidence_items ADD CONSTRAINT chk_evidence_items_source_ref CHECK (length(trim(source_ref)) > 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('evidence_items_excerpt_check', 'chk_evidence_items_excerpt')) THEN
    ALTER TABLE core.evidence_items ADD CONSTRAINT chk_evidence_items_excerpt CHECK (length(trim(excerpt)) > 0 AND char_length(excerpt) <= 200);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('evidence_items_stance_check', 'chk_evidence_items_stance')) THEN
    ALTER TABLE core.evidence_items ADD CONSTRAINT chk_evidence_items_stance CHECK (stance IN ('support', 'oppose'));
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('knowledge_graph_snapshots_graph_id_check', 'chk_kg_snapshots_graph_id')) THEN
    ALTER TABLE core.knowledge_graph_snapshots ADD CONSTRAINT chk_kg_snapshots_graph_id CHECK (graph_id ~ '^[a-z0-9_]+_v[0-9]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('knowledge_graph_snapshots_schema_version_check', 'chk_kg_snapshots_schema_version')) THEN
    ALTER TABLE core.knowledge_graph_snapshots ADD CONSTRAINT chk_kg_snapshots_schema_version CHECK (schema_version = '2.0');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('knowledge_graph_snapshots_role_id_check', 'chk_kg_snapshots_role_id')) THEN
    ALTER TABLE core.knowledge_graph_snapshots ADD CONSTRAINT chk_kg_snapshots_role_id CHECK (role_id ~ '^role_[a-z0-9_]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('knowledge_graph_snapshots_content_version_check', 'chk_kg_snapshots_content_version')) THEN
    ALTER TABLE core.knowledge_graph_snapshots ADD CONSTRAINT chk_kg_snapshots_content_version CHECK (content_version >= 1);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('knowledge_graph_snapshots_status_check', 'chk_kg_snapshots_status')) THEN
    ALTER TABLE core.knowledge_graph_snapshots ADD CONSTRAINT chk_kg_snapshots_status CHECK (status IN ('draft', 'published'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('knowledge_graph_snapshots_graph_payload_check', 'chk_kg_snapshots_payload_keys')) THEN
    ALTER TABLE core.knowledge_graph_snapshots ADD CONSTRAINT chk_kg_snapshots_payload_keys CHECK (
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
    ) NOT VALID;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('roles_role_id_check', 'chk_roles_id')) THEN
    ALTER TABLE core.roles ADD CONSTRAINT chk_roles_id CHECK (role_id ~ '^role_[a-z0-9_]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('roles_node_type_check', 'chk_roles_node_type')) THEN
    ALTER TABLE core.roles ADD CONSTRAINT chk_roles_node_type CHECK (node_type = 'role');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('roles_name_check', 'chk_roles_name')) THEN
    ALTER TABLE core.roles ADD CONSTRAINT chk_roles_name CHECK (length(trim(name)) > 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('roles_definition_check', 'chk_roles_definition')) THEN
    ALTER TABLE core.roles ADD CONSTRAINT chk_roles_definition CHECK (length(trim(definition)) > 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('roles_status_check', 'chk_roles_status')) THEN
    ALTER TABLE core.roles ADD CONSTRAINT chk_roles_status CHECK (status IN ('draft', 'published'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('roles_education_min_check', 'chk_roles_education_min')) THEN
    ALTER TABLE core.roles ADD CONSTRAINT chk_roles_education_min CHECK (education_min IS NULL OR education_min IN ('none', 'associate', 'bachelor', 'master', 'phd'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('roles_check', 'chk_roles_experience_range')) THEN
    ALTER TABLE core.roles ADD CONSTRAINT chk_roles_experience_range CHECK (
      experience_years_min IS NULL
      OR experience_years_max IS NULL
      OR experience_years_max >= experience_years_min
    );
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('role_versions_content_version_check', 'chk_role_versions_content_version')) THEN
    ALTER TABLE core.role_versions ADD CONSTRAINT chk_role_versions_content_version CHECK (content_version >= 1);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('role_versions_status_check', 'chk_role_versions_status')) THEN
    ALTER TABLE core.role_versions ADD CONSTRAINT chk_role_versions_status CHECK (status IN ('draft', 'published'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('role_versions_change_summary_check', 'chk_role_versions_change_summary_array')) THEN
    ALTER TABLE core.role_versions ADD CONSTRAINT chk_role_versions_change_summary_array CHECK (jsonb_typeof(change_summary) = 'array');
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('skills_skill_id_check', 'chk_skills_id')) THEN
    ALTER TABLE core.skills ADD CONSTRAINT chk_skills_id CHECK (skill_id ~ '^skill_[a-z0-9_]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('skills_node_type_check', 'chk_skills_node_type')) THEN
    ALTER TABLE core.skills ADD CONSTRAINT chk_skills_node_type CHECK (node_type = 'skill');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('skills_name_check', 'chk_skills_name')) THEN
    ALTER TABLE core.skills ADD CONSTRAINT chk_skills_name CHECK (length(trim(name)) > 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('skills_category_check', 'chk_skills_category')) THEN
    ALTER TABLE core.skills ADD CONSTRAINT chk_skills_category CHECK (category IN ('programming_language', 'framework', 'tool', 'foundation', 'domain', 'soft_skill'));
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('responsibilities_responsibility_id_check', 'chk_responsibilities_id')) THEN
    ALTER TABLE core.responsibilities ADD CONSTRAINT chk_responsibilities_id CHECK (responsibility_id ~ '^resp_[a-z0-9_]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('responsibilities_node_type_check', 'chk_responsibilities_node_type')) THEN
    ALTER TABLE core.responsibilities ADD CONSTRAINT chk_responsibilities_node_type CHECK (node_type = 'responsibility');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('responsibilities_name_check', 'chk_responsibilities_name')) THEN
    ALTER TABLE core.responsibilities ADD CONSTRAINT chk_responsibilities_name CHECK (length(trim(name)) > 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('responsibilities_description_check', 'chk_responsibilities_description')) THEN
    ALTER TABLE core.responsibilities ADD CONSTRAINT chk_responsibilities_description CHECK (length(trim(description)) > 0);
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('role_skill_requirements_requirement_id_check', 'chk_requirements_id')) THEN
    ALTER TABLE core.role_skill_requirements ADD CONSTRAINT chk_requirements_id CHECK (requirement_id ~ '^req_[a-z0-9_]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('role_skill_requirements_required_level_check', 'chk_requirements_required_level')) THEN
    ALTER TABLE core.role_skill_requirements ADD CONSTRAINT chk_requirements_required_level CHECK (required_level BETWEEN 1 AND 4);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('role_skill_requirements_requirement_type_check', 'chk_requirements_type')) THEN
    ALTER TABLE core.role_skill_requirements ADD CONSTRAINT chk_requirements_type CHECK (requirement_type IN ('required', 'optional'));
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'responsibility_skills_pkey') THEN
    ALTER TABLE core.responsibility_skills ADD CONSTRAINT responsibility_skills_pkey PRIMARY KEY (responsibility_skill_id);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('responsibility_skills_responsibility_skill_id_check', 'chk_responsibility_skills_id')) THEN
    ALTER TABLE core.responsibility_skills ADD CONSTRAINT chk_responsibility_skills_id CHECK (responsibility_skill_id ~ '^rs_[a-z0-9_]+$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('responsibility_skills_responsibility_id_skill_id_key', 'uq_responsibility_skills_pair')) THEN
    ALTER TABLE core.responsibility_skills ADD CONSTRAINT uq_responsibility_skills_pair UNIQUE (responsibility_id, skill_id);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname IN ('role_skill_requirements_role_version_id_role_id_skill_id_key', 'uq_requirements_version_role_skill')) THEN
    ALTER TABLE core.role_skill_requirements ADD CONSTRAINT uq_requirements_version_role_skill UNIQUE (role_version_id, role_id, skill_id);
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_skill_prerequisites_from ON core.skill_prerequisites(from_skill_id);
CREATE INDEX IF NOT EXISTS idx_skill_prerequisites_to ON core.skill_prerequisites(to_skill_id);
CREATE INDEX IF NOT EXISTS idx_related_roles_from ON core.related_roles(from_role_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_related_roles_to ON core.related_roles(to_role_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_evidence_items_source_type ON core.evidence_items(source_type, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_requirements_type_level ON core.role_skill_requirements(requirement_type, required_level);
CREATE INDEX IF NOT EXISTS idx_skills_category ON core.skills(category);
