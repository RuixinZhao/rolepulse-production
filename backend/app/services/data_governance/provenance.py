"""Read-only projections of the JD governance artifacts retained under Data/."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.repositories.data_governance.governance_storage import GovernanceStorageRepository
from app.services.data_governance.data_collection.normalizers.normalize_ncss_jobs_with_spark import (
    parse_raw_file,
)
from app.services.data_governance.storage_receipt import (
    DATABASE_EXPORT_PATH, RECEIPT_PATH, receipt_summary, verify_storage,
)

DATA_DIR = Path(__file__).resolve().parents[4] / "Data"
TASK_ID = re.compile(r"(?:task|llm_update)_[0-9a-f]{12}")
REPORT = "reports/governance_report.json"
SNAPSHOT = "governed/_internal_governed_records.json"

REPORT_FIELDS = (
    "report_id", "dataset_id", "created_at", "raw_count", "valid_count",
    "invalid_format_count", "exact_duplicate_count", "near_duplicate_count",
    "template_count", "expired_count", "soft_noise_count", "history_version_count",
)
RECORD_FIELDS = (
    "record_id", "job_title", "normalized_title", "company_name", "normalized_company_name",
    "city", "normalized_city", "source_name",
    "source_url", "source_domain", "published_at", "crawled_at", "updated_at", "reference_time",
    "reference_time_source", "freshness_status", "freshness_weight",
    "freshness_warnings", "quality_score", "cleaning_status", "compliance_status",
    "abnormal_text_reasons", "soft_noise_count", "discard_reason", "duplicate_group_id",
    "history_version_number", "previous_record_id", "is_latest_version",
)
GROUP_EVIDENCE_FIELDS = ("title_score", "full_text_score", "minhash_score", "simhash_distance", "identity_conflict")
GROUP_FIELDS = (
    "group_id", "duplicate_type", "relation_type", "similarity", "primary_record_id",
    "record_ids", "detection_stage", "reason", "reason_code", "independence_weight",
)


def _read(path: Path, root: Path) -> dict[str, Any] | None:
    try:
        if not path.resolve().is_relative_to(root.resolve()):
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, ValueError):
        return None


def _pick(item: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {field: item.get(field) for field in fields}


def _batch(task_dir: Path, report: dict[str, Any]) -> dict[str, Any]:
    return {
        "task_id": task_dir.name,
        "kind": "crawl" if task_dir.name.startswith("llm_update_") else "upload",
        **_pick(report, REPORT_FIELDS),
    }


def list_batches(root: Path = DATA_DIR) -> list[dict[str, Any]]:
    batches = []
    for report_path in root.glob(f"*/{REPORT}"):
        task_dir = report_path.parents[1]
        if not TASK_ID.fullmatch(task_dir.name):
            continue
        report = _read(report_path, root)
        if report and report.get("task_id") == task_dir.name:
            batches.append(_batch(task_dir, report))
    return sorted(batches, key=lambda batch: (batch["created_at"] or "", batch["task_id"]), reverse=True)


def _count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _raw_count(paths: list[Path]) -> int | None:
    if not paths:
        return None
    try:
        return sum(len(parse_raw_file(path)) for path in paths)
    except (OSError, ValueError):
        return None


def _failed_stats(paths: list[Path]) -> tuple[int | None, dict[str, int]]:
    if not paths:
        return None, {}
    counts: Counter[str] = Counter()
    try:
        for path in paths:
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    if line.strip():
                        row = json.loads(line)
                        kind = row.get("error_type") if isinstance(row, dict) else None
                        message = row.get("error") if isinstance(row, dict) else None
                        key = kind if isinstance(kind, str) and kind in {
                            "TimeoutError", "HTTPError", "URLError", "RuntimeError", "ValueError",
                        } else "unknown"
                        if key == "RuntimeError" and isinstance(message, str):
                            if message.startswith("Spark X2 HTTP 400:"):
                                key = "request_rejected"
                            elif message.startswith("Spark X2 network error:"):
                                key = "URLError"
                        counts[key] += 1
        return sum(counts.values()), dict(counts)
    except (OSError, ValueError):
        return None, {}


def _files(directory: Path, pattern: str, root: Path) -> list[Path]:
    return [
        path for path in sorted(directory.glob(pattern))
        if path.is_file() and path.resolve().is_relative_to(root)
    ]


def _acquisition(task_dir: Path, root: Path, kind: str) -> dict[str, Any]:
    raw_dir = task_dir / "raw"
    raw = (_read(raw_dir / "manual_raw_records.json", root) or {}) if kind == "upload" else {}
    normalized = _read(task_dir / "normalized/normalized_jds.json", root) or {}
    raw_count = _count(raw.get("record_count"))
    retry_failed = _count(normalized.get("failed_count")) if kind == "upload" else None
    initial_count, _ = _failed_stats(_files(task_dir / "failed", "*_normalization_failed_jds.jsonl", root))
    retry_count, retry_reasons = _failed_stats(_files(task_dir / "failed", "*_retry_failed_jds.jsonl", root))
    return {
        "raw_record_count": raw_count if raw_count is not None else _raw_count(_files(raw_dir, "*_raw_jobs.txt", root)),
        "upload_file_type": raw.get("file_type"),
        "normalization_failed_count": initial_count,
        "retry_recovered_count": _count(normalized.get("retry_record_count")),
        "retry_failed_count": retry_failed if retry_failed is not None else retry_count,
        "retry_failure_reasons": retry_reasons,
    }


def _source_domains(records: list[dict[str, Any]]) -> dict[str, set[str]]:
    domains: dict[str, set[str]] = {}
    for record in records:
        value = record.get("source_domain") or record.get("source_url")
        if not isinstance(value, str) or not value:
            continue
        try:
            domain = urlsplit(value if "://" in value else f"//{value}").hostname
        except ValueError:
            continue
        if domain:
            domains.setdefault(record.get("source_name") or "unknown", set()).add(domain)
    return domains


def get_batch(task_id: str, root: Path = DATA_DIR) -> dict[str, Any] | None:
    if not TASK_ID.fullmatch(task_id):
        return None
    root = root.resolve()
    task_dir = root / task_id
    report = _read(task_dir / REPORT, root)
    if not report or report.get("task_id") != task_id:
        return None

    snapshot = _read(task_dir / SNAPSHOT, root)
    if snapshot and snapshot.get("source_task_id") != task_id:
        snapshot = None
    records = (snapshot or {}).get("records")
    groups = (snapshot or {}).get("duplicate_groups")
    source_records = [
        row for row in (records if isinstance(records, list) else [])
        if isinstance(row, dict) and (row.get("record_id") or row.get("id"))
    ]
    record_rows = [
        {**_pick(row, RECORD_FIELDS), "record_id": row.get("record_id") or row["id"]}
        for row in source_records
    ]
    group_rows = [
        {
            **_pick(group, GROUP_FIELDS),
            "evidence": _pick(group["evidence"], GROUP_EVIDENCE_FIELDS)
            if isinstance(group.get("evidence"), dict) else {},
        }
        for group in (groups if isinstance(groups, list) else [])
        if isinstance(group, dict) and group.get("group_id")
    ]
    duplicate_stages = Counter(group["detection_stage"] or "batch" for group in group_rows)
    graph_dir = task_dir / "graph"
    domains = _source_domains(record_rows)
    batch = _batch(task_dir, report)
    return {
        **batch,
        "acquisition": _acquisition(task_dir, root, batch["kind"]),
        "source_stats": [
            {
                **_pick(source, ("source_name", "raw_count", "valid_count", "valid_rate")),
                "domains": sorted(domains.get(source.get("source_name"), ())),
            }
            for source in (report.get("source_stats") or [])
            if isinstance(source, dict)
        ],
        "records_available": isinstance(records, list),
        "records": [
            {key: value for key, value in row.items() if key != "source_domain"}
            for row in record_rows
        ],
        "duplicate_groups": group_rows,
        "quality_signals": {
            "record_count": len(source_records),
            "complete_core_fields_count": sum(
                all(row.get(field) for field in ("source_name", "company_name", "job_title", "raw_text", "source_url"))
                for row in source_records
            ),
            "source_domain_count": sum(bool(row.get("source_domain")) for row in source_records),
            "cross_source_group_count": sum(group["relation_type"] == "CROSS_SOURCE_REPOST" for group in group_rows)
            if isinstance(groups, list) else None,
        } if isinstance(records, list) else None,
        "duplicate_stage_counts": dict(duplicate_stages) if isinstance(groups, list) else None,
        "freshness_counts": dict(Counter(row["freshness_status"] or "unrecorded" for row in record_rows)),
        "raw_artifact_count": sum(
            file.is_file() and file.resolve().is_relative_to(root.resolve())
            for file in (task_dir / "raw").glob("*")
        ),
        "has_database_export": (task_dir / DATABASE_EXPORT_PATH).is_file(),
        "graph_artifact_count": sum(
            file.is_file() and file.resolve().is_relative_to(root.resolve())
            for file in graph_dir.glob("*.json")
            if file.name != "job_knowledge_graph.json"
        ),
    }


def get_batch_storage_receipt(task_id: str, root: Path = DATA_DIR) -> dict[str, Any] | None:
    if not TASK_ID.fullmatch(task_id):
        return None
    task_dir = root / task_id
    report = _read(task_dir / REPORT, root)
    if not report or report.get("task_id") != task_id:
        return None

    archived = _read(task_dir / RECEIPT_PATH, root) or {}
    if archived.get("task_id") != task_id:
        archived = {}
    status = archived.get("status")
    if status == "file_only":
        return {**receipt_summary(task_id, 0, status), "write_status": "file_only"}

    export = _read(task_dir / DATABASE_EXPORT_PATH, root) or {}
    records = export.get("records")
    planned_count = len(records) if isinstance(records, list) else None
    dataset_id = report.get("dataset_id")
    write_status = archived.get("write_status") or {"verified": "committed", "write_failed": "failed"}.get(status)
    incomplete_status = "write_failed" if status == "write_failed" else "pending"
    if not records or not dataset_id:
        return {**receipt_summary(task_id, planned_count, incomplete_status), "write_status": write_status or "unknown"}

    if not settings.governance_storage_enabled or not settings.governance_storage_database_url:
        return {
            **receipt_summary(task_id, planned_count, "write_failed" if status == "write_failed" else "unavailable"),
            "write_status": write_status or "unknown",
        }
    try:
        repository = GovernanceStorageRepository(settings.governance_storage_database_url)
    except (SQLAlchemyError, ImportError, ValueError):
        return {**receipt_summary(task_id, planned_count, "unavailable"), "write_status": write_status or "unknown"}
    try:
        receipt = verify_storage(
            repository, task_id, dataset_id, records,
            include_samples=True,
        )
        receipt["write_status"] = write_status or (
            "committed" if receipt["status"] == "verified" else "unknown"
        )
        return receipt
    finally:
        repository.engine.dispose()


def get_batch_execution(task_id: str, root: Path = DATA_DIR) -> dict[str, Any] | None:
    if not TASK_ID.fullmatch(task_id):
        return None
    task_dir = root / task_id
    report = _read(task_dir / REPORT, root)
    if not report or report.get("task_id") != task_id:
        return None
    payload = _read(task_dir / "governed/database_incremental_deduplicated_jds.json", root) or {}
    if payload.get("source_task_id") != task_id:
        payload = {}
    return {
        "history_candidate_count": _count(payload.get("candidate_record_count")),
        "history_lookup_degraded": bool(payload.get("candidate_warning")) if payload else None,
    }
