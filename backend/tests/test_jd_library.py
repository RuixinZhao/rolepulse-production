"""Exercise the JD lifecycle through FastAPI and an isolated migrated PostgreSQL."""

import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.data_governance import provenance
from app.main import app
from app.repositories.data_governance.evolution_storage import EvolutionStorageRepository
from app.repositories.data_governance.governance_storage import GovernanceStorageRepository
from app.repositories.data_governance.knowledge_graph_source import KnowledgeGraphSourceRepository
from app.services.auth import ROLE_ADMIN, ROLE_HR


def test_library_archive_restore_and_snapshot_replacement(monkeypatch):
    database_url = os.getenv("TEST_JD_LIBRARY_DATABASE_URL")
    if not database_url:
        pytest.skip("requires an isolated, Alembic-migrated PostgreSQL database")
    engine = create_engine(database_url)
    monkeypatch.setattr(provenance, "settings", SimpleNamespace(
        governance_storage_database_url=database_url,
    ))
    user = SimpleNamespace(id="jd_test_admin", role=ROLE_ADMIN)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)

    insert_records = text("""
        INSERT INTO core.normalized_jds (record_id, dataset_id, job_title, published_at)
        VALUES ('jd_library_test_old', 'dataset_jd_library_test', '后端开发', current_date - 400),
               ('jd_library_test_new', 'dataset_jd_library_test', '后端测试', current_date)
    """)
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO core.datasets (dataset_id, name, source_type)
            VALUES ('dataset_jd_library_test', 'JD library test', 'manual_upload')
        """))
        connection.execute(insert_records)

    try:
        client = TestClient(app)
        base = "/api/v1/data-provenance/jds"
        body = {"record_ids": ["jd_library_test_old"], "status": "archived", "reason": "招聘已结束"}

        user.role = ROLE_HR
        assert client.get(base).status_code == 403
        assert client.patch(f"{base}/status", json=body).status_code == 403
        user.role = ROLE_ADMIN

        listed = client.get(base, params={"freshness": "expired", "keyword": "后端"}).json()["data"]
        assert [row["record_id"] for row in listed["items"]] == ["jd_library_test_old"]
        assert listed["items"][0]["status"] == "active"
        beyond = client.get(base, params={"page": 3, "page_size": 1, "keyword": "后端"}).json()["data"]
        assert beyond["items"] == [] and beyond["total"] == 2
        assert client.patch(f"{base}/status", json={**body, "reason": ""}).status_code == 422
        missing = client.patch(f"{base}/status", json={
            **body, "record_ids": [*body["record_ids"], "jd_missing"],
        })
        assert missing.status_code == 404
        assert client.get(base, params={"status": "archived"}).json()["data"]["total"] == 0

        updated = client.patch(f"{base}/status", json=body)
        assert updated.json()["data"]["changed_count"] == 1
        assert client.patch(f"{base}/status", json=body).json()["data"]["changed_count"] == 0
        assert client.get(base).json()["data"]["total"] == 1

        with engine.begin() as connection:
            connection.execute(text("DELETE FROM core.normalized_jds WHERE dataset_id = 'dataset_jd_library_test'"))
            connection.execute(insert_records)
        archived = client.get(base, params={"status": "archived"}).json()["data"]["items"]
        assert [(row["record_id"], row["reason"]) for row in archived] == [
            ("jd_library_test_old", "招聘已结束"),
        ]
        evolution = EvolutionStorageRepository(database_url, engine)
        assert [row["record_id"] for row in evolution.fetch_governed_jds()] == ["jd_library_test_new"]
        graph = KnowledgeGraphSourceRepository(database_url, engine=engine)
        assert {row["record_id"]: row["discard_reason"] for row in graph.load()["records"]} == {
            "jd_library_test_new": None,
            "jd_library_test_old": "library_archived",
        }

        restored = client.patch(f"{base}/status", json={**body, "status": "active", "reason": ""})
        assert restored.json()["data"]["changed_count"] == 1
        assert client.get(base, params={"status": "archived"}).json()["data"]["items"] == []
        assert len(evolution.fetch_governed_jds()) == 2

        record_id = "jd_library_test_old"
        edit_path = f"{base}/{record_id}"
        edit = {
            "changes": {"title": "后端研发工程师", "company": "示例企业"},
            "reason": "核对招聘页",
            "edit_version": client.get(base, params={"keyword": record_id}).json()["data"]["items"][0]["edit_version"],
        }
        user.role = ROLE_HR
        assert client.patch(edit_path, json=edit).status_code == 403
        user.role = ROLE_ADMIN
        assert client.patch(edit_path, json={**edit, "changes": {"raw_text": "改写原文"}}).status_code == 422
        assert client.patch(edit_path, json={**edit, "reason": " "}).status_code == 422
        assert client.patch(edit_path, json=edit).json()["data"] == {"changed": True}
        assert client.patch(edit_path, json=edit).json()["data"] == {"changed": False}
        assert client.patch(edit_path, json={**edit, "changes": {"title": "过时的编辑"}}).status_code == 409
        corrected = client.get(base, params={"keyword": "示例企业"}).json()["data"]["items"][0]
        assert corrected["title"] == "后端研发工程师"
        assert client.patch(edit_path, json={
            **edit, "changes": {"city": "上海"}, "edit_version": corrected["edit_version"],
        }).json()["data"] == {"changed": True}

        storage = GovernanceStorageRepository(database_url, engine)
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM core.normalized_jds WHERE record_id = :id"), {"id": record_id})
            storage._upsert_records(connection, [{
                "record_id": record_id, "dataset_id": "dataset_jd_library_test",
                "job_title": "后端开发", "raw_text": "原始招聘文本",
                "normalized_title": "旧标准化名称", "normalized_company_name": "旧企业", "normalized_city": "北京",
            }])
            raw = connection.execute(text("""
                SELECT job_title, raw_text FROM core.normalized_jds WHERE record_id = :id
            """), {"id": record_id}).one()
            assert raw == ("后端开发", "原始招聘文本")
            audit = connection.execute(text("""
                SELECT field, before_value, after_value, changed_by, reason
                FROM core.jd_library_edits WHERE record_id = :id ORDER BY id
            """), {"id": record_id}).all()
            assert audit == [
                ("title", "后端开发", "后端研发工程师", "jd_test_admin", "核对招聘页"),
                ("company", None, "示例企业", "jd_test_admin", "核对招聘页"),
                ("city", None, "上海", "jd_test_admin", "核对招聘页"),
            ]
        corrected = client.get(base, params={"keyword": "上海"}).json()["data"]["items"][0]
        assert (corrected["title"], corrected["company"], corrected["city"]) == ("后端研发工程师", "示例企业", "上海")
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM core.datasets WHERE dataset_id = 'dataset_jd_library_test'"))
            connection.execute(text("DELETE FROM core.jd_library_status WHERE record_id = 'jd_library_test_old'"))
            connection.execute(text("DELETE FROM core.jd_library_edits WHERE record_id = 'jd_library_test_old'"))
        engine.dispose()
