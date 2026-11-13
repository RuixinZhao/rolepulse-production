from typing import Any

from app.services.data_governance.duplicate_detection.config import DEFAULT_DUPLICATE_CONFIG
from app.services.data_governance.duplicate_detection.detector import DuplicateDetector
from app.services.data_governance.duplicate_detection.models import DISCARDING_RELATIONS


class IncrementalDuplicateMatcher:
    """4.1.3B 入库前/入库时库内增量查重。

    The matcher accepts a small candidate list instead of scanning storage
    itself. Production code should recall that list from core.normalized_jds by
    URL, source job key, hashes, and company-title-city indexes.
    """

    def __init__(self, duplicate_detector: DuplicateDetector) -> None:
        self.duplicate_detector = duplicate_detector

    def detect(
        self,
        dataset_id: str,
        records: list[dict[str, Any]],
        existing_records: list[dict[str, Any]],
        record_lookup: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        prepared_existing = [
            candidate
            for candidate in existing_records
            if candidate.get("record_id") or candidate.get("id")
        ]
        for candidate in prepared_existing:
            self._prepare(candidate)
            candidate_id = str(candidate.get("id") or candidate.get("record_id"))
            candidate["id"] = candidate_id
            record_lookup[candidate_id] = candidate

        groups: list[dict[str, Any]] = []
        for record in records:
            if record.get("cleaning_status") != "valid":
                continue
            self._prepare(record)
            relation = self._best_relation(record, prepared_existing)
            if relation is None:
                continue
            group = self.duplicate_detector._group_from_relation(
                dataset_id,
                relation,
                record_lookup,
            )
            group["detection_stage"] = "database_incremental"
            group["candidate_recall"] = self.candidate_recall_summary(record)
            groups.append(group)
            primary = record_lookup.get(str(relation.primary_record_id)) or {}
            if relation.relation_type in DISCARDING_RELATIONS:
                record["cleaning_status"] = group["duplicate_type"]
                record["duplicate_group_id"] = group["group_id"]
                record["discard_reason"] = f"db_duplicate_of:{relation.primary_record_id}"
            else:
                record.setdefault("governance_relations", []).append(relation.to_dict())
                record.setdefault("reuse_relation_ids", []).append(group["group_id"])
            if primary:
                record["independence_cluster_id"] = relation.independence_cluster_id
        return groups

    def candidate_recall_summary(self, record: dict[str, Any]) -> dict[str, Any]:
        return {
            "target_table": "core.normalized_jds",
            "strong_keys": {
                "normalized_source_url": record.get("normalized_source_url"),
                "source_job_key": record.get("source_job_key"),
                "normalized_hash": record.get("normalized_hash"),
                "content_hash": record.get("content_hash"),
            },
            "fallback_keys": {
                "normalized_company_name": record.get("normalized_company_name"),
                "normalized_title": record.get("normalized_title"),
                "normalized_city": record.get("normalized_city") or record.get("city"),
            },
        }

    def storage_candidate_sql(self) -> str:
        return (
            "SELECT record_id, dataset_id, source_name, source_domain, source_url, "
            "normalized_source_url, source_job_key, company_name, "
            "normalized_company_name, company_group, job_title, normalized_title, "
            "city, normalized_city, responsibilities, requirements, skills, "
            "normalized_text, raw_text, normalized_hash, content_hash, simhash, "
            "minhash_signature, sentence_tokens, responsibility_tokens, "
            "requirement_tokens, paragraph_signature, template_signature, "
            "source_cluster_key, cleaning_status, published_at, crawled_at "
            "FROM core.normalized_jds "
            "WHERE record_id <> :record_id "
            "AND cleaning_status IN ('valid', 'expired') "
            "AND (normalized_source_url = :normalized_source_url "
            "OR source_job_key = :source_job_key "
            "OR normalized_hash = :normalized_hash "
            "OR content_hash = :content_hash "
            "OR (normalized_company_name = :normalized_company_name "
            "AND normalized_title = :normalized_title "
            "AND COALESCE(normalized_city, city, '') = :normalized_city) "
            "OR (normalized_company_name = :normalized_company_name "
            "AND normalized_title = :normalized_title)) "
            "ORDER BY is_latest_version DESC, published_at DESC NULLS LAST "
            f"LIMIT {DEFAULT_DUPLICATE_CONFIG.max_candidates}"
        )

    def _best_relation(
        self,
        record: dict[str, Any],
        candidates: list[dict[str, Any]],
    ):
        best = None
        for candidate in candidates:
            if candidate.get("id") == record.get("id"):
                continue
            current = self.duplicate_detector.classify_relation(
                candidate,
                record,
                stage="database_incremental",
            )
            if current is None:
                continue
            if current.relation_type in DISCARDING_RELATIONS:
                current.record_id = str(record.get("id") or record.get("record_id"))
                current.matched_record_id = str(candidate.get("id") or candidate.get("record_id"))
                current.primary_record_id = str(candidate.get("id") or candidate.get("record_id"))
            if best is None or (current.final_score or 0) > (best.final_score or 0):
                best = current
        return best

    def _prepare(self, record: dict[str, Any]) -> None:
        if "id" not in record and record.get("record_id"):
            record["id"] = record["record_id"]
        self.duplicate_detector.prepare_record(record)
