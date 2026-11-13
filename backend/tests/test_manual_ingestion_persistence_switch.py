from dataclasses import replace
import json
from pathlib import Path
import threading
import time

import app.services.data_governance.service as service_module
from app.schemas.data_governance.models import IngestionTaskOptions
from app.services.data_governance.data_collection import parallel_normalization
from app.services.data_governance.service import DataGovernanceService
from app.services.data_governance.governed_jd_projection import (
    to_normalized_jd_db_record,
)


def test_manual_ingestion_persistence_defaults_to_enabled() -> None:
    assert IngestionTaskOptions().persist_to_db is True


def test_manual_ingestion_uses_manual_upload_source_layer() -> None:
    projected = to_normalized_jd_db_record(
        {
            "record_id": "doc_1",
            "normalization_input": "manual_upload",
            "source_name": "manual_upload",
        }
    )
    assert projected["source_layer"] == "manual_upload"


def test_manual_ingestion_reuses_global_parallel_normalizer(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = DataGovernanceService()
    task_id = "task_manual_parallel"
    task_dir = tmp_path / task_id
    for name in ("raw", "normalized", "failed", "retry"):
        (task_dir / name).mkdir(parents=True)
    raw_path = task_dir / "raw" / "manual_raw_jobs.txt"
    blocks: list[str] = []
    for index in range(1, 13):
        blocks.extend(
            [
                f"===== JD {index} START =====\n",
                "metadata_and_list_item_raw:\n",
                json.dumps({"job_id": f"manual_{index}"}),
                "\n\ndetail_jd_text_raw:\n",
                f"Manual JD {index}\n",
                f"===== JD {index} END =====\n\n",
            ]
        )
    raw_path.write_text("".join(blocks), encoding="utf-8")
    now = service._now()
    service.tasks[task_id] = {
        "task_id": task_id,
        "id": task_id,
        "type": "ingestion",
        "status": "running",
        "stage": "llm_normalizing",
        "progress": 35,
        "message": "normalizing",
        "options": {},
        "result": {},
        "created_at": now,
        "updated_at": now,
    }
    lock = threading.Lock()
    active = 0
    maximum = 0

    def fake_normalize(item, _args, _password):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return {"job_id": item.metadata["job_id"]}

    monkeypatch.setattr(
        parallel_normalization,
        "read_spark_api_password",
        lambda: "key:secret",
    )
    monkeypatch.setattr(parallel_normalization, "normalize_one", fake_normalize)

    output = task_dir / "normalized" / "normalized_jds.json"
    result = service._normalize_raw_blocks_with_llm(
        task_id,
        raw_path,
        output,
        {
            "llm_concurrency": 5,
            "normalize_delay": 0,
            "max_retries": 0,
        },
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert 1 < maximum <= 5
    assert payload["record_count"] == 12
    assert result["llm_concurrency"] == 5
    assert result["normalization_failed_count"] == 0
    assert len(
        output.with_suffix(".partial.jsonl").read_text(encoding="utf-8").splitlines()
    ) == 12
    assert service.tasks[task_id]["progress"] == 65


def test_manual_ingestion_file_only_skips_database(tmp_path: Path, monkeypatch) -> None:
    service = DataGovernanceService()
    logs: list[str] = []
    monkeypatch.setattr(
        service,
        "_log",
        lambda _task_id, _level, _stage, message: logs.append(message),
    )

    result = service._persist_task_result(
        "task_manual_file_only",
        {"persist_to_db": False},
        tmp_path / "governed_jd_records.json",
        tmp_path / "_internal_governed_records.json",
    )

    assert result == {
        "enabled": False,
        "status": "skipped",
        "reason": "persist_to_db=false",
    }
    assert logs == [
        "PostgreSQL persistence skipped; governed JD files remain in Data."
    ]


def test_manual_ingestion_persists_shared_governed_payload(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = DataGovernanceService()
    task_id = "task_manual_database"
    service.tasks[task_id] = {
        "task_id": task_id,
        "id": task_id,
        "type": "ingestion",
        "status": "running",
        "stage": "persisting",
        "progress": 96,
        "message": "persisting",
        "options": {"persist_to_db": True},
        "result": {},
        "created_at": service._now(),
        "updated_at": service._now(),
    }
    governed = tmp_path / "governed_jd_records.json"
    internal = tmp_path / "_internal_governed_records.json"
    governed.write_text(json.dumps({"records": [{"record_id": "doc_1"}]}), encoding="utf-8")
    internal.write_text(json.dumps({"records": [], "report": {}}), encoding="utf-8")
    captured: dict[str, object] = {}

    class FakeRepository:
        def __init__(self, database_url: str) -> None:
            captured["database_url"] = database_url

        def replace_task_snapshot(self, **kwargs):
            captured.update(kwargs)
            return {"normalized_jd_count": 1, "dataset_id": "dataset_1"}

        def read_task_records(self, task_id, dataset_id):
            captured["verified_batch"] = (task_id, dataset_id)
            return [{"record_id": "doc_1"}]

    class FakeRoleNormalizationRepository:
        def __init__(self, database_url: str) -> None:
            captured["role_normalization_database_url"] = database_url

        def assign_unassigned(self) -> dict[str, int]:
            return {"approved": 1, "pending": 0, "unmatched": 0}

    monkeypatch.setattr(service_module, "GovernanceStorageRepository", FakeRepository)
    monkeypatch.setattr(
        service_module,
        "RoleNormalizationRepository",
        FakeRoleNormalizationRepository,
    )
    monkeypatch.setattr(
        service_module,
        "settings",
        replace(
            service_module.settings,
            governance_storage_enabled=True,
            governance_storage_database_url="postgresql://test",
        ),
    )

    result = service._persist_task_result(
        task_id,
        {"persist_to_db": True},
        governed,
        internal,
    )

    assert result["status"] == "success"
    assert result["normalized_jd_count"] == 1
    assert result["role_assignment"] == {"approved": 1, "pending": 0, "unmatched": 0}
    assert result["receipt"]["status"] == "verified"
    assert result["receipt"]["stored_count"] == 1
    assert "samples" not in result["receipt"]
    assert captured["verified_batch"] == (task_id, "dataset_1")
    assert captured["database_url"] == "postgresql://test"
    assert captured["role_normalization_database_url"] == "postgresql://test"
    assert captured["governed_payload"] == {"records": [{"record_id": "doc_1"}]}
