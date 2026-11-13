from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.session import SessionLocal
from app.domain.talent_profile.profile import ResumeProfile
from app.main import app
from app.services.talent_profile import profile_service as service
from app.services.talent_profile import resume_full_extractor as extractor
from app.services.talent_profile.document_parser import ExtractedDocument
from tests.conftest import register_test_user
from tests.test_resume_parse_cancellation import setup_function, teardown_function
from sqlalchemy import select


def test_full_extraction_runs_through_persistence(monkeypatch):
    from dataclasses import replace
    configured = replace(settings, resume_semantic_enrichment=True, resume_full_context_extraction=True,
                         resume_llm_base_url="https://unused.example", resume_llm_api_key="test-placeholder")
    monkeypatch.setattr(service, "settings", configured)
    monkeypatch.setattr(extractor, "settings", configured)
    monkeypatch.setattr(service, "extract_document", lambda _: ExtractedDocument("姓名：李明\n项目：检索服务\n负责使用 Python 开发接口", "test"))
    def complete(prompt):
        assert "负责使用 Python 开发接口" in prompt
        return {"basic_info": {"name": "李明"}, "education": [], "experience": [],
                "projects": [{"name": "检索服务", "description": "负责使用 Python 开发接口", "block_ids": ["b0002", "b0003"]}],
                "skills": [{"name": "Python", "evidence_quote": "负责使用 Python 开发接口", "block_ids": ["b0003"], "project_names": ["检索服务"], "personal_use": True}]}
    monkeypatch.setattr(extractor, "default_complete", complete)
    with TestClient(app) as client:
        user = register_test_user(client)
        response = client.post("/api/v1/resumes", files={"file": ("candidate.pdf", b"%PDF-1.4\nAlice Python", "application/pdf")})
        rid = response.json()["data"]["resume_id"]
        with SessionLocal() as session:
            task_id = service.ProfileService(session, user["id"]).create_parse_task(rid).id
        service.run_parse_task(task_id)
        with SessionLocal() as session:
            profile = session.scalar(select(ResumeProfile).where(ResumeProfile.resume_id == rid))
            assert profile is not None
            assert "full-context-evidence-v1" in profile.extraction_method
            assert profile.projects[0]["name"] == "检索服务"
            assert profile.skills[0]["evidence_items"][0]["project_id"] == profile.projects[0]["id"]
            assert profile.parse_diagnostics[0]["code"] == "full_context_extraction"
