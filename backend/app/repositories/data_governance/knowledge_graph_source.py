"""Read a governed PostgreSQL snapshot for the schema-v2 graph pipeline."""

from __future__ import annotations

from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.repositories.data_governance.role_normalization import TAXONOMY_VERSION


class KnowledgeGraphSourceRepository:
    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)

    def load(self) -> dict[str, Any]:
        # Read rejected rows too: the shared candidate gate must account for
        # them instead of silently making the input count look smaller.
        with self.engine.connect() as connection:
            rows = connection.execute(text("""
                SELECT jd.record_id, jd.source_document_id, jd.source_url,
                       jd.company_name, jd.job_title, jd.normalized_title,
                       jd.published_at, jd.crawled_at, jd.compliance_status,
                       jd.cleaning_status, jd.is_latest_version,
                       CASE WHEN lifecycle.status = 'archived' THEN 'library_archived'
                            ELSE jd.discard_reason END AS discard_reason,
                       jd.responsibilities, jd.requirements, jd.skills,
                       jd.education, jd.normalized_education,
                       jd.experience_min_years, jd.experience_max_years, jd.industry,
                       role.role_id AS canonical_role_id,
                       role.name AS canonical_role_name
                FROM core.normalized_jds jd
                LEFT JOIN core.jd_library_status lifecycle ON lifecycle.record_id = jd.record_id
                LEFT JOIN core.jd_role_assignments assignment
                  ON assignment.record_id = jd.record_id
                 AND assignment.assignment_type = 'primary'
                 AND assignment.audit_status = 'approved'
                 AND assignment.taxonomy_version = :taxonomy_version
                LEFT JOIN core.roles role ON role.role_id = assignment.role_id
                ORDER BY jd.record_id
            """), {"taxonomy_version": TAXONOMY_VERSION}).mappings()
            return {"records": [dict(row) for row in rows]}

    def close(self) -> None:
        self.engine.dispose()
