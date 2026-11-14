"""PostgreSQL access for governed JD evolution analysis and candidate persistence."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import Engine


class EvolutionStorageRepository:
    def __init__(self, database_url: str, engine: Engine | None = None) -> None:
        if not database_url and engine is None:
            raise ValueError("Governance storage database URL is required.")
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)

    def role_catalog_counts(self, as_of: date) -> dict[str, dict[str, int]]:
        quarter_start = date(as_of.year, 1 + 3 * ((as_of.month - 1) // 3), 1)
        with self.engine.connect() as connection:
            rows = connection.execute(text("""
                WITH observations AS (
                    SELECT DISTINCT a.role_id, jd.record_id, NULLIF(trim(jd.company_name), '') AS company,
                           COALESCE(jd.published_at, jd.crawled_at::date) AS observed,
                           lower(COALESCE(NULLIF(trim(jd.raw_payload->>'historical_date_precision'), ''),
                                          jd.date_confidence, 'day')) AS date_kind
                    FROM core.jd_role_assignments a
                    JOIN core.active_normalized_jds jd ON jd.record_id = a.record_id
                    WHERE a.assignment_type = 'primary' AND a.audit_status = 'approved'
                      AND jd.cleaning_status = 'valid' AND jd.is_latest_version
                ), dated AS (
                    SELECT *, observed >= :quarter_start AND date_kind NOT IN ('year', 'year_only') AS in_quarter
                    FROM observations WHERE observed <= :as_of
                )
                SELECT role_id, count(*) AS matched_record_count,
                       count(*) FILTER (WHERE in_quarter) AS jd_count,
                       count(DISTINCT company) FILTER (WHERE in_quarter) AS company_count
                FROM dated GROUP BY role_id
            """), {"as_of": as_of, "quarter_start": quarter_start}).mappings()
            return {row["role_id"]: {key: row[key] for key in ("matched_record_count", "jd_count", "company_count")}
                    for row in rows}

    def fetch_governed_jds(self, role_id: str | tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        assignment_where = ""
        parameters: dict[str, Any] = {}
        if role_id is not None:
            assignment_where = (
                "AND EXISTS (SELECT 1 FROM core.jd_role_assignments assignment "
                "WHERE assignment.record_id=jd.record_id AND assignment.role_id IN :role_ids "
                "AND assignment.assignment_type='primary' AND assignment.audit_status='approved')"
            )
            parameters["role_ids"] = (role_id,) if isinstance(role_id, str) else role_id
        with self.engine.connect() as connection:
            statement = text(
                "SELECT jd.record_id, jd.source_document_id, jd.dataset_id, jd.source_name, jd.source_domain, "
                "jd.source_url, jd.company_name, jd.normalized_company_name, jd.job_title, jd.normalized_title, "
                "jd.published_at, jd.crawled_at, jd.date_confidence, jd.responsibilities, jd.requirements, "
                "jd.skills, jd.raw_text, jd.raw_payload, "
                "jd.quality_score, jd.source_independence_weight, jd.cleaning_status, jd.is_latest_version "
                "FROM core.active_normalized_jds jd WHERE jd.cleaning_status = 'valid' "
                f"AND jd.is_latest_version = true "
                f"AND (jd.published_at IS NOT NULL OR jd.crawled_at IS NOT NULL) {assignment_where}"
            )
            if role_id is not None:
                statement = statement.bindparams(bindparam("role_ids", expanding=True))
            rows = connection.execute(statement, parameters).mappings()
            return [dict(row) for row in rows]

    def persist_candidate(
        self,
        *,
        role_id: str,
        summary: dict[str, Any],
        changes: list[dict[str, Any]],
    ) -> str:
        run_id = f"evo_run_{uuid4().hex}"
        status = "candidate" if changes else "insufficient_signal"
        now = datetime.now(timezone.utc)
        previous = summary["previous"]
        current = summary["current"]
        with self.engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO core.evolution_runs (run_id, role_id, algorithm_version, window_days, "
                "previous_window_start, previous_window_end, current_window_start, current_window_end, "
                "matched_record_count, previous_effective_jd_count, current_effective_jd_count, status, "
                "review_required, parameters, summary, created_at) VALUES (:run_id, :role_id, "
                ":algorithm_version, :window_days, :previous_start, :previous_end, :current_start, "
                ":current_end, :matched_count, :previous_count, :current_count, :status, true, "
                "CAST(:parameters AS jsonb), CAST(:summary AS jsonb), :created_at)"
            ), {
                "run_id": run_id,
                "role_id": role_id,
                "algorithm_version": summary["algorithm_version"],
                "window_days": summary["window_days"],
                "previous_start": previous["start"],
                "previous_end": previous["end"],
                "current_start": current["start"],
                "current_end": current["end"],
                "matched_count": summary["matched_record_count"],
                "previous_count": previous["effective_jd_count"],
                "current_count": current["effective_jd_count"],
                "status": status,
                "parameters": json.dumps({"role_name": summary["role_name"]}, ensure_ascii=False),
                "summary": json.dumps(summary, ensure_ascii=False),
                "created_at": now,
            })
            for change in changes:
                event_id = f"evo_event_{uuid4().hex}"
                evidence_ids = list(change.get("evidence_ids") or [])
                connection.execute(text(
                    "INSERT INTO core.role_evolution_events (event_id, run_id, role_id, skill_id, "
                    "skill_name, change_kind, weight_before, weight_after, confidence, "
                    "independent_company_count, evidence_count, audit_status, metadata, created_at) "
                    "VALUES (:event_id, :run_id, :role_id, :skill_id, :skill_name, :change_kind, "
                    ":weight_before, :weight_after, :confidence, :company_count, :evidence_count, "
                    "'pending', CAST(:metadata AS jsonb), :created_at)"
                ), {
                    "event_id": event_id,
                    "run_id": run_id,
                    "role_id": role_id,
                    "skill_id": change["skill_id"],
                    "skill_name": change["skill"],
                    "change_kind": change["change_kind"],
                    "weight_before": change["weight_before"],
                    "weight_after": change["weight_after"],
                    "confidence": change["confidence"],
                    "company_count": change["company_count"],
                    "evidence_count": len(evidence_ids),
                    "metadata": json.dumps({"change_label": change["change_label"]}, ensure_ascii=False),
                    "created_at": now,
                })
                for evidence_id in evidence_ids:
                    record_id = str(change.get("evidence_record_ids", {}).get(evidence_id) or "")
                    if not record_id:
                        continue
                    connection.execute(text(
                        "INSERT INTO core.role_evolution_event_evidences (event_id, record_id, created_at) "
                        "VALUES (:event_id, :record_id, :created_at) ON CONFLICT DO NOTHING"
                    ), {"event_id": event_id, "record_id": record_id, "created_at": now})
        return run_id
