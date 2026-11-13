"""Verify JD batch persistence independently of the processing task status."""

import json
import logging
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.repositories.data_governance.governance_storage import GovernanceStorageRepository

logger = logging.getLogger(__name__)
RECEIPT_PATH = "reports/storage_receipt.json"
DATABASE_EXPORT_PATH = "governed/governed_jd_records.json"


def receipt_summary(task_id: str, planned_count: int | None, status: str) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "status": status,
        "planned_count": planned_count,
        "stored_count": None,
        "matched_count": None,
        "checked_at": None,
    }


def verify_storage(
    repository: GovernanceStorageRepository,
    task_id: str,
    dataset_id: str,
    records: Any,
    *,
    include_samples: bool = False,
) -> dict[str, Any]:
    if not dataset_id or not isinstance(records, list):
        return receipt_summary(task_id, None, "pending")
    expected = {
        row["record_id"] for row in records
        if isinstance(row, dict) and isinstance(row.get("record_id"), str) and row["record_id"]
    }
    if not expected or len(expected) != len(records):
        return receipt_summary(task_id, len(records), "pending")
    try:
        stored = repository.read_task_records(task_id, dataset_id)
    except (SQLAlchemyError, OSError):
        logger.warning("PostgreSQL readback unavailable for JD task %s", task_id)
        return receipt_summary(task_id, len(expected), "unavailable")

    actual = {row["record_id"] for row in stored}
    matched = actual & expected
    status = "verified" if actual == expected else "mismatch" if actual else "not_found"
    receipt = {
        **receipt_summary(task_id, len(expected), status),
        "stored_count": len(actual),
        "matched_count": len(matched),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    if include_samples:
        receipt["matched_record_ids"] = sorted(matched)
        receipt["valid_stored_count"] = sum(
            row.get("cleaning_status") == "valid" for row in stored if row["record_id"] in matched
        )
        receipt["samples"] = [row for row in stored if row["record_id"] in matched][:3]
    return receipt


def record_storage_outcome(
    task_dir: Path,
    result: dict[str, Any],
    storage: dict[str, Any] | None,
) -> None:
    task_id = task_dir.name
    count = result.get("record_count")
    if result.get("persist_to_db") is False:
        receipt = receipt_summary(task_id, 0, "file_only")
    elif storage and storage.get("receipt"):
        receipt = storage["receipt"]
    elif storage and storage.get("status") == "failed":
        receipt = receipt_summary(task_id, count, "write_failed")
    else:
        status = "pending" if storage and storage.get("status") == "success" else "unavailable"
        receipt = receipt_summary(task_id, count, status)
    receipt = {
        **receipt,
        "write_status": "file_only" if receipt["status"] == "file_only" else
        "committed" if storage and storage.get("status") == "success" else
        "failed" if receipt["status"] == "write_failed" else "unknown",
    }
    result["storage_receipt"] = receipt

    path = task_dir / RECEIPT_PATH
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary_path = Path(stream.name)
            json.dump(receipt, stream, ensure_ascii=False)
        temporary_path.replace(path)
    except OSError:
        logger.warning("Could not archive the storage receipt for JD task %s", task_id)
    finally:
        if temporary_path is not None:
            with suppress(OSError):
                temporary_path.unlink(missing_ok=True)
