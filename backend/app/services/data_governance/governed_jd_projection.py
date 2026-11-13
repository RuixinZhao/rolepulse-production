"""Shared projection from governed JD records to the PostgreSQL contract."""

from __future__ import annotations

from typing import Any


NORMALIZED_JD_DB_FIELDS = [
    "record_id", "source_document_id", "dataset_id", "source_task_id", "taxonomy_id",
    "source_mode", "source_layer", "source_name", "source_domain", "source_url",
    "normalized_source_url", "source_job_key", "company_name", "normalized_company_name",
    "company_group", "company_normalization_method", "company_normalization_confidence",
    "platform_job_id", "job_title", "normalized_title", "recruitment_type", "city",
    "province", "normalized_city", "district", "location_type", "location_confidence",
    "locations", "salary", "salary_min", "salary_max", "salary_period",
    "salary_is_negotiable", "normalized_salary", "salary_confidence", "industry",
    "job_category", "domain", "published_at", "crawled_at", "date_confidence",
    "responsibilities", "requirements", "education", "normalized_education", "experience",
    "experience_min_years", "experience_max_years", "experience_label",
    "requirement_normalization_confidence", "skills", "raw_text", "normalized_text",
    "raw_hash", "normalized_hash", "content_hash", "simhash", "minhash_signature",
    "sentence_tokens", "responsibility_tokens", "requirement_tokens", "paragraph_signature",
    "template_signature", "invalid_char_count", "abnormal_text_reasons", "template_score",
    "soft_noise_count", "compliance_status", "cleaning_status", "duplicate_group_id",
    "discard_reason", "quality_score", "is_recruitment_agency",
    "source_independence_weight", "source_cluster_key", "history_key",
    "history_version_number", "previous_record_id", "next_record_id", "is_latest_version",
    "raw_payload", "created_at", "updated_at",
]

JSON_ARRAY_FIELDS = {
    "locations", "responsibilities", "requirements", "skills", "minhash_signature",
    "sentence_tokens", "responsibility_tokens", "requirement_tokens", "paragraph_signature",
    "abnormal_text_reasons",
}
JSON_OBJECT_FIELDS = {"raw_payload"}
BOOLEAN_FIELDS = {"salary_is_negotiable", "is_recruitment_agency", "is_latest_version"}
INTEGER_FIELDS = {
    "experience_min_years", "experience_max_years", "simhash", "invalid_char_count",
    "soft_noise_count", "history_version_number",
}
NUMERIC_FIELDS = {
    "company_normalization_confidence", "location_confidence", "salary_min", "salary_max",
    "salary_confidence", "requirement_normalization_confidence", "template_score",
    "quality_score", "source_independence_weight",
}
DATE_FIELDS = {"published_at"}
TIMESTAMP_FIELDS = {"crawled_at", "created_at", "updated_at"}


def to_normalized_jd_db_record(record: dict[str, Any]) -> dict[str, Any]:
    raw_payload = {
        key: value
        for key, value in record.items()
        if key not in NORMALIZED_JD_DB_FIELDS and key != "id"
    }
    collection_source = str(record.get("collection_source") or "").strip()
    is_manual_upload = (
        str(record.get("normalization_input") or "").strip() == "manual_upload"
        or str(record.get("source_name") or "").strip() == "manual_upload"
    )
    source_domain = str(record.get("source_domain") or "").strip()
    platform_job_id = str(record.get("platform_job_id") or record.get("job_id") or "").strip()
    source_url = str(record.get("source_url") or "").strip()
    defaults: dict[str, Any] = {
        "source_document_id": None,
        "taxonomy_id": None,
        "source_mode": "static",
        "source_layer": (
            "manual_upload"
            if is_manual_upload
            else "platform" if collection_source == "ncss" else "leading_company"
        ),
        "normalized_source_url": source_url or None,
        "source_job_key": (
            f"{source_domain}:{platform_job_id}"
            if source_domain and platform_job_id
            else None
        ),
        "platform_job_id": platform_job_id or None,
        "locations": [],
        "salary_is_negotiable": False,
        "responsibilities": [],
        "requirements": [],
        "skills": [],
        "minhash_signature": [],
        "sentence_tokens": [],
        "responsibility_tokens": [],
        "requirement_tokens": [],
        "paragraph_signature": [],
        "abnormal_text_reasons": [],
        "invalid_char_count": 0,
        "soft_noise_count": 0,
        "cleaning_status": "valid",
        "is_recruitment_agency": False,
        "source_independence_weight": 1,
        "history_version_number": 1,
        "is_latest_version": True,
        "raw_payload": raw_payload,
    }
    return {
        field: _coerce_db_value(field, record.get(field, defaults.get(field)))
        for field in NORMALIZED_JD_DB_FIELDS
    }


def _coerce_db_value(field: str, value: Any) -> Any:
    if field in JSON_ARRAY_FIELDS:
        if value is None or value == "":
            return []
        return value if isinstance(value, list) else [value]
    if field in JSON_OBJECT_FIELDS:
        return value if isinstance(value, dict) else {}
    if field in BOOLEAN_FIELDS:
        return bool(value) if value not in (None, "") else False
    if field in INTEGER_FIELDS:
        if value in (None, ""):
            return None if field in {"experience_min_years", "experience_max_years", "simhash"} else 0
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if field in NUMERIC_FIELDS:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    if field in DATE_FIELDS:
        return str(value)[:10] if value else None
    if field in TIMESTAMP_FIELDS:
        return value or None
    return value if value != "" else None


__all__ = ["NORMALIZED_JD_DB_FIELDS", "to_normalized_jd_db_record"]
