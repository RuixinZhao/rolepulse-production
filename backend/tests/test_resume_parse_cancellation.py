from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.domain.talent_profile.profile import ResumeParseTask
from app.domain.talent_profile.resume import Resume
from app.main import app
from app.services.talent_profile.profile_service import ProfileService, run_parse_task
from tests.conftest import TEST_ROOT, register_test_user


def _remove_runtime_files() -> None:
    engine.dispose()
    if not TEST_ROOT.exists():
        return
    for path in sorted(TEST_ROOT.rglob("*"), reverse=True):
        if path.is_file():
            path.unlink()
        else:
            path.rmdir()
    TEST_ROOT.rmdir()


def setup_function() -> None:
    _remove_runtime_files()


def teardown_function() -> None:
    _remove_runtime_files()


def test_cancelled_resume_parse_task_stays_cancelled() -> None:
    with TestClient(app) as client:
        user = register_test_user(client)
        uploaded = client.post(
            "/api/v1/resumes",
            files={"file": ("candidate.pdf", b"%PDF-1.4\nAlice Python", "application/pdf")},
        )
        assert uploaded.status_code == 201
        resume_id = uploaded.json()["data"]["resume_id"]

        with SessionLocal() as session:
            task = ProfileService(session, user["id"]).create_parse_task(resume_id)
            task_id = task.id

        cancelled = client.post(f"/api/v1/resumes/{resume_id}/parse/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["data"]["task_id"] == task_id
        assert cancelled.json()["data"]["status"] == "cancelled"
        assert cancelled.json()["data"]["stage"] == "cancelled"

        status = client.get(f"/api/v1/resumes/{resume_id}/parse-status")
        assert status.status_code == 200
        assert status.json()["data"]["status"] == "cancelled"

    run_parse_task(task_id)

    with SessionLocal() as session:
        task = session.get(ResumeParseTask, task_id)
        resume = session.scalar(select(Resume).where(Resume.id == resume_id))
        assert task is not None
        assert task.status == "cancelled"
        assert resume is not None
        assert resume.status == "uploaded"
