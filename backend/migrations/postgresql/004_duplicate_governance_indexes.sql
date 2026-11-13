-- Indexes used by 4.1.3B database-incremental duplicate detection and
-- 4.1.3C scheduled global duplicate governance.

CREATE INDEX IF NOT EXISTS idx_normalized_jds_source_url
  ON core.normalized_jds(normalized_source_url)
  WHERE normalized_source_url IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_normalized_jds_source_job_key
  ON core.normalized_jds(source_job_key)
  WHERE source_job_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_normalized_jds_normalized_hash
  ON core.normalized_jds(normalized_hash)
  WHERE normalized_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_normalized_jds_content_hash
  ON core.normalized_jds(content_hash)
  WHERE content_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_normalized_jds_company_title_city
  ON core.normalized_jds(
    normalized_company_name,
    normalized_title,
    COALESCE(normalized_city, city, '')
  )
  WHERE normalized_company_name IS NOT NULL
    AND normalized_title IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_normalized_jds_company_title
  ON core.normalized_jds(normalized_company_name, normalized_title)
  WHERE normalized_company_name IS NOT NULL
    AND normalized_title IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_normalized_jds_incremental_candidate_status
  ON core.normalized_jds(cleaning_status, is_latest_version, published_at DESC);
