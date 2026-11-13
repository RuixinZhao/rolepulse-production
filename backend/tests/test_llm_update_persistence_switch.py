from pathlib import Path

from app.schemas.data_governance.models import LlmUpdateTaskCreateRequest
from app.services.data_governance.data_collection.service import LlmUpdateService


def test_jd_persistence_switch_defaults_to_enabled() -> None:
    request = LlmUpdateTaskCreateRequest(keywords=["AI"])
    assert request.persist_to_db is True


def test_jd_persistence_switch_skips_repository_but_keeps_file_result(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = LlmUpdateService()
    logs: list[str] = []

    def fail_if_persisted(*_args, **_kwargs):
        raise AssertionError("database persistence must not run")

    monkeypatch.setattr(service, "_persist_governance_storage", fail_if_persisted)
    monkeypatch.setattr(
        service,
        "_log",
        lambda _task_id, _level, message: logs.append(message),
    )

    result = service._persist_task_result(
        "llm_update_file_only",
        {"persist_to_db": False},
        tmp_path / "governed_jds.json",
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


def test_jd_persistence_switch_calls_repository_when_enabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = LlmUpdateService()
    expected = {"status": "success", "normalized_jd_count": 2}
    monkeypatch.setattr(
        service,
        "_persist_governance_storage",
        lambda *_args, **_kwargs: expected,
    )

    result = service._persist_task_result(
        "llm_update_database",
        {"persist_to_db": True},
        tmp_path / "governed_jds.json",
        tmp_path / "_internal_governed_records.json",
    )

    assert result is expected
