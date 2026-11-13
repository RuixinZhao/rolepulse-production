from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any
import threading
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories.data_governance.duplicate_candidates import (
    NormalizedJdDuplicateCandidateRepository,
)
from app.repositories.data_governance.governance_storage import GovernanceStorageRepository
from app.repositories.data_governance.role_normalization import RoleNormalizationRepository
from app.services.data_governance.data_cleaning import JdCleaningProcessor
from app.services.data_governance.data_collection.parallel_normalization import (
    MAX_LLM_CONCURRENCY,
    normalize_source_files,
)
from app.services.data_governance.duplicate_detection import DuplicateDetector
from app.services.data_governance.duplicate_detection import GlobalDuplicateGovernancePlanner
from app.services.data_governance.duplicate_detection import IncrementalDuplicateMatcher
from app.services.data_governance.freshness import FreshnessProcessor
from app.services.data_governance.governed_jd_projection import (
    NORMALIZED_JD_DB_FIELDS,
    to_normalized_jd_db_record,
)
from app.services.data_governance.knowledge_graph import KnowledgeGraphBuilder
from app.services.data_governance.parsers import (
    DatasetFileParser,
    SUPPORTED_EXTENSIONS,
    get_extension,
)

from app.services.data_governance.storage_receipt import record_storage_outcome, verify_storage


MAX_DATASET_UPLOAD_BYTES = 30 * 1024 * 1024


class DataGovernanceService:
    """数据治理服务编排层。

    具体算法按概念设计拆到：
    - data_cleaning/: 4.1.2 数据清洗
    - duplicate_detection/: 4.1.3 JD 重复和抄袭检测
    - freshness/: 4.1.4 数据时效性处理
    """

    def __init__(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[4]
        self.datasets: dict[str, dict[str, Any]] = {}
        self.records: dict[str, dict[str, Any]] = {}
        self.tasks: dict[str, dict[str, Any]] = {}
        self.task_log_entries: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.reports: dict[str, dict[str, Any]] = {}
        self.duplicate_groups: dict[str, dict[str, Any]] = {}
        self.record_history: dict[str, list[str]] = defaultdict(list)

        self.file_parser = DatasetFileParser()
        self.cleaner = JdCleaningProcessor(new_id=self._new_id, now=self._now)
        self.duplicate_detector = DuplicateDetector(new_id=self._new_id)
        self.incremental_duplicate_matcher = IncrementalDuplicateMatcher(
            self.duplicate_detector
        )
        self.global_duplicate_governance = GlobalDuplicateGovernancePlanner()
        self.freshness = FreshnessProcessor()
        self.knowledge_graph_builder = KnowledgeGraphBuilder(now=self._now)

    async def upload_dataset(self, filename: str, content: bytes) -> dict[str, Any]:
        if len(content) > MAX_DATASET_UPLOAD_BYTES:
            raise ValueError("Dataset file size exceeds the 30MB upload limit.")
        extension = get_extension(filename)
        if extension not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported dataset file type: {extension}. "
                f"Supported types: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
            )

        rows = self.file_parser.parse(extension, content)
        dataset_id = self._new_id("dataset")
        now = self._now()

        dataset = {
            "dataset_id": dataset_id,
            "id": dataset_id,
            "name": filename,
            "source_type": "upload",
            "file_name": filename,
            "file_type": extension,
            "file_size": len(content),
            "record_count": len(rows),
            "status": "uploaded",
            "raw_records": rows,
            "created_at": now,
        }
        self.datasets[dataset_id] = dataset
        return dataset

    def create_ingestion_task(self, dataset_id: str, options: dict[str, Any]) -> dict[str, Any]:
        if dataset_id not in self.datasets:
            raise KeyError(f"Dataset {dataset_id} does not exist.")

        task_id = self._new_id("task")
        task_dir = self._prepare_task_workspace(task_id)
        task = {
            "task_id": task_id,
            "id": task_id,
            "type": "ingestion",
            "dataset_id": dataset_id,
            "status": "pending",
            "stage": "upload_received",
            "progress": 0,
            "message": "Task created.",
            "total_records": self.datasets[dataset_id]["record_count"],
            "processed_records": 0,
            "options": options,
            "result": {
                "task_dir": self._display_path(task_dir),
            },
            "error": None,
            "created_at": self._now(),
            "updated_at": self._now(),
        }
        self.tasks[task_id] = task
        self._log(task_id, "info", "upload_received", "Ingestion task created.")
        thread = threading.Thread(
            target=self._run_ingestion_task,
            args=(task_id, task_dir),
            daemon=True,
        )
        thread.start()
        return {
            "task_id": task_id,
            "status": self.tasks[task_id]["status"],
            "total_records": self.tasks[task_id]["total_records"],
            "dataset_id": dataset_id,
            "report_id": self.tasks[task_id].get("result", {}).get("report_id"),
            "result": dict(self.tasks[task_id].get("result", {})),
            "created_at": self.tasks[task_id]["created_at"],
        }

    def govern_normalized_file(
        self,
        normalized_path: Path,
        task_dir: Path,
        source_task_id: str,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run 4.1.2, 4.1.3 and 4.1.4 on normalized JD JSON file outputs."""
        source_payload = self._read_json(normalized_path)
        rows = self._extract_normalized_records(source_payload)
        upstream_issues = source_payload.get("issues", []) if isinstance(source_payload, dict) else []
        if not rows:
            raise ValueError(f"No normalized JD records found in {normalized_path}.")

        dataset_id = self._new_id("dataset")
        now = self._now()
        records = []
        for index, row in enumerate(rows, start=1):
            record = self.cleaner.normalize_record(row, dataset_id, index)
            record["source_task_id"] = source_task_id
            self.records[record["id"]] = record
            records.append(record)

        self.datasets[dataset_id] = {
            "dataset_id": dataset_id,
            "id": dataset_id,
            "name": normalized_path.name,
            "source_type": "llm_normalized_file",
            "file_name": str(normalized_path),
            "file_type": "json",
            "file_size": normalized_path.stat().st_size,
            "record_count": len(records),
            "status": "governed",
            "created_at": now,
        }

        self.cleaner.mark_invalid(records)
        for record in records:
            self.cleaner.apply_cleaning_rules(record)
        cleaned_output = task_dir / "cleaned" / "cleaned_jds.json"
        self._write_json(
            cleaned_output,
            self._stage_payload(
                source_task_id,
                dataset_id,
                "4.1.2_data_cleaning",
                normalized_path,
                records,
                upstream_issues=upstream_issues,
            ),
        )

        batch_duplicate_groups = self.duplicate_detector.detect(
            dataset_id,
            records,
            self.records,
        )
        batch_deduplicated_output = task_dir / "governed" / "batch_deduplicated_jds.json"
        self._write_json(
            batch_deduplicated_output,
            self._stage_payload(
                source_task_id,
                dataset_id,
                "4.1.3A_batch_duplicate_detection",
                normalized_path,
                records,
                duplicate_groups=batch_duplicate_groups,
                upstream_issues=upstream_issues,
            ),
        )

        incremental_candidate_records = self._incremental_candidate_records(
            dataset_id,
            records,
            options,
        )
        incremental_duplicate_groups = self.incremental_duplicate_matcher.detect(
            dataset_id,
            records,
            incremental_candidate_records,
            self.records,
        )
        duplicate_groups = batch_duplicate_groups + incremental_duplicate_groups
        incremental_output = task_dir / "governed" / "database_incremental_deduplicated_jds.json"
        self._write_json(
            incremental_output,
            self._stage_payload(
                source_task_id,
                dataset_id,
                "4.1.3B_database_incremental_duplicate_detection",
                normalized_path,
                records,
                duplicate_groups=incremental_duplicate_groups,
                upstream_issues=upstream_issues,
                extra={
                    "candidate_record_count": len(incremental_candidate_records),
                    "candidate_sql": self.incremental_duplicate_matcher.storage_candidate_sql(),
                    "candidate_warning": (options or {}).get("_duplicate_candidate_warning"),
                },
            ),
        )

        global_duplicate_plan = self.global_duplicate_governance.build_plan(
            records,
            duplicate_groups,
        )
        global_governance_output = task_dir / "governed" / "global_duplicate_governance_plan.json"
        self._write_json(global_governance_output, global_duplicate_plan)
        self._apply_record_versions(records)
        deduplicated_output = task_dir / "governed" / "deduplicated_jds.json"
        self._write_json(
            deduplicated_output,
            self._stage_payload(
                source_task_id,
                dataset_id,
                "4.1.3_duplicate_detection_combined",
                normalized_path,
                records,
                duplicate_groups=duplicate_groups,
                upstream_issues=upstream_issues,
                extra={
                    "stage_outputs": {
                        "batch_output_path": self._display_path(batch_deduplicated_output),
                        "database_incremental_output_path": self._display_path(incremental_output),
                        "global_governance_plan_output_path": self._display_path(global_governance_output),
                    }
                },
            ),
        )

        analysis_time = datetime.now(timezone.utc)
        for record in records:
            self.freshness.apply_freshness_rules(record, analysis_time=analysis_time)
            record["quality_score"] = self.freshness.quality_score(record)
        freshness_output = task_dir / "governed" / "freshness_scored_jds.json"
        self._write_json(
            freshness_output,
            self._stage_payload(
                source_task_id,
                dataset_id,
                "4.1.4_freshness_scoring",
                normalized_path,
                records,
                duplicate_groups=duplicate_groups,
                upstream_issues=upstream_issues,
            ),
        )

        report = self._build_report(
            source_task_id,
            dataset_id,
            records,
            duplicate_groups,
            options,
            analysis_time=analysis_time,
        )
        report_output = task_dir / "reports" / "governance_report.json"
        internal_governed_output = task_dir / "governed" / "_internal_governed_records.json"
        final_output = task_dir / "governed" / "governed_jds.json"
        knowledge_graphs = self.knowledge_graph_builder.build_graphs(records)
        if not knowledge_graphs:
            raise ValueError("No valid knowledge graph can be generated from governed JD records.")
        self._write_json(report_output, report)
        knowledge_graph_output_paths = self._write_knowledge_graph_outputs(
            task_dir,
            knowledge_graphs,
        )
        if len(knowledge_graphs) == 1:
            self._write_json(final_output, knowledge_graphs[0])
            final_output_path = self._display_path(final_output)
        else:
            final_output_path = None
            if final_output.exists():
                final_output.unlink()
        primary_knowledge_graph_output_path = (
            self._display_path(task_dir / "graph" / "job_knowledge_graph.json")
            if len(knowledge_graphs) == 1
            else knowledge_graph_output_paths[0]
        )
        self._write_json(
            internal_governed_output,
            {
                **self._stage_payload(
                    source_task_id,
                    dataset_id,
                    "4.1_internal_governed_records",
                    normalized_path,
                    records,
                    duplicate_groups=duplicate_groups,
                    upstream_issues=upstream_issues,
                ),
                "report": report,
                "outputs": {
                    "internal_governed_output_path": self._display_path(internal_governed_output),
                    "final_output_path": final_output_path,
                    "governed_output_path": final_output_path,
                    "batch_deduplicated_output_path": self._display_path(batch_deduplicated_output),
                    "database_incremental_deduplicated_output_path": self._display_path(incremental_output),
                    "global_duplicate_governance_plan_output_path": self._display_path(global_governance_output),
                    "knowledge_graph_output_path": primary_knowledge_graph_output_path,
                    "knowledge_graph_output_paths": knowledge_graph_output_paths,
                    "report_output_path": self._display_path(report_output),
                },
            },
        )

        return {
            "dataset_id": dataset_id,
            "report_id": report["report_id"],
            "record_count": len(records),
            "valid_count": report["valid_count"],
            "final_output_path": final_output_path,
            "governed_output_path": final_output_path,
            "knowledge_graph_output_path": primary_knowledge_graph_output_path,
            "knowledge_graph_output_paths": knowledge_graph_output_paths,
            "batch_deduplicated_output_path": self._display_path(batch_deduplicated_output),
            "database_incremental_deduplicated_output_path": self._display_path(incremental_output),
            "global_duplicate_governance_plan_output_path": self._display_path(global_governance_output),
            "report_output_path": self._display_path(report_output),
        }

    def list_tasks(
        self,
        task_type: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        items = list(self.tasks.values())
        if task_type:
            items = [item for item in items if item["type"] == task_type]
        if status:
            items = [item for item in items if item["status"] == status]
        items.sort(key=lambda item: item["created_at"], reverse=True)
        return self._page(items, page, page_size)

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self._require_task(task_id)

    def task_events(self, task_id: str) -> list[dict[str, Any]]:
        task = self._require_task(task_id)
        return [
            {
                "event": "progress",
                "data": {
                    "task_id": task_id,
                    "stage": task["stage"],
                    "progress": task["progress"],
                    "processed": task["processed_records"],
                    "total": task["total_records"],
                    "message": task["message"],
                },
            },
            {
                "event": task["status"],
                "data": {
                    "task_id": task_id,
                    "status": task["status"],
                    **task.get("result", {}),
                },
            },
        ]

    def task_logs(self, task_id: str, level: str | None = None) -> dict[str, Any]:
        self._require_task(task_id)
        items = self.task_log_entries.get(task_id, [])
        if level:
            items = [item for item in items if item["level"] == level]
        return {"items": items, "next_cursor": None}

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        task = self._require_task(task_id)
        if task["status"] in {"pending", "running"}:
            task["status"] = "cancelled"
            task["stage"] = "cancelled"
            task["message"] = "Task cancelled."
            task["updated_at"] = self._now()
            self._log(task_id, "warning", "cancelled", "Task cancelled.")
        return task

    def retry_task(self, task_id: str) -> dict[str, Any]:
        task = self._require_task(task_id)
        result = self.create_ingestion_task(task["dataset_id"], task.get("options", {}))
        retry_task = self.tasks[result["task_id"]]
        retry_task["parent_task_id"] = task_id
        return {
            "task_id": retry_task["task_id"],
            "parent_task_id": task_id,
            "status": retry_task["status"],
            "created_at": retry_task["created_at"],
        }

    def get_report(self, report_id: str) -> dict[str, Any]:
        if report_id not in self.reports:
            raise KeyError(f"Cleaning report {report_id} does not exist.")
        return self.reports[report_id]

    def list_duplicates(
        self,
        report_id: str | None = None,
        dataset_id: str | None = None,
        duplicate_type: str | None = None,
        min_similarity: float | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        items = list(self.duplicate_groups.values())
        if report_id:
            items = [item for item in items if item["report_id"] == report_id]
        if dataset_id:
            items = [item for item in items if item["dataset_id"] == dataset_id]
        if duplicate_type:
            items = [item for item in items if item["duplicate_type"] == duplicate_type]
        if min_similarity is not None:
            items = [item for item in items if item["similarity"] >= min_similarity]
        items.sort(key=lambda item: item["similarity"], reverse=True)
        return self._page(items, page, page_size)

    def duplicate_detection_stages(self) -> dict[str, Any]:
        return {
            "stages": [
                {
                    "key": "4.1.3A",
                    "name": "batch_duplicate_detection",
                    "status": "implemented",
                    "scope": "current ingestion task records before database write",
                    "output": "Data/<task_id>/governed/batch_deduplicated_jds.json",
                },
                {
                    "key": "4.1.3B",
                    "name": "database_incremental_duplicate_detection",
                    "status": "implemented_with_candidate_injection",
                    "scope": "new records against indexed candidates from core.normalized_jds",
                    "output": "Data/<task_id>/governed/database_incremental_deduplicated_jds.json",
                    "candidate_sql": self.incremental_duplicate_matcher.storage_candidate_sql(),
                },
                {
                    "key": "4.1.3C",
                    "name": "global_duplicate_governance",
                    "status": "scheduled_job_plan",
                    "scope": "offline cross-batch maintenance over core.normalized_jds and duplicate tables",
                    "output": "Data/<task_id>/governed/global_duplicate_governance_plan.json",
                },
            ],
            "storage_tables": [
                "core.normalized_jds",
                "core.duplicate_clusters",
                "core.duplicate_cluster_members",
                "core.evidence_clusters",
            ],
        }

    def global_duplicate_governance_plan(self) -> dict[str, Any]:
        records = list(self.records.values())
        duplicate_groups = list(self.duplicate_groups.values())
        return self.global_duplicate_governance.build_plan(records, duplicate_groups)

    def get_duplicate_group(self, group_id: str) -> dict[str, Any]:
        if group_id not in self.duplicate_groups:
            raise KeyError(f"Duplicate group {group_id} does not exist.")
        group = self.duplicate_groups[group_id]
        records = [self.records[record_id] for record_id in group["record_ids"]]
        return {
            **group,
            "records": [
                {
                    "record_id": record["id"],
                    "source_name": record["source_name"],
                    "company_name": record["company_name"],
                    "published_at": record["published_at"],
                    "job_title": record["job_title"],
                    "text": record["raw_text"][:1200],
                    "status": "primary"
                    if record["id"] == group["primary_record_id"]
                    else "duplicate",
                }
                for record in records
            ],
            "diff_blocks": self.duplicate_detector.diff_blocks(records),
        }

    def restore_record(self, record_id: str) -> dict[str, Any]:
        record = self._require_record(record_id)
        record["cleaning_status"] = "valid"
        record["discard_reason"] = None
        record["updated_at"] = self._now()
        return {
            "record_id": record_id,
            "status": record["cleaning_status"],
            "updated_at": record["updated_at"],
        }

    def discard_record(self, record_id: str, reason: str | None = None) -> dict[str, Any]:
        record = self._require_record(record_id)
        record["cleaning_status"] = "discarded"
        record["discard_reason"] = reason or "manual_discard"
        record["updated_at"] = self._now()
        return {
            "record_id": record_id,
            "status": record["cleaning_status"],
            "updated_at": record["updated_at"],
        }

    def _run_ingestion_task(self, task_id: str, task_dir: Path) -> None:
        task = self.tasks[task_id]
        try:
            if task.get("options", {}).get("use_llm_normalizer", True):
                self._run_llm_ingestion_task(task_id, task_dir)
            else:
                self._run_rule_ingestion_task(task_id)
        except Exception as exc:
            task["status"] = "failed"
            task["stage"] = "failed"
            task["error"] = str(exc)
            task["message"] = "Ingestion task failed."
            task["updated_at"] = self._now()
            self._log(task_id, "error", "failed", str(exc))

    def _run_llm_ingestion_task(self, task_id: str, task_dir: Path) -> None:
        task = self.tasks[task_id]
        dataset_id = task["dataset_id"]
        dataset = self.datasets[dataset_id]
        rows = [
            row for row in dataset.get("raw_records", [])
            if isinstance(row, dict)
        ]
        if not rows:
            raise ValueError(f"Dataset {dataset_id} has no raw records to normalize.")

        self._set_task(task_id, "running", "raw_prepared", 10, "Preparing uploaded raw JD records.")
        raw_records_output = task_dir / "raw" / "manual_raw_records.json"
        raw_blocks_output = task_dir / "raw" / "manual_raw_jobs.txt"
        normalized_output = task_dir / "normalized" / "normalized_jds.json"
        self._write_json(
            raw_records_output,
            {
                "source": "manual_upload",
                "dataset_id": dataset_id,
                "task_id": task_id,
                "file_name": dataset.get("file_name"),
                "file_type": dataset.get("file_type"),
                "record_count": len(rows),
                "records": rows,
                "created_at": self._now(),
            },
        )
        self._write_manual_raw_blocks(raw_blocks_output, dataset, rows)

        self._set_task(task_id, "running", "llm_normalizing", 35, "Normalizing uploaded JD records with LLM.")
        normalization_result = self._normalize_raw_blocks_with_llm(
            task_id=task_id,
            raw_blocks_path=raw_blocks_output,
            normalized_output=normalized_output,
            options=task.get("options", {}),
        )

        self._set_task(
            task_id,
            "running",
            "governing",
            72,
            "Running data cleaning, duplicate detection and freshness scoring.",
        )
        governance_result = self.govern_normalized_file(
            normalized_path=normalized_output,
            task_dir=task_dir,
            source_task_id=task_id,
            options=task.get("options", {}),
        )
        governed_records_output = self._write_governed_records_output(task_dir)
        persist_to_db = bool(task.get("options", {}).get("persist_to_db", True))
        result_payload = {
            "dataset_id": dataset_id,
            "task_dir": self._display_path(task_dir),
            "raw_records_output_path": self._display_path(raw_records_output),
            "raw_output_path": self._display_path(raw_blocks_output),
            "normalized_output_path": self._display_path(normalized_output),
            **normalization_result,
            "governed_records_output_path": self._display_path(governed_records_output),
            "persist_to_db": persist_to_db,
            "persisted_count": 0,
            **governance_result,
        }
        task["result"] = result_payload
        task["processed_records"] = governance_result["record_count"]
        if persist_to_db:
            self._set_task(
                task_id,
                "running",
                "persisting",
                96,
                "Persisting governed manually uploaded JD records into PostgreSQL.",
            )
        try:
            storage_result = self._persist_task_result(
                task_id,
                task.get("options", {}),
                governed_records_output,
                task_dir / "governed" / "_internal_governed_records.json",
            )
        except Exception:
            record_storage_outcome(
                task_dir, result_payload,
                result_payload.get("storage_result") or {"status": "failed"},
            )
            raise
        if storage_result:
            result_payload["storage_result"] = storage_result
            result_payload["persisted_count"] = int(
                storage_result.get("normalized_jd_count") or 0
            )
        record_storage_outcome(task_dir, result_payload, storage_result)
        task["result"] = result_payload
        self._set_task(task_id, "success", "completed", 100, "Ingestion task completed.")

    def _write_governed_records_output(self, task_dir: Path) -> Path:
        internal_output = task_dir / "governed" / "_internal_governed_records.json"
        internal_payload = self._read_json(internal_output)
        records = internal_payload.get("records", []) if isinstance(internal_payload, dict) else []
        db_records = [
            to_normalized_jd_db_record(record)
            for record in records
            if isinstance(record, dict)
        ]
        output = task_dir / "governed" / "governed_jd_records.json"
        self._write_json(
            output,
            {
                "source": "manual_upload",
                "target_table": "core.normalized_jds",
                "generated_at": self._now(),
                "record_count": len(db_records),
                "fields": NORMALIZED_JD_DB_FIELDS,
                "records": db_records,
            },
        )
        return output

    def _persist_task_result(
        self,
        task_id: str,
        options: dict[str, Any],
        governed_records_output: Path,
        internal_governed_output: Path,
    ) -> dict[str, Any] | None:
        if not bool(options.get("persist_to_db", True)):
            self._log(
                task_id,
                "info",
                "persisting",
                "PostgreSQL persistence skipped; governed JD files remain in Data.",
            )
            return {
                "enabled": False,
                "status": "skipped",
                "reason": "persist_to_db=false",
            }
        if not settings.governance_storage_enabled:
            return None
        if not settings.governance_storage_database_url:
            message = (
                "GOVERNANCE_STORAGE_ENABLED=true but "
                "GOVERNANCE_STORAGE_DATABASE_URL is empty."
            )
            if settings.governance_storage_strict:
                raise RuntimeError(message)
            self._log(task_id, "warning", "persisting", message)
            return {"enabled": True, "status": "skipped", "reason": message}
        try:
            repository = GovernanceStorageRepository(
                settings.governance_storage_database_url
            )
            governed_payload = self._read_json(governed_records_output)
            result = repository.replace_task_snapshot(
                task=dict(self.tasks[task_id]),
                governed_payload=governed_payload,
                internal_payload=self._read_json(internal_governed_output),
            )
            receipt = verify_storage(
                repository, task_id, result["dataset_id"], governed_payload.get("records"),
            )
            storage = {"status": "success", **result, "receipt": receipt}
            # The subsequent assignment step has its own outcome after the JD transaction commits.
            self.tasks[task_id]["result"]["storage_result"] = storage
            self.tasks[task_id]["result"]["persisted_count"] = result["normalized_jd_count"]
            try:
                storage["role_assignment"] = RoleNormalizationRepository(
                    settings.governance_storage_database_url
                ).assign_unassigned()
            except Exception as exc:
                if settings.governance_storage_strict:
                    raise
                self._log(task_id, "warning", "persisting", f"Role assignment failed: {exc}")
                storage["role_assignment"] = {"status": "failed"}
            self._log(
                task_id,
                "info",
                "persisting",
                "Governance storage snapshot persisted to PostgreSQL.",
            )
            return storage
        except Exception as exc:  # noqa: BLE001 - persistence follows configured fail-open mode.
            message = f"Governance storage persistence failed: {exc}"
            if settings.governance_storage_strict:
                raise RuntimeError(message) from exc
            self._log(task_id, "warning", "persisting", message)
            return {"enabled": True, "status": "failed", "error": str(exc)}

    def _run_rule_ingestion_task(self, task_id: str) -> None:
        task = self.tasks[task_id]
        dataset_id = task["dataset_id"]
        dataset = self.datasets[dataset_id]
        records = []
        for index, row in enumerate(dataset.get("raw_records", []), start=1):
            if not isinstance(row, dict):
                continue
            record = self.cleaner.normalize_record(row, dataset_id, index)
            self.records[record["id"]] = record
            records.append(record)

        self._set_task(task_id, "running", "normalizing", 15, "Normalizing JD records.")
        self.cleaner.mark_invalid(records)

        self._set_task(task_id, "running", "deduplicating", 45, "Detecting duplicate JD records.")
        duplicate_groups = self.duplicate_detector.detect(dataset_id, records, self.records)
        self._apply_record_versions(records)

        self._set_task(task_id, "running", "quality_scoring", 70, "Scoring JD quality.")
        analysis_time = datetime.now(timezone.utc)
        for record in records:
            self.cleaner.apply_cleaning_rules(record)
            self.freshness.apply_freshness_rules(record, analysis_time=analysis_time)
            record["quality_score"] = self.freshness.quality_score(record)

        self._set_task(task_id, "running", "reporting", 90, "Generating cleaning report.")
        report = self._build_report(
            task_id,
            dataset_id,
            records,
            duplicate_groups,
            task.get("options", {}),
            analysis_time=analysis_time,
        )
        task["result"] = {"report_id": report["report_id"], "dataset_id": dataset_id}
        self._set_task(task_id, "success", "completed", 100, "Ingestion task completed.")
        task["processed_records"] = len(records)

    def _build_report(
        self,
        task_id: str,
        dataset_id: str,
        records: list[dict[str, Any]],
        duplicate_groups: list[dict[str, Any]],
        options: dict[str, Any] | None = None,
        analysis_time: datetime | None = None,
    ) -> dict[str, Any]:
        report_id = self._new_id("clean")
        status_counts = Counter(record["cleaning_status"] for record in records)
        for group in duplicate_groups:
            group["report_id"] = report_id
            self.duplicate_groups[group["group_id"]] = group

        valid_count = status_counts.get("valid", 0)
        source_stats = self._source_stats(records)
        options = options or {}
        report = {
            "report_id": report_id,
            "id": report_id,
            "task_id": task_id,
            "dataset_id": dataset_id,
            "raw_count": len(records),
            "invalid_format_count": status_counts.get("invalid_format", 0),
            "exact_duplicate_count": status_counts.get("exact_duplicate", 0),
            "near_duplicate_count": status_counts.get("near_duplicate", 0),
            "template_count": status_counts.get("template_jd", 0),
            "expired_count": sum(
                1 for record in records if record.get("freshness_status") == "expired"
            ),
            "soft_noise_count": sum(1 for record in records if record["soft_noise_count"] > 0),
            "valid_count": valid_count,
            "independent_evidence_cluster_count": valid_count + len(duplicate_groups),
            "source_stats": source_stats,
            "time_window_stats": self.freshness.time_window_stats(
                records,
                custom_start=options.get("custom_start"),
                custom_end=options.get("custom_end"),
                analysis_time=analysis_time,
            ),
            "history_version_count": sum(1 for record in records if record.get("history_version_number", 1) > 1),
            "recruitment_agency_count": sum(1 for record in records if record.get("is_recruitment_agency")),
            "created_at": self._now(),
        }
        self.reports[report_id] = report
        return report

    def _apply_record_versions(self, records: list[dict[str, Any]]) -> None:
        for record in records:
            history_key = self._record_history_key(record)
            record["history_key"] = history_key
            if not history_key:
                record["history_version_number"] = 1
                record["previous_record_id"] = None
                record["is_latest_version"] = True
                continue
            existing_ids = self.record_history[history_key]
            previous_record_id = existing_ids[-1] if existing_ids else None
            record["history_version_number"] = len(existing_ids) + 1
            record["previous_record_id"] = previous_record_id
            record["is_latest_version"] = True
            if previous_record_id and previous_record_id in self.records:
                self.records[previous_record_id]["is_latest_version"] = False
                self.records[previous_record_id]["next_record_id"] = record["id"]
            existing_ids.append(record["id"])

    def _record_history_key(self, record: dict[str, Any]) -> str:
        for field in ("source_job_key", "normalized_source_url"):
            value = str(record.get(field) or "")
            if value:
                return value
        company = str(record.get("company_group") or record.get("normalized_company_name") or "")
        title = str(record.get("normalized_title") or "")
        city = str(record.get("normalized_city") or record.get("city") or "")
        if company and title:
            return "|".join(part for part in (company, title, city) if part)
        return ""

    def _source_stats(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            by_source[record["source_name"] or "unknown"].append(record)
        stats = []
        for source_name, items in sorted(by_source.items()):
            valid = sum(1 for item in items if item["cleaning_status"] == "valid")
            stats.append(
                {
                    "source_name": source_name,
                    "raw_count": len(items),
                    "valid_count": valid,
                    "valid_rate": round(valid / len(items), 4) if items else 0,
                }
            )
        return stats

    def _incremental_candidate_records(
        self,
        current_dataset_id: str,
        current_records: list[dict[str, Any]] | None = None,
        options: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if options is None:
            options = {}
        injected = options.get("database_duplicate_candidates")
        if isinstance(injected, list):
            return [item for item in injected if isinstance(item, dict)]
        db_candidates = self._database_incremental_candidate_records(current_records or [], options)
        if db_candidates:
            return db_candidates
        return [
            record
            for record in self.records.values()
            if record.get("dataset_id") != current_dataset_id
            and record.get("cleaning_status") in {"valid", "expired"}
        ]

    def _database_incremental_candidate_records(
        self,
        current_records: list[dict[str, Any]],
        options: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if not settings.governance_storage_enabled or not settings.governance_storage_database_url:
            return []
        candidates_by_id: dict[str, dict[str, Any]] = {}
        engine = None
        try:
            engine = create_engine(settings.governance_storage_database_url, pool_pre_ping=True)
            with Session(engine) as session:
                repository = NormalizedJdDuplicateCandidateRepository(session)
                for record in current_records:
                    if record.get("cleaning_status") != "valid":
                        continue
                    for candidate in repository.list_candidates(record):
                        candidate_id = str(candidate.get("record_id") or candidate.get("id") or "")
                        if candidate_id:
                            candidates_by_id[candidate_id] = candidate
            return list(candidates_by_id.values())
        except Exception as exc:  # noqa: BLE001 - duplicate governance must fail open.
            options["_duplicate_candidate_warning"] = f"database candidate recall failed: {exc}"
            return []
        finally:
            if engine is not None:
                engine.dispose()

    def _read_json(self, path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8"))

    def _write_json(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _write_manual_raw_blocks(
        self,
        output_path: Path,
        dataset: dict[str, Any],
        rows: list[dict[str, Any]],
    ) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="\n") as file:
            for index, row in enumerate(rows, start=1):
                raw_text = self._manual_raw_text(row)
                metadata = {
                    "record_type": "manual_upload",
                    "source_name": row.get("source_name") or "manual_upload",
                    "source_domain": row.get("source_domain") or "",
                    "detail_url": row.get("source_url") or row.get("url") or "",
                    "job_id": row.get("job_id") or f"manual_{index}",
                    "uploaded_file": dataset.get("file_name"),
                    "file_type": dataset.get("file_type"),
                    "row_index": index,
                    "crawled_at": self._now(),
                    "list_item_raw": row,
                }
                file.write(f"===== JD {index} START =====\n")
                file.write("metadata_and_list_item_raw:\n")
                file.write(json.dumps(metadata, ensure_ascii=False, indent=2))
                file.write("\n\ndetail_jd_text_raw:\n")
                file.write(raw_text)
                if not raw_text.endswith("\n"):
                    file.write("\n")
                file.write(f"===== JD {index} END =====\n\n")

    def _normalize_raw_blocks_with_llm(
        self,
        task_id: str,
        raw_blocks_path: Path,
        normalized_output: Path,
        options: dict[str, Any],
    ) -> dict[str, Any]:
        task_dir = normalized_output.parents[1]
        failed_output = task_dir / "failed" / "manual_upload_normalization_failed_jds.jsonl"
        retry_output = task_dir / "retry" / "manual_upload_retry_normalized_jds.json"
        retry_failed_output = task_dir / "failed" / "manual_upload_retry_failed_jds.jsonl"
        payload = {
            **options,
            "llm_concurrency": int(
                options.get("llm_concurrency") or MAX_LLM_CONCURRENCY
            ),
        }
        heartbeat_stop = self._start_manual_llm_heartbeat(task_id)
        try:
            counts = normalize_source_files(
                inputs={"manual_upload": raw_blocks_path},
                outputs={"manual_upload": normalized_output},
                failed_outputs={"manual_upload": failed_output},
                payload=payload,
                progress_callback=lambda completed, total, source, succeeded: (
                    self._manual_normalization_progress(
                        task_id,
                        completed,
                        total,
                        source,
                        succeeded,
                        35,
                        65,
                        "llm_normalizing",
                    )
                ),
            )
        finally:
            heartbeat_stop.set()
        first_payload = self._read_json(normalized_output)
        records = [
            item
            for item in first_payload.get("records", [])
            if isinstance(item, dict)
        ]
        failed_count = self._count_jsonl_records(failed_output)
        retry_record_count = 0
        remaining_issues = list(first_payload.get("issues", []))

        if failed_count:
            self._set_task(
                task_id,
                "running",
                "retrying_llm_normalization",
                65,
                f"Retrying {failed_count} failed manually uploaded JD records.",
            )
            retry_payload = dict(payload)
            retry_payload.update(
                {
                    "normalize_limit": 0,
                    "normalize_delay": max(
                        float(payload.get("normalize_delay") or 0.5), 1.0
                    ),
                    "timeout": max(int(payload.get("timeout") or 90), 120),
                    "max_retries": max(int(payload.get("max_retries") or 2), 4),
                }
            )
            retry_heartbeat_stop = self._start_manual_llm_heartbeat(task_id)
            try:
                retry_counts = normalize_source_files(
                    inputs={"manual_upload": failed_output},
                    outputs={"manual_upload": retry_output},
                    failed_outputs={"manual_upload": retry_failed_output},
                    payload=retry_payload,
                    input_format="failed_jsonl",
                    progress_callback=lambda completed, total, source, succeeded: (
                        self._manual_normalization_progress(
                            task_id,
                            completed,
                            total,
                            source,
                            succeeded,
                            65,
                            70,
                            "retrying_llm_normalization",
                        )
                    ),
                )
            finally:
                retry_heartbeat_stop.set()
            retry_record_count = retry_counts.get("manual_upload", 0)
            retry_normalized_payload = self._read_json(retry_output)
            records.extend(
                item
                for item in retry_normalized_payload.get("records", [])
                if isinstance(item, dict)
            )
            remaining_issues = list(retry_normalized_payload.get("issues", []))

        for record in records:
            record["source_name"] = record.get("source_name") or "manual_upload"
            record["normalization_input"] = "manual_upload"
        self._write_json(
            normalized_output,
            {
                "source": "manual_upload",
                "normalizer": "spark_x2",
                "model": str(options.get("model") or os.getenv("SPARK_MODEL", "xsparkx2")),
                "normalized_at": self._now(),
                "record_count": len(records),
                "failed_count": self._count_jsonl_records(retry_failed_output)
                if failed_count
                else 0,
                "retry_record_count": retry_record_count,
                "records": records,
                "issues": remaining_issues,
            },
        )
        if not records:
            raise RuntimeError("LLM normalization produced no valid records.")
        return {
            "llm_concurrency": min(
                MAX_LLM_CONCURRENCY,
                max(1, int(payload["llm_concurrency"])),
            ),
            "normalization_count": counts.get("manual_upload", 0),
            "normalization_failed_count": failed_count,
            "normalization_failed_path": self._display_path(failed_output),
            "normalization_checkpoint_path": self._display_path(
                normalized_output.with_suffix(".partial.jsonl")
            ),
            "retry_record_count": retry_record_count,
            "retry_failed_count": self._count_jsonl_records(retry_failed_output)
            if failed_count
            else 0,
            "retry_normalized_output_path": self._display_path(retry_output)
            if retry_record_count
            else None,
            "retry_failed_path": self._display_path(retry_failed_output)
            if failed_count
            else None,
        }

    def _manual_normalization_progress(
        self,
        task_id: str,
        completed: int,
        total: int,
        source: str,
        succeeded: bool,
        progress_start: int,
        progress_end: int,
        stage: str,
    ) -> None:
        task = self.tasks.get(task_id)
        if task is not None:
            task["processed_records"] = completed
        progress = progress_start + int(
            (progress_end - progress_start) * completed / max(total, 1)
        )
        self._set_task(
            task_id,
            "running",
            stage,
            progress,
            f"Normalized {completed}/{total} manually uploaded JD records; "
            f"latest source {source} "
            f"{'succeeded' if succeeded else 'entered retry queue'}.",
        )

    def _start_manual_llm_heartbeat(self, task_id: str) -> threading.Event:
        stop_event = threading.Event()

        def heartbeat() -> None:
            waited_seconds = 0
            while not stop_event.wait(5):
                task = self.tasks.get(task_id)
                if task is None or task.get("status") != "running":
                    return
                stage = str(task.get("stage") or "")
                if stage not in {"llm_normalizing", "retrying_llm_normalization"}:
                    continue
                waited_seconds += 5
                completed = int(task.get("processed_records") or 0)
                total = int(task.get("total_records") or 0)
                self._set_task(
                    task_id,
                    "running",
                    stage,
                    int(task.get("progress") or 35),
                    f"LLM requests are active: {completed}/{total} completed; "
                    f"current wait {waited_seconds}s.",
                )

        threading.Thread(
            target=heartbeat,
            name=f"manual-llm-heartbeat-{task_id}",
            daemon=True,
        ).start()
        return stop_event

    @staticmethod
    def _count_jsonl_records(path: Path) -> int:
        if not path.exists():
            return 0
        try:
            return sum(
                1
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        except OSError:
            return 0

    def _write_knowledge_graph_outputs(
        self,
        task_dir: Path,
        graphs: list[dict[str, Any]],
    ) -> list[str]:
        graph_dir = task_dir / "graph"
        paths: list[str] = []
        primary_output = graph_dir / "job_knowledge_graph.json"
        if len(graphs) == 1:
            self._write_json(primary_output, graphs[0])
            paths.append(self._display_path(primary_output))
        elif primary_output.exists():
            primary_output.unlink()
        for graph in graphs:
            graph_id = str(graph.get("graph_id") or "").strip()
            if not graph_id:
                continue
            graph_output = graph_dir / f"{graph_id}.json"
            self._write_json(graph_output, graph)
            paths.append(self._display_path(graph_output))
        return paths

    def _manual_raw_text(self, row: dict[str, Any]) -> str:
        raw_text = row.get("raw_text") or row.get("jd_text") or row.get("description")
        if raw_text:
            return str(raw_text).strip()
        return json.dumps(row, ensure_ascii=False, indent=2)

    def _extract_normalized_records(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if not isinstance(payload, dict):
            return []
        records = payload.get("records")
        if isinstance(records, list):
            return [item for item in records if isinstance(item, dict)]
        data = payload.get("data")
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            return [item for item in data["records"] if isinstance(item, dict)]
        return []

    def _stage_payload(
        self,
        source_task_id: str,
        dataset_id: str,
        stage: str,
        source_input_path: Path,
        records: list[dict[str, Any]],
        duplicate_groups: list[dict[str, Any]] | None = None,
        upstream_issues: list[Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        status_counts = Counter(record.get("cleaning_status", "unknown") for record in records)
        payload = {
            "source_task_id": source_task_id,
            "dataset_id": dataset_id,
            "stage": stage,
            "source_input_path": self._display_path(source_input_path),
            "generated_at": self._now(),
            "record_count": len(records),
            "status_counts": dict(status_counts),
            "records": records,
            "duplicate_groups": duplicate_groups or [],
            "upstream_issues": upstream_issues or [],
        }
        if extra:
            payload.update(extra)
        return payload

    def _display_path(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.repo_root))
        except ValueError:
            return str(path)

    def _prepare_task_workspace(self, task_id: str) -> Path:
        task_dir = (self.repo_root / "Data" / task_id).resolve()
        self._ensure_under(task_dir, (self.repo_root / "Data").resolve())
        for subdir in (
            "raw",
            "normalized",
            "failed",
            "retry",
            "cleaned",
            "governed",
            "graph",
            "reports",
        ):
            (task_dir / subdir).mkdir(parents=True, exist_ok=True)
        return task_dir

    def _ensure_under(self, path: Path, root: Path) -> None:
        if path != root and root not in path.parents:
            raise ValueError("Task output path must stay under the repository Data directory.")

    def _set_task(
        self, task_id: str, status: str, stage: str, progress: int, message: str
    ) -> None:
        task = self.tasks[task_id]
        task.update(
            {
                "status": status,
                "stage": stage,
                "progress": progress,
                "message": message,
                "updated_at": self._now(),
            }
        )
        self._log(task_id, "info", stage, message)

    def _log(self, task_id: str, level: str, stage: str, message: str) -> None:
        self.task_log_entries[task_id].append(
            {
                "id": self._new_id("log"),
                "task_id": task_id,
                "level": level,
                "stage": stage,
                "message": message,
                "created_at": self._now(),
            }
        )

    def _require_task(self, task_id: str) -> dict[str, Any]:
        if task_id not in self.tasks:
            raise KeyError(f"Task {task_id} does not exist.")
        return self.tasks[task_id]

    def _require_record(self, record_id: str) -> dict[str, Any]:
        if record_id not in self.records:
            raise KeyError(f"Record {record_id} does not exist.")
        return self.records[record_id]

    def _page(self, items: list[dict[str, Any]], page: int, page_size: int) -> dict[str, Any]:
        page = max(page, 1)
        page_size = max(min(page_size, 100), 1)
        total = len(items)
        start = (page - 1) * page_size
        end = start + page_size
        total_pages = (total + page_size - 1) // page_size if total else 0
        return {
            "items": items[start:end],
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": total_pages,
        }

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid4().hex[:12]}"

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()


data_governance_service = DataGovernanceService()
