import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import _ensure_role_application_source_columns
from app.domain.auth.models import AuthUser
from app.schemas.emerging_role_radar.role_application import RoleApplicationCreate
from app.services.auth import AuthError
from app.services.emerging_role_radar import role_application_service as application_module
from app.services.emerging_role_radar.agent import write_report
from app.services.emerging_role_radar.application_source_snapshot import capture_radar_source
from app.services.emerging_role_radar.candidate_catalog import role_id_for_title
from app.services.emerging_role_radar.role_application_service import RoleApplicationService, serialize_role_application


def _payload(candidate_id=None):
    return RoleApplicationCreate(role_name="新岗位", applicant_company="测试企业", industry="信息技术", scenario="岗位场景", reason="需要新增岗位", responsibilities=["建设数据链路"], tech_stacks=[], skill_points=["Python"], evidence_summary="申请人提供招聘说明", evidence_count=1, source_candidate_id=candidate_id)


def _record():
    return {"record_id": "jd_source_01", "normalized_title": "新岗位", "job_title": "新岗位", "published_at": "2026-04-08", "cleaning_status": "valid", "is_latest_version": True, "company_name": "测试企业", "source_name": "企业官网", "source_url": "https://jobs.example.org/job/1", "responsibilities": ["建设数据链路"], "requirements": ["熟悉 Python"], "skills": ["Python"], "raw_text": "原始岗位描述：建设数据链路，熟悉 Python。"}


def test_submission_captures_server_sources_and_preserves_them_on_resubmit(tmp_path, monkeypatch):
    jd = tmp_path / "governed.json"
    jd.write_text(json.dumps({"records": [_record()]}, ensure_ascii=False), encoding="utf-8")
    config = SimpleNamespace(governed_jds_path=jd, emerging_role_cutoff_date="2026-02-01", emerging_role_agent_output_dir=tmp_path / "analyses", knowledge_graph_store_path=tmp_path / "graphs")
    candidate_id = role_id_for_title("新岗位")
    absent_analysis = capture_radar_source(config, candidate_id)
    assert absent_analysis["analysis"] is None
    assert absent_analysis["analysis_status"] == "unavailable"
    write_report(config, candidate_id, {"schema_version": "emerging-role-agent.v3", "candidate_id": candidate_id, "analysis_id": "analysis-original", "generated_at": "2026-11-11T00:00:00Z"})
    monkeypatch.setattr(application_module, "settings", config)
    engine = create_engine(f"sqlite:///{(tmp_path / 'business.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        hr = AuthUser(id="hr", role="ROLE_HR", display_name="HR", password_hash="unused")
        session.add(hr)
        session.commit()
        service = RoleApplicationService(session)
        application = service.create(_payload(candidate_id), hr)
        result = serialize_role_application(application)
        snapshot = result["source_snapshot"]
        assert result["source_candidate_id"] == candidate_id
        assert snapshot["candidate"]["name"] == "新岗位"
        assert snapshot["analysis"]["analysis_id"] == "analysis-original"
        posting = next(item for item in snapshot["recruitment_evidence"]["job_postings"] if item["id"] == "jd_source_01")
        assert posting["raw_text"].startswith("原始岗位描述")
        assert posting["association_type"] == "direct_title"
        jd.write_text('{"records": []}', encoding="utf-8")
        updated = service.update_and_resubmit(application.id, _payload(candidate_id), hr)
        assert serialize_role_application(updated)["source_snapshot"] == snapshot
        with pytest.raises(AuthError) as error:
            service.update_and_resubmit(application.id, _payload("other_candidate"), hr)
        assert error.value.http_status == 409
    engine.dispose()


def test_unknown_source_rejected_and_manual_application_has_no_source(tmp_path, monkeypatch):
    jd = tmp_path / "governed.json"
    jd.write_text('{"records": []}', encoding="utf-8")
    config = SimpleNamespace(governed_jds_path=jd, emerging_role_cutoff_date="2026-02-01", emerging_role_agent_output_dir=tmp_path / "analyses")
    monkeypatch.setattr(application_module, "settings", config)
    engine = create_engine(f"sqlite:///{(tmp_path / 'business.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        hr = AuthUser(id="hr", role="ROLE_HR", display_name="HR", password_hash="unused")
        session.add(hr)
        session.commit()
        service = RoleApplicationService(session)
        with pytest.raises(AuthError):
            service.create(_payload("missing"), hr)
        manual = service.create(_payload(), hr)
        assert serialize_role_application(manual)["source_snapshot"] is None
    engine.dispose()


def test_existing_sqlite_rows_remain_readable_after_additive_upgrade(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE role_application (id VARCHAR(36) PRIMARY KEY)"))
        conn.execute(text("INSERT INTO role_application (id) VALUES ('old')"))
    _ensure_role_application_source_columns(engine)
    _ensure_role_application_source_columns(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id, source_candidate_id, source_snapshot_json FROM role_application")).one() == ("old", None, None)
    engine.dispose()


def test_alembic_upgrade_from_empty_database_includes_source_columns(tmp_path):
    database = tmp_path / "migration.db"
    env = os.environ.copy()
    env["BACKEND_DATABASE_URL"] = f"sqlite:///{database.as_posix()}"
    env["GOVERNANCE_STORAGE_ENABLED"] = "false"
    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend, env=env, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stderr
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    with engine.connect() as conn:
        rows = conn.execute(text("PRAGMA table_info(role_application)")).all()
        assert {"source_candidate_id", "source_snapshot_json"} <= {row[1] for row in rows}
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "20261113_05"
    engine.dispose()
