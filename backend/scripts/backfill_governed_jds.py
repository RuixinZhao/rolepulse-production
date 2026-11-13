"""Backfill completed governed JD task snapshots into PostgreSQL."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.repositories.data_governance.governance_storage import GovernanceStorageRepository


def _object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return payload


def backfill(data_root: Path, database_url: str) -> dict[str, int]:
    repository = GovernanceStorageRepository(database_url)
    task_dirs = sorted(path.parent.parent for path in data_root.glob("llm_update_*/governed/governed_jd_records.json"))
    imported_tasks = 0
    imported_records = 0
    skipped_tasks = 0
    all_records: list[dict[str, Any]] = []

    for task_dir in task_dirs:
        governed_path = task_dir / "governed" / "governed_jd_records.json"
        internal_path = task_dir / "governed" / "_internal_governed_records.json"
        report_path = task_dir / "reports" / "governance_report.json"
        if not internal_path.is_file() or not report_path.is_file():
            skipped_tasks += 1
            continue

        governed = _object(governed_path)
        internal = _object(internal_path)
        report = _object(report_path)
        internal["report"] = report
        task_id = task_dir.name
        result = repository.replace_task_snapshot(
            task={
                "task_id": task_id,
                "type": "llm_update",
                "status": "success",
                "stage": "completed",
                "progress": 100,
                "total_records": int(report.get("raw_count") or governed.get("record_count") or 0),
                "processed_records": int(governed.get("record_count") or 0),
                "options": {"backfill": True},
                "result": {"task_dir": str(task_dir)},
                "created_at": report.get("created_at"),
                "updated_at": report.get("created_at"),
            },
            governed_payload=governed,
            internal_payload=internal,
        )
        imported_tasks += 1
        imported_records += int(result["normalized_jd_count"])
        all_records.extend(
            record for record in governed.get("records", []) if isinstance(record, dict)
        )

    repository.restore_history_links(all_records)

    return {
        "imported_tasks": imported_tasks,
        "imported_records": imported_records,
        "skipped_tasks": skipped_tasks,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()
    if not settings.governance_storage_database_url:
        raise SystemExit("GOVERNANCE_STORAGE_DATABASE_URL is required")
    print(json.dumps(backfill(args.data_root, settings.governance_storage_database_url)))


if __name__ == "__main__":
    main()
