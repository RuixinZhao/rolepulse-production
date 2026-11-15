import json
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.repositories.data_governance.jd_library import apply_jd_library_edits


JSONB_FIELDS = {
    "locations",
    "responsibilities",
    "requirements",
    "skills",
    "abnormal_text_reasons",
    "raw_payload",
}

ARRAY_FIELDS = {
    "minhash_signature",
    "sentence_tokens",
    "responsibility_tokens",
    "requirement_tokens",
    "paragraph_signature",
}

SIGNED_BIGINT_MAX = 2**63 - 1
UNSIGNED_64 = 2**64


class GovernanceStorageRepository:
    """Persist data-governance task outputs into the Storage PostgreSQL schema."""

    def __init__(self, database_url: str, engine: Engine | None = None) -> None:
        if not database_url and engine is None:
            raise ValueError("Governance storage database URL is required.")
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)

    def replace_task_snapshot(
        self,
        *,
        task: dict[str, Any],
        governed_payload: dict[str, Any],
        internal_payload: dict[str, Any],
    ) -> dict[str, Any]:
        task_id = str(task.get("task_id") or task.get("id") or "").strip()
        if not task_id:
            raise ValueError("Task id is required for governance storage persistence.")
        records = [
            record
            for record in governed_payload.get("records", [])
            if isinstance(record, dict)
        ]
        report = internal_payload.get("report") or {}
        duplicate_groups = [
            group
            for group in internal_payload.get("duplicate_groups", [])
            if isinstance(group, dict)
        ]
        dataset_id = str(
            report.get("dataset_id")
            or internal_payload.get("dataset_id")
            or self._first(records, "dataset_id")
            or f"dataset_{task_id}"
        )
        report_id = str(report.get("report_id") or report.get("id") or f"clean_{task_id}")
        now = self._now()

        with self.engine.begin() as connection:
            self._delete_task_snapshot(connection, task_id)
            self._upsert_dataset(connection, dataset_id, task, len(records), now)
            self._upsert_task(connection, task, task_id, dataset_id, now)
            self._insert_report(connection, report, report_id, task_id, dataset_id, now)
            inserted_records = self._upsert_records(connection, records)
            inserted_groups, inserted_members = self._insert_duplicate_groups(
                connection,
                duplicate_groups,
                report_id,
                dataset_id,
                records,
                now,
            )

        return {
            "enabled": True,
            "mode": "replace_task_snapshot",
            "target_schema": "core/ops",
            "task_id": task_id,
            "dataset_id": dataset_id,
            "report_id": report_id,
            "normalized_jd_count": inserted_records,
            "duplicate_group_count": inserted_groups,
            "duplicate_member_count": inserted_members,
        }

    def read_task_records(self, task_id: str, dataset_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT record_id, COALESCE(NULLIF(normalized_title, ''), job_title) AS title, "
                    "cleaning_status FROM core.normalized_jds "
                    "WHERE dataset_id = :dataset_id AND source_task_id = :task_id "
                    "ORDER BY record_id"
                ),
                {"task_id": task_id, "dataset_id": dataset_id},
            )
            return [dict(row) for row in rows.mappings()]

    def read_active_evidence_overview(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(text("""
                SELECT COUNT(*) AS total, COUNT(e.confidence) AS scored,
                       AVG(e.confidence) AS average,
                       COUNT(*) FILTER (WHERE e.confidence = 0.5) AS midpoint_count,
                       COUNT(*) FILTER (
                           WHERE e.source_ref = d.source_url
                             AND (d.source_url LIKE 'https://_%' OR d.source_url LIKE 'http://_%')
                             AND LENGTH(TRIM(e.excerpt)) > 0
                             AND LENGTH(REPLACE(d.raw_text, e.excerpt, '')) < LENGTH(d.raw_text)
                       ) AS verbatim_count
                FROM core.evidence_items e
                LEFT JOIN core.source_documents d ON d.source_document_id = e.source_document_id
                WHERE e.status = 'active'
            """)).mappings().one()
        return dict(row)

    def read_library_overview(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            rows = connection.execute(text("""
                WITH jds AS (
                    SELECT cleaning_status,
                           NULLIF(NULLIF(LOWER(TRIM(source_name)), ''), 'unknown') AS source_name,
                           COALESCE(NULLIF(TRIM(source_layer), ''), 'unclassified') AS source_layer,
                           COALESCE(NULLIF(TRIM(normalized_company_name), ''),
                                    NULLIF(TRIM(company_name), '')) AS company_name
                    FROM core.normalized_jds
                ),
                totals AS (
                    SELECT COUNT(*) AS total,
                           COUNT(*) FILTER (WHERE cleaning_status = 'valid') AS valid,
                           COUNT(*) FILTER (
                               WHERE cleaning_status IN ('exact_duplicate', 'near_duplicate')
                           ) AS duplicate,
                           COUNT(DISTINCT LOWER(company_name)) AS company_count,
                           COUNT(DISTINCT source_name) AS source_count
                    FROM jds
                ),
                companies AS (
                    SELECT MIN(company_name) AS name, COUNT(*) AS jd_count
                    FROM jds
                    WHERE company_name IS NOT NULL
                    GROUP BY LOWER(company_name)
                ),
                breakdown AS (
                    SELECT 'company' AS kind, name, jd_count FROM companies
                    UNION ALL
                    SELECT 'layer', source_layer, COUNT(*) FROM jds GROUP BY source_layer
                )
                SELECT totals.*, breakdown.kind, breakdown.name, breakdown.jd_count
                FROM totals LEFT JOIN breakdown ON TRUE
                ORDER BY breakdown.jd_count DESC, breakdown.name
            """)).mappings().all()
        totals = rows[0]
        companies = [
            {"name": row["name"], "count": row["jd_count"]}
            for row in rows if row["kind"] == "company"
        ]
        return {
            "total": totals["total"],
            "valid": totals["valid"],
            "duplicate": totals["duplicate"],
            "company_count": totals["company_count"],
            "source_count": totals["source_count"],
            "companies": companies,
            "top_companies": companies[:8],
            "source_layers": [
                {"layer": row["name"], "count": row["jd_count"]}
                for row in rows if row["kind"] == "layer"
            ],
        }

    def _delete_task_snapshot(self, connection: Any, task_id: str) -> None:
        connection.execute(
            text(
                "DELETE FROM core.duplicate_cluster_members "
                "WHERE group_id IN ("
                "SELECT dc.group_id FROM core.duplicate_clusters dc "
                "JOIN core.cleaning_reports cr ON cr.report_id = dc.report_id "
                "WHERE cr.task_id = :task_id)"
            ),
            {"task_id": task_id},
        )
        connection.execute(
            text(
                "DELETE FROM core.duplicate_clusters "
                "WHERE report_id IN ("
                "SELECT report_id FROM core.cleaning_reports WHERE task_id = :task_id)"
            ),
            {"task_id": task_id},
        )
        connection.execute(
            text(
                "DELETE FROM core.evidence_items "
                "WHERE record_id IN ("
                "SELECT record_id FROM core.normalized_jds WHERE source_task_id = :task_id)"
            ),
            {"task_id": task_id},
        )
        connection.execute(
            text(
                "DELETE FROM core.evidence_clusters "
                "WHERE report_id IN ("
                "SELECT report_id FROM core.cleaning_reports WHERE task_id = :task_id)"
            ),
            {"task_id": task_id},
        )
        connection.execute(
            text("DELETE FROM core.cleaning_reports WHERE task_id = :task_id"),
            {"task_id": task_id},
        )
        connection.execute(
            text("DELETE FROM core.normalized_jds WHERE source_task_id = :task_id"),
            {"task_id": task_id},
        )

    def _upsert_task(
        self,
        connection: Any,
        task: dict[str, Any],
        task_id: str,
        dataset_id: str,
        now: str,
    ) -> None:
        options = self._json(task.get("options") or {})
        result = self._json(task.get("result") or {})
        connection.execute(
            text(
                "INSERT INTO ops.ingestion_tasks ("
                "task_id, task_type, dataset_id, status, stage, progress, message, "
                "total_records, processed_records, options, result, error, created_at, updated_at, finished_at"
                ") VALUES ("
                ":task_id, :task_type, :dataset_id, :status, :stage, :progress, :message, "
                ":total_records, :processed_records, CAST(:options AS jsonb), "
                "CAST(:result AS jsonb), :error, :created_at, :updated_at, :finished_at"
                ") ON CONFLICT (task_id) DO UPDATE SET "
                "dataset_id = EXCLUDED.dataset_id, status = EXCLUDED.status, "
                "stage = EXCLUDED.stage, progress = EXCLUDED.progress, "
                "message = EXCLUDED.message, total_records = EXCLUDED.total_records, "
                "processed_records = EXCLUDED.processed_records, options = EXCLUDED.options, "
                "result = EXCLUDED.result, error = EXCLUDED.error, updated_at = EXCLUDED.updated_at, "
                "finished_at = EXCLUDED.finished_at"
            ),
            {
                "task_id": task_id,
                "task_type": str(task.get("type") or "llm_update"),
                "dataset_id": dataset_id,
                "status": str(task.get("status") or "success"),
                "stage": task.get("stage") or "completed",
                "progress": int(task.get("progress") or 100),
                "message": task.get("message") or "Governance task persisted.",
                "total_records": int(task.get("total_records") or 0),
                "processed_records": int(task.get("processed_records") or 0),
                "options": options,
                "result": result,
                "error": task.get("error"),
                "created_at": task.get("created_at") or now,
                "updated_at": task.get("updated_at") or now,
                "finished_at": now if task.get("status") == "success" else None,
            },
        )

    def _upsert_dataset(
        self,
        connection: Any,
        dataset_id: str,
        task: dict[str, Any],
        record_count: int,
        now: str,
    ) -> None:
        is_manual_upload = str(task.get("type") or "") == "ingestion"
        connection.execute(
            text(
                "INSERT INTO core.datasets ("
                "dataset_id, name, source_type, source_mode, source_layer, "
                "record_count, status, metadata, created_at, updated_at"
                ") VALUES ("
                ":dataset_id, :name, :source_type, 'static', :source_layer, "
                ":record_count, 'governed', CAST(:metadata AS jsonb), :created_at, :updated_at"
                ") ON CONFLICT (dataset_id) DO UPDATE SET "
                "record_count = EXCLUDED.record_count, status = EXCLUDED.status, "
                "metadata = EXCLUDED.metadata, updated_at = EXCLUDED.updated_at"
            ),
            {
                "dataset_id": dataset_id,
                "name": str(task.get("task_id") or task.get("id") or dataset_id),
                "source_type": "manual_upload" if is_manual_upload else "llm_update",
                "source_layer": "manual_upload" if is_manual_upload else "platform",
                "record_count": record_count,
                "metadata": self._json({"task_dir": task.get("result", {}).get("task_dir")}),
                "created_at": task.get("created_at") or now,
                "updated_at": task.get("updated_at") or now,
            },
        )

    def _insert_report(
        self,
        connection: Any,
        report: dict[str, Any],
        report_id: str,
        task_id: str,
        dataset_id: str,
        now: str,
    ) -> None:
        connection.execute(
            text(
                "INSERT INTO core.cleaning_reports ("
                "report_id, task_id, dataset_id, raw_count, invalid_format_count, "
                "exact_duplicate_count, near_duplicate_count, template_count, expired_count, "
                "soft_noise_count, valid_count, independent_evidence_cluster_count, "
                "source_stats, time_window_stats, history_version_count, "
                "recruitment_agency_count, metadata, created_at"
                ") VALUES ("
                ":report_id, :task_id, :dataset_id, :raw_count, :invalid_format_count, "
                ":exact_duplicate_count, :near_duplicate_count, :template_count, :expired_count, "
                ":soft_noise_count, :valid_count, :independent_evidence_cluster_count, "
                "CAST(:source_stats AS jsonb), CAST(:time_window_stats AS jsonb), "
                ":history_version_count, :recruitment_agency_count, CAST(:metadata AS jsonb), :created_at"
                ")"
            ),
            {
                "report_id": report_id,
                "task_id": task_id,
                "dataset_id": dataset_id,
                "raw_count": int(report.get("raw_count") or 0),
                "invalid_format_count": int(report.get("invalid_format_count") or 0),
                "exact_duplicate_count": int(report.get("exact_duplicate_count") or 0),
                "near_duplicate_count": int(report.get("near_duplicate_count") or 0),
                "template_count": int(report.get("template_count") or 0),
                "expired_count": int(report.get("expired_count") or 0),
                "soft_noise_count": int(report.get("soft_noise_count") or 0),
                "valid_count": int(report.get("valid_count") or 0),
                "independent_evidence_cluster_count": int(
                    report.get("independent_evidence_cluster_count") or 0
                ),
                "source_stats": self._json(report.get("source_stats") or []),
                "time_window_stats": self._json(report.get("time_window_stats") or {}),
                "history_version_count": int(report.get("history_version_count") or 0),
                "recruitment_agency_count": int(report.get("recruitment_agency_count") or 0),
                "metadata": self._json(
                    {
                        "generated_from": "Data governance JSON snapshot",
                        "original_report_id": report.get("report_id") or report.get("id"),
                    }
                ),
                "created_at": report.get("created_at") or now,
            },
        )

    def _upsert_records(self, connection: Any, records: list[dict[str, Any]]) -> int:
        if not records:
            return 0
        fields = list(records[0].keys())
        assignments = [
            f"{field} = EXCLUDED.{field}"
            for field in fields
            if field != "record_id"
        ]
        values_sql = ", ".join(self._value_expr(field) for field in fields)
        sql = text(
            "INSERT INTO core.normalized_jds ("
            + ", ".join(fields)
            + ") VALUES ("
            + values_sql
            + ") ON CONFLICT (record_id) DO UPDATE SET "
            + ", ".join(assignments)
        )
        count = 0
        for record in records:
            normalized = self._db_record(record, fields)
            # History links may point to a row later in the same batch. Insert
            # all records first, then restore links whose targets now exist.
            normalized["previous_record_id"] = None
            if not normalized.get("job_title"):
                normalized["job_title"] = normalized.get("normalized_title") or "未知岗位"
            connection.execute(sql, normalized)
            count += 1
        apply_jd_library_edits(connection, [record["record_id"] for record in records])
        self._restore_history_links(connection, records)
        return count

    def restore_history_links(self, records: list[dict[str, Any]]) -> None:
        """Restore cross-task history links after a multi-snapshot backfill."""
        with self.engine.begin() as connection:
            self._restore_history_links(connection, records)

    def _restore_history_links(self, connection: Any, records: list[dict[str, Any]]) -> None:
        statement = text(
            "UPDATE core.normalized_jds current SET previous_record_id = :previous_record_id "
            "WHERE current.record_id = :record_id AND EXISTS ("
            "SELECT 1 FROM core.normalized_jds previous WHERE previous.record_id = :previous_record_id)"
        )
        for record in records:
            previous_record_id = record.get("previous_record_id")
            if previous_record_id:
                connection.execute(statement, {
                    "record_id": record["record_id"],
                    "previous_record_id": previous_record_id,
                })

    def _insert_duplicate_groups(
        self,
        connection: Any,
        groups: list[dict[str, Any]],
        report_id: str,
        dataset_id: str,
        records: list[dict[str, Any]],
        now: str,
    ) -> tuple[int, int]:
        record_lookup = {record.get("record_id"): record for record in records}
        group_count = 0
        member_count = 0
        for group in groups:
            group_id = str(group.get("group_id") or group.get("id") or "").strip()
            if not group_id:
                continue
            record_ids = [
                str(record_id)
                for record_id in group.get("record_ids", [])
                if str(record_id) in record_lookup
            ]
            connection.execute(
                text(
                    "INSERT INTO core.duplicate_clusters ("
                    "group_id, report_id, dataset_id, duplicate_type, similarity, "
                    "primary_record_id, reason, source_domains, company_names, metadata, created_at"
                    ") VALUES ("
                    ":group_id, :report_id, :dataset_id, :duplicate_type, :similarity, "
                    ":primary_record_id, :reason, :source_domains, :company_names, "
                    "CAST(:metadata AS jsonb), :created_at"
                    ") ON CONFLICT (group_id) DO NOTHING"
                ),
                {
                    "group_id": group_id,
                    "report_id": report_id,
                    "dataset_id": dataset_id,
                    "duplicate_type": str(group.get("duplicate_type") or "near_duplicate"),
                    "similarity": float(group.get("similarity") or 0),
                    "primary_record_id": self._existing_record_id(
                        group.get("primary_record_id"),
                        record_lookup,
                    ),
                    "reason": group.get("reason"),
                    "source_domains": self._record_values(record_ids, record_lookup, "source_domain"),
                    "company_names": self._record_values(record_ids, record_lookup, "company_name"),
                    "metadata": self._json(
                        {
                            "detection_stage": group.get("detection_stage"),
                            "source_names": group.get("source_names") or [],
                            "candidate_recall": group.get("candidate_recall"),
                        }
                    ),
                    "created_at": now,
                },
            )
            group_count += 1
            primary_record_id = group.get("primary_record_id")
            for record_id in record_ids:
                connection.execute(
                    text(
                        "INSERT INTO core.duplicate_cluster_members ("
                        "group_id, record_id, member_role, similarity_to_primary, reason, created_at"
                        ") VALUES ("
                        ":group_id, :record_id, :member_role, :similarity_to_primary, :reason, :created_at"
                        ") ON CONFLICT (group_id, record_id) DO NOTHING"
                    ),
                    {
                        "group_id": group_id,
                        "record_id": record_id,
                        "member_role": "primary" if record_id == primary_record_id else "duplicate",
                        "similarity_to_primary": float(group.get("similarity") or 0),
                        "reason": group.get("reason"),
                        "created_at": now,
                    },
                )
                member_count += 1
        return group_count, member_count

    def _db_record(self, record: dict[str, Any], fields: Sequence[str]) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for field in fields:
            value = record.get(field)
            if field in JSONB_FIELDS:
                values[field] = self._json(value if value is not None else ([] if field != "raw_payload" else {}))
            elif field == "simhash":
                values[field] = self._signed_bigint(value)
            elif field == "minhash_signature":
                values[field] = [self._signed_bigint(item) for item in (value or [])]
            elif field in ARRAY_FIELDS:
                values[field] = value or []
            elif isinstance(value, (dict, list)):
                values[field] = self._json(value)
            else:
                values[field] = value
        return values

    def _value_expr(self, field: str) -> str:
        if field in JSONB_FIELDS:
            return f"CAST(:{field} AS jsonb)"
        return f":{field}"

    def _signed_bigint(self, value: Any) -> int | None:
        if value in (None, ""):
            return None
        number = int(value)
        return number - UNSIGNED_64 if number > SIGNED_BIGINT_MAX else number

    def _existing_record_id(
        self,
        value: Any,
        record_lookup: dict[str, dict[str, Any]],
    ) -> str | None:
        record_id = str(value or "")
        return record_id if record_id in record_lookup else None

    def _record_values(
        self,
        record_ids: list[str],
        record_lookup: dict[str, dict[str, Any]],
        field: str,
    ) -> list[str]:
        return sorted(
            {
                str(record_lookup[record_id].get(field))
                for record_id in record_ids
                if record_lookup.get(record_id, {}).get(field)
            }
        )

    def _first(self, records: list[dict[str, Any]], field: str) -> Any:
        for record in records:
            value = record.get(field)
            if value:
                return value
        return None

    def _json(self, value: Any) -> str:
        return json.dumps(value if value is not None else {}, ensure_ascii=False)

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()
