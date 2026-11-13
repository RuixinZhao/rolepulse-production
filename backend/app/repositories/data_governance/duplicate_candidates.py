from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.data_governance.duplicate_detection.config import DEFAULT_DUPLICATE_CONFIG
from app.services.data_governance.duplicate_detection import DuplicateDetector
from app.services.data_governance.duplicate_detection import IncrementalDuplicateMatcher


class NormalizedJdDuplicateCandidateRepository:
    """Recall indexed core.normalized_jds candidates for 4.1.3B.

    The repository follows backend/migrations/postgresql/004_duplicate_governance_indexes.sql.
    It only fetches a bounded candidate set; duplicate judgement stays in
    IncrementalDuplicateMatcher so file-mode and database-mode use the same
    scoring logic.
    """

    def __init__(self, session: Session) -> None:
        self.session = session
        self.matcher = IncrementalDuplicateMatcher(
            DuplicateDetector(new_id=lambda prefix: f"{prefix}_preview")
        )

    def list_candidates(
        self,
        record: dict[str, Any],
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        limit = limit or DEFAULT_DUPLICATE_CONFIG.max_candidates
        sql = self.matcher.storage_candidate_sql().replace(
            f"LIMIT {DEFAULT_DUPLICATE_CONFIG.max_candidates}",
            "LIMIT :limit",
        )
        params = {
            "record_id": record.get("record_id") or record.get("id"),
            "normalized_source_url": record.get("normalized_source_url"),
            "source_job_key": record.get("source_job_key"),
            "normalized_hash": record.get("normalized_hash"),
            "content_hash": record.get("content_hash"),
            "normalized_company_name": record.get("normalized_company_name"),
            "normalized_title": record.get("normalized_title"),
            "normalized_city": record.get("normalized_city") or record.get("city") or "",
            "limit": limit,
        }
        rows = self.session.execute(text(sql), params).mappings().all()
        return [dict(row) for row in rows]
