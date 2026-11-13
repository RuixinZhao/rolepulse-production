"""Paginated PostgreSQL JD inventory and atomic lifecycle operations."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection, Engine

from app.services.data_governance.freshness.config import DEFAULT_FRESHNESS_CONFIG


_EDITABLE_COLUMNS = {
    "title": "COALESCE(NULLIF(jd.normalized_title, ''), jd.job_title)",
    "company": "COALESCE(NULLIF(jd.normalized_company_name, ''), jd.company_name)",
    "city": "COALESCE(NULLIF(jd.normalized_city, ''), jd.city)",
}
_EDITABLE_PROJECTION = ", ".join(f"{expression} AS {field}" for field, expression in _EDITABLE_COLUMNS.items())


class JdEditConflict(Exception):
    pass


def apply_jd_library_edits(connection: Connection, record_ids: list[str]) -> None:
    connection.execute(text("""
        WITH latest AS (
            SELECT DISTINCT ON (record_id, field) record_id, field, after_value, changed_at
            FROM core.jd_library_edits
            WHERE record_id = ANY(:record_ids)
            ORDER BY record_id, field, id DESC
        ), corrections AS (
            SELECT record_id,
                   MAX(after_value) FILTER (WHERE field = 'title') AS title,
                   MAX(after_value) FILTER (WHERE field = 'company') AS company,
                   MAX(after_value) FILTER (WHERE field = 'city') AS city,
                   MAX(changed_at) AS changed_at
            FROM latest GROUP BY record_id
        )
        UPDATE core.normalized_jds jd
        SET normalized_title = COALESCE(corrections.title, jd.normalized_title),
            normalized_company_name = COALESCE(corrections.company, jd.normalized_company_name),
            normalized_city = COALESCE(corrections.city, jd.normalized_city),
            updated_at = GREATEST(jd.updated_at, corrections.changed_at)
        FROM corrections WHERE jd.record_id = corrections.record_id
    """), {"record_ids": record_ids})


class JdLibraryRepository:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def list_records(
        self, *, page: int, page_size: int, keyword: str, status: str, freshness: str,
    ) -> dict[str, Any]:
        config = DEFAULT_FRESHNESS_CONFIG
        bucket_clauses = " ".join(
            f"WHEN age_days <= {days} THEN '{label}'"
            for days, _, label in config.jd_buckets if days is not None
        )
        with self.engine.connect() as connection:
            rows = connection.execute(text(f"""
                WITH inventory AS (
                    SELECT jd.record_id, jd.source_task_id,
                           {_EDITABLE_PROJECTION}, jd.updated_at AS edit_version,
                           jd.source_name, jd.cleaning_status, jd.published_at, jd.crawled_at,
                           jd.created_at,
                           COALESCE(lifecycle.status, 'active') AS status,
                           lifecycle.reason, lifecycle.changed_at,
                           CAST(:today AS date) - COALESCE(jd.published_at,
                               CAST(jd.crawled_at AT TIME ZONE 'UTC' AS date)) AS age_days
                    FROM core.normalized_jds jd
                    LEFT JOIN core.jd_library_status lifecycle USING (record_id)
                    WHERE (:status = 'all' OR COALESCE(lifecycle.status, 'active') = :status)
                      AND (:keyword = '' OR position(lower(:keyword) in lower(concat_ws(' ',
                          jd.record_id, jd.job_title, jd.normalized_title,
                          jd.company_name, jd.normalized_company_name, jd.city, jd.normalized_city,
                          jd.source_name))) > 0)
                ), classified AS (
                    SELECT *, CASE
                        WHEN age_days IS NULL THEN 'unknown'
                        WHEN age_days < -:future_tolerance THEN 'invalid_time'
                        {bucket_clauses}
                        ELSE 'expired'
                    END AS freshness
                    FROM inventory
                ), filtered AS (
                    SELECT * FROM classified WHERE :freshness = 'all' OR freshness = :freshness
                ), paged AS (
                    SELECT * FROM filtered
                    ORDER BY created_at DESC, record_id
                    LIMIT :page_size OFFSET :offset
                )
                SELECT totals.total, paged.*
                FROM (SELECT count(*) AS total FROM filtered) totals
                LEFT JOIN paged ON TRUE
                ORDER BY paged.created_at DESC, paged.record_id
            """), {
                "today": datetime.now(timezone.utc).date(),
                "future_tolerance": config.future_tolerance_days,
                "page_size": page_size,
                "offset": (page - 1) * page_size,
                "keyword": keyword,
                "status": status,
                "freshness": freshness,
            }).mappings().all()
        total = rows[0]["total"]
        items = [dict(row) for row in rows if row["record_id"] is not None]
        for item in items:
            del item["total"]
            del item["created_at"]
        return {
            "items": items, "page": page, "page_size": page_size, "total": total,
            "total_pages": (total + page_size - 1) // page_size,
        }

    def edit_record(
        self, record_id: str, changes: dict[str, str], edit_version: datetime,
        reason: str, actor_id: str,
    ) -> bool:
        with self.engine.begin() as connection:
            current = connection.execute(text(f"""
                SELECT {_EDITABLE_PROJECTION}, jd.updated_at
                FROM core.normalized_jds jd WHERE jd.record_id = :record_id FOR UPDATE
            """), {"record_id": record_id}).mappings().one_or_none()
            if current is None:
                raise KeyError(record_id)
            changed = {field: value for field, value in changes.items() if current[field] != value}
            if not changed:
                return False
            if current["updated_at"] != edit_version:
                raise JdEditConflict
            connection.execute(text("""
                INSERT INTO core.jd_library_edits (record_id, field, before_value, after_value, reason, changed_by)
                VALUES (:record_id, :field, :before, :after, :reason, :actor)
            """), [
                {"record_id": record_id, "field": field, "before": current[field],
                 "after": value, "reason": reason, "actor": actor_id}
                for field, value in changed.items()
            ])
            apply_jd_library_edits(connection, [record_id])
            return True

    def change_status(self, record_ids: list[str], status: str, reason: str, actor_id: str) -> int:
        with self.engine.begin() as connection:
            found = connection.execute(text("""
                SELECT record_id FROM core.normalized_jds
                WHERE record_id IN :record_ids ORDER BY record_id FOR UPDATE
            """).bindparams(bindparam("record_ids", expanding=True)), {"record_ids": record_ids}).scalars().all()
            if len(found) != len(record_ids):
                raise KeyError("部分入库 JD 已不存在")
            return connection.execute(text("""
                INSERT INTO core.jd_library_status AS existing (record_id, status, reason, changed_by)
                SELECT jd.record_id, :status, :reason, :actor_id
                FROM core.normalized_jds jd
                LEFT JOIN core.jd_library_status current_status USING (record_id)
                WHERE jd.record_id IN :record_ids
                  AND COALESCE(current_status.status, 'active') <> :status
                ON CONFLICT (record_id) DO UPDATE SET
                    status = EXCLUDED.status, reason = EXCLUDED.reason,
                    changed_by = EXCLUDED.changed_by, changed_at = now()
                WHERE existing.status IS DISTINCT FROM EXCLUDED.status
            """).bindparams(bindparam("record_ids", expanding=True)), {
                "record_ids": found, "status": status, "reason": reason, "actor_id": actor_id,
            }).rowcount
