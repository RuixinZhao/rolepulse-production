from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.repositories.data_governance.knowledge_graph_source import KnowledgeGraphSourceRepository
from app.repositories.data_governance.local_knowledge_graph_index import LocalKnowledgeGraphIndex
from app.services.data_governance.knowledge_graph_sync import KnowledgeGraphSyncManager
from app.services.data_governance.spark_knowledge_graph import select_role_candidates
from tests.test_spark_knowledge_graph import draft, governed_record


def pg_record(record_id="jd_1", **values):
    return {
        **governed_record(record_id, "高级数据标注岗"),
        "canonical_role_id": "role_data_annotation",
        "canonical_role_name": "数据标注",
        # psycopg2 returns native date/time objects, not JSON strings.
        "crawled_at": datetime.now(timezone.utc),
        **values,
    }


def manager(tmp_path: Path, **values) -> KnowledgeGraphSyncManager:
    config = replace(settings, **{
        "knowledge_graph_sync_source": "postgresql",
        "knowledge_graph_store_path": tmp_path / "graphs",
        "knowledge_graph_index_path": tmp_path / "index.db",
        "governed_jds_path": tmp_path / "missing.json",
        "knowledge_graph_sync_neo4j": False,
        **values,
    })
    client = Mock()

    async def generate_json(**_):
        return draft().model_dump(mode="json")

    client.generate_json = generate_json
    return KnowledgeGraphSyncManager(config, client_factory=lambda: client)


def run_sync(sync, records, *, force=False):
    task = sync.create_task(force_rebuild=force)
    with patch(
        "app.services.data_governance.knowledge_graph_sync.KnowledgeGraphSourceRepository"
    ) as repository:
        repository.return_value.load.return_value = {"records": records}
        asyncio.run(sync.run_task(task.task_id))
        repository.return_value.close.assert_called_once()
    return sync.get_task(task.task_id)


def test_postgres_generation_reaches_panorama_and_is_idempotent(tmp_path):
    sync = manager(tmp_path)
    rows = [pg_record(), pg_record("jd_2", cleaning_status="exact_duplicate")]
    first = run_sync(sync, rows)

    assert first.status == "succeeded"
    assert first.source == "postgresql"
    assert (first.input_record_count, first.candidate_role_count, first.excluded_record_count) == (2, 1, 1)
    assert first.generated_count == 1
    graph = sync.repository.latest()[0]
    assert graph.role.id == "role_data_annotation"
    assert graph.version_meta.status == "draft"
    assert graph.validate_semantics().valid
    assert {e.source_ref for e in graph.evidences} == {"https://example.test/jd_1"}
    projection = LocalKnowledgeGraphIndex(tmp_path / "index.db").all_visual()
    assert len(projection.nodes) == 2
    assert len(projection.edges) == 1

    second = run_sync(sync, rows)
    assert second.status == "succeeded"
    assert second.generated_count == 0
    assert second.unchanged_count == 1
    assert len(sync.repository.all_versions()) == 1
    restarted = manager(tmp_path)
    assert restarted.get_task(second.task_id) == second


def test_incremental_build_uses_source_after_restart_but_force_runs_model(tmp_path):
    rows = [pg_record(), pg_record("jd_2")]
    first = run_sync(manager(tmp_path), rows)
    assert first.generated_count == 1
    sync = manager(tmp_path)
    with patch.object(sync, "_client_factory", side_effect=AssertionError("Unexpected model call")):
        skipped = run_sync(sync, rows[::-1])
    assert (skipped.status, skipped.skipped_count, skipped.compared_unchanged_count) == ("succeeded", 1, 0)
    assert skipped.graph_ids == first.graph_ids

    with patch.object(sync, "_client_factory", wraps=sync._client_factory) as client:
        forced = run_sync(sync, rows, force=True)
        client.assert_called_once()
    assert forced.force_rebuild
    assert (forced.generated_count, forced.skipped_count, forced.compared_unchanged_count) == (0, 0, 1)

    rows[0]["industry"] = "测试行业"
    changed = run_sync(sync, rows)
    assert (changed.generated_count, changed.skipped_count, changed.compared_unchanged_count) == (1, 0, 0)


def test_force_rebuild_keeps_expert_edits_made_during_generation(tmp_path):
    sync = manager(tmp_path)
    rows = [pg_record()]
    run_sync(sync, rows)
    previous = sync.repository.latest()[0]
    expert = previous.model_copy(deep=True)
    expert.role.definition = "专家在构建期间核实了新的职责。"

    async def generate(_client, _candidate, _catalog):
        sync.repository.replace_draft(expert)
        return draft()

    with patch("app.services.data_governance.knowledge_graph_sync.synthesize_role_draft", generate):
        conflict = run_sync(sync, rows, force=True)
    assert conflict.status == "failed"
    assert "构建期间此岗位图谱已被修改" in next(iter(conflict.role_errors.values()))
    assert conflict.generated_count == 0
    assert sync.repository.all_versions() == (expert,)


def test_legacy_version_without_matching_inputs_requires_one_comparison(tmp_path):
    sync = manager(tmp_path)
    rows = [pg_record()]
    first = run_sync(sync, rows)
    next((sync.repository.root / ".sync" / "input-baselines").glob("*.json")).unlink()
    checked = run_sync(sync, rows)
    assert checked.graph_ids == first.graph_ids
    assert (checked.skipped_count, checked.compared_unchanged_count) == (0, 1)
    assert run_sync(sync, rows).skipped_count == 1


def test_existing_graph_id_survives_source_binding_and_canonical_rename(tmp_path):
    sync = manager(tmp_path, knowledge_graph_sync_source="file")
    source = tmp_path / "missing.json"
    source.write_text(json.dumps({"records": [governed_record("jd_1", "数据标注")]}))
    first = sync.create_task()
    asyncio.run(sync.run_task(first.task_id))
    legacy = sync.repository.latest()[0]

    sync = manager(tmp_path)
    run_sync(sync, [pg_record()])
    # New repository instance simulates a restart; a renamed PG role must not
    # create a duplicate graph or abandon immutable history.
    sync = manager(tmp_path)
    result = run_sync(sync, [pg_record(canonical_role_name="数据标注工程师")])
    assert result.status == "succeeded"
    graph = sync.repository.latest()[0]
    assert len(sync.repository.latest()) == 1
    assert graph.role.id == legacy.role.id
    assert graph.role.name == "数据标注工程师"
    assert graph.version_meta.based_on == legacy.graph_id
    assert sync.repository.get(legacy.graph_id) == legacy


@pytest.mark.parametrize("change,reason", [
    ({"canonical_role_id": None, "canonical_role_name": None}, "approved_primary_role_missing"),
    ({"cleaning_status": "expired"}, "cleaning_status_expired"),
    ({"is_latest_version": False}, "latest_version_not_confirmed"),
    ({"discard_reason": "db_duplicate_of:old"}, "discarded_upstream"),
    ({"compliance_status": "non_conforming_source"}, "compliance_status_not_allowed"),
])
def test_pg_source_preserves_candidate_gates(change, reason):
    candidates, excluded = select_role_candidates({"records": [pg_record(**change)]})
    assert not candidates
    assert excluded[0]["reason"] == reason


def test_approved_canonical_role_groups_title_variants_without_splitting():
    candidates, excluded = select_role_candidates({"records": [
        pg_record(canonical_role_name="前端/客户端开发工程师"),
        pg_record("jd_2", normalized_title="客户端开发", canonical_role_name="前端/客户端开发工程师"),
    ]})
    assert not excluded
    assert len(candidates) == 1
    assert len(candidates[0].records) == 2
    assert candidates[0].role_id == "role_data_annotation"


def test_database_failure_does_not_substitute_file_or_expose_driver_error(tmp_path):
    sync = manager(tmp_path)
    sync._settings.governed_jds_path.write_text(json.dumps({"records": [governed_record("jd_1", "数据标注")]}))
    task = sync.create_task()
    with patch("app.services.data_governance.knowledge_graph_sync.KnowledgeGraphSourceRepository") as repository:
        repository.return_value.load.side_effect = RuntimeError("password=secret")
        asyncio.run(sync.run_task(task.task_id))
        repository.return_value.close.assert_called_once()
    result = sync.get_task(task.task_id)
    assert result.status == "failed"
    assert "PostgreSQL" in result.message
    assert "secret" not in result.message
    assert not sync.repository.all_versions()


def test_empty_pg_source_does_not_call_model(tmp_path):
    sync = manager(tmp_path)
    with patch.object(sync, "_client_factory") as client:
        result = run_sync(sync, [])
    assert result.status == "failed"
    assert "没有治理记录" in result.message
    client.assert_not_called()


def test_unchanged_graph_repairs_failed_neo4j_mirror(tmp_path):
    sync = manager(tmp_path)
    with patch.object(sync, "mirror_graph", side_effect=RuntimeError("Neo4j unavailable")):
        first = run_sync(sync, [pg_record()])
    assert first.generated_count == 1
    with patch.object(sync, "mirror_graph") as mirror:
        second = run_sync(sync, [pg_record()])
    assert second.status == "succeeded"
    assert second.unchanged_count == 1
    mirror.assert_called_once()
    assert len(sync.repository.all_versions()) == 1


def test_pg_query_uses_only_current_approved_primary_assignments():
    # The join is portable SQL: execute it against an isolated core schema to
    # test its semantics, including secondary/pending/historical assignments.
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("ATTACH DATABASE ':memory:' AS core"))
        columns = "record_id source_document_id source_url company_name job_title normalized_title published_at crawled_at compliance_status cleaning_status is_latest_version discard_reason responsibilities requirements skills education normalized_education experience_min_years experience_max_years industry".split()
        connection.execute(text("CREATE TABLE core.normalized_jds (" + ",".join(c + " TEXT" for c in columns) + ")"))
        connection.execute(text("CREATE TABLE core.jd_library_status (record_id TEXT PRIMARY KEY, status TEXT)"))
        connection.execute(text("INSERT INTO core.jd_library_status VALUES ('approved', 'archived')"))
        connection.execute(text("CREATE TABLE core.roles (role_id TEXT, name TEXT)"))
        connection.execute(text("CREATE TABLE core.jd_role_assignments (record_id TEXT,role_id TEXT,assignment_type TEXT,audit_status TEXT,taxonomy_version TEXT)"))
        connection.execute(text("INSERT INTO core.roles VALUES ('role_valid', '标准岗位')"))
        for kind in ("approved", "pending", "secondary", "historical", "unassigned"):
            connection.execute(text("INSERT INTO core.normalized_jds (record_id) VALUES (:id)"), {"id": kind})
            if kind != "unassigned":
                connection.execute(text("INSERT INTO core.jd_role_assignments VALUES (:id,'role_valid',:kind,:audit,:taxonomy)"), {
                    "id": kind,
                    "kind": "secondary" if kind == "secondary" else "primary",
                    "audit": "pending" if kind == "pending" else "approved",
                    "taxonomy": "old" if kind == "historical" else "role-taxonomy-v1",
                })
        connection.execute(text("INSERT INTO core.jd_role_assignments VALUES ('approved','role_valid','primary','approved','old')"))
    repository = KnowledgeGraphSourceRepository("", engine=engine)
    rows = {row["record_id"]: row for row in repository.load()["records"]}
    assert len(rows) == 5
    assert rows["approved"]["canonical_role_id"] == "role_valid"
    assert rows["approved"]["discard_reason"] == "library_archived"
    assert all(rows[kind]["canonical_role_id"] is None for kind in rows if kind != "approved")
    repository.close()


@pytest.mark.parametrize("primary,enabled,expected", [
    ("postgresql+psycopg2://host/db", False, "postgresql"),
    ("sqlite://", True, "postgresql"),
    ("sqlite://", False, "file"),
])
def test_auto_source_selection(tmp_path, primary, enabled, expected):
    sync = manager(tmp_path, knowledge_graph_sync_source="auto", database_url=primary, governance_storage_enabled=enabled)
    assert sync.source == expected


def test_pg_endpoint_creates_background_task_without_legacy_file(tmp_path):
    from fastapi import BackgroundTasks
    from app.api.v1.endpoints.panorama_graph import graph as endpoint

    sync = manager(tmp_path)
    background = BackgroundTasks()
    config = replace(sync._settings, spark_api_password="test-placeholder")
    with patch.object(endpoint, "settings", config), patch.object(endpoint, "sync_manager", sync):
        result = endpoint.create_knowledge_graph_sync_task(background, SimpleNamespace(role="ROLE_ADMIN"), force_rebuild=True)
    assert result.status == "queued"
    assert result.source == "postgresql"
    assert result.force_rebuild
    assert len(background.tasks) == 1
    assert not config.governed_jds_path.exists()


def test_binding_conflict_is_detected_before_writing_new_version(tmp_path):
    sync = manager(tmp_path)
    run_sync(sync, [pg_record()])
    first_graphs = sync.repository.all_versions()
    result = run_sync(sync, [pg_record(canonical_role_id="role_unrelated")])
    assert result.status == "failed"
    assert result.generated_count == 0
    assert sync.repository.all_versions() == first_graphs


def test_one_failed_role_does_not_prevent_other_role_or_index_refresh(tmp_path):
    sync = manager(tmp_path)

    async def generate(_client, candidate, _catalog):
        if candidate.role_id == "role_failure":
            raise ValueError("模型草稿未通过校验")
        return draft()

    with patch("app.services.data_governance.knowledge_graph_sync.synthesize_role_draft", generate):
        result = run_sync(sync, [
            pg_record(canonical_role_id="role_failure", canonical_role_name="失败岗位"),
            pg_record("jd_2"),
        ])
    assert result.status == "partial"
    assert result.generated_count == 1
    assert result.candidate_role_count == 2
    assert list(result.role_errors) == ["失败岗位"]
    assert len(LocalKnowledgeGraphIndex(tmp_path / "index.db").all_visual().edges) == 1


def test_concurrency_is_bounded_and_each_result_is_saved(tmp_path):
    sync = manager(tmp_path, knowledge_graph_sync_concurrency=3)
    active = 0
    peak = 0

    async def generate(_client, _candidate, _catalog):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return draft()

    with patch("app.services.data_governance.knowledge_graph_sync.synthesize_role_draft", generate):
        result = run_sync(sync, [pg_record(
            f"jd_{index}", canonical_role_id=f"role_annotation_{index}",
            canonical_role_name=f"标注岗位{index}",
        ) for index in range(6)])
    assert peak == 3
    assert result.status == "succeeded"
    assert result.generated_count == 6
    assert len(sync.repository.all_versions()) == 6
    assert manager(tmp_path).get_task(result.task_id) == result


def test_sync_requires_spark_credentials_but_does_not_delete_saved_graphs(tmp_path):
    from fastapi import BackgroundTasks, HTTPException
    from app.api.v1.endpoints.panorama_graph import graph as endpoint

    sync = manager(tmp_path, spark_api_password="", spark_app_id="", spark_api_key="", spark_api_secret="")
    run_sync(sync, [pg_record()])
    saved = sync.repository.all_versions()
    with patch.object(endpoint, "settings", sync._settings), patch.object(endpoint, "sync_manager", sync):
        with pytest.raises(HTTPException) as error:
            endpoint.create_knowledge_graph_sync_task(BackgroundTasks(), SimpleNamespace(role="ROLE_ADMIN"))
    assert error.value.status_code == 503
    assert sync.repository.all_versions() == saved


def test_recent_tasks_restore_terminal_state_after_restart(tmp_path):
    sync = manager(tmp_path)
    queued = sync.create_task()
    assert sync.recent_tasks()[0].status == 'queued'
    restarted = manager(tmp_path)
    recent = restarted.recent_tasks()
    assert recent[0].task_id == queued.task_id
    assert recent[0].status == 'failed'
    assert '已保存的图谱版本保留' in recent[0].message
    corrupt = restarted.repository.root / '.sync' / 'tasks' / 'kg_sync_broken.json'
    corrupt.write_text('not json')
    assert len(restarted.recent_tasks()) == 1
