from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text

from app.db.session import SessionLocal, _ensure_resume_owner_column, engine
from app.domain.talent_profile.profile import ResumeProfile
from app.domain.talent_profile.resume import Resume
from app.main import app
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


def test_resume_data_isolated_between_authenticated_users() -> None:
    with TestClient(app) as client:
        owner = register_test_user(client, "owner")
        uploaded = client.post(
            "/api/v1/resumes",
            files={"file": ("owner.pdf", b"%PDF-Python", "application/pdf")},
        )
        assert uploaded.status_code == 201
        resume_id = uploaded.json()["data"]["resume_id"]
        assert client.post(f"/api/v1/resumes/{resume_id}/parse").status_code == 202

        owner_resumes = client.get("/api/v1/resumes")
        assert [item["resume_id"] for item in owner_resumes.json()["data"]] == [resume_id]

        client.post("/api/v1/auth/logout")
        other = register_test_user(client, "other")

        assert client.get("/api/v1/resumes").json()["data"] == []
        assert client.get(f"/api/v1/resumes/{resume_id}").status_code == 404
        assert client.post(f"/api/v1/resumes/{resume_id}/parse").status_code == 404
        assert client.get(f"/api/v1/resumes/{resume_id}/profile").status_code == 404
        assert client.delete(f"/api/v1/resumes/{resume_id}").status_code == 404
        assert client.post(
            "/api/v1/matches",
            json={"resume_id": resume_id, "job_id": "role_001"},
        ).status_code == 404
        assert client.post(
            "/api/v1/path-plans",
            json={
                "resume_id": resume_id,
                "job_id": "role_001",
                "plan_weeks": 8,
                "hours_per_week": 10,
            },
        ).status_code == 404

        other_upload = client.post(
            "/api/v1/resumes",
            files={"file": ("other.pdf", b"%PDF-Git", "application/pdf")},
        )
        assert other_upload.status_code == 201
        other_resume_id = other_upload.json()["data"]["resume_id"]

    with SessionLocal() as session:
        owner_resume = session.get(Resume, resume_id)
        other_resume = session.get(Resume, other_resume_id)
        owner_profile = session.scalar(
            select(ResumeProfile).where(ResumeProfile.resume_id == resume_id)
        )

    assert owner_resume is not None and owner_resume.owner_id == owner["id"]
    assert other_resume is not None and other_resume.owner_id == other["id"]
    assert owner_profile is not None and owner_profile.owner_id == owner["id"]


def test_resume_endpoints_require_login() -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/resumes").status_code == 401
        assert client.post(
            "/api/v1/resumes",
            files={"file": ("anonymous.pdf", b"%PDF-test", "application/pdf")},
        ).status_code == 401


def test_existing_sqlite_database_gets_resume_owner_column() -> None:
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    legacy_engine = create_engine(f"sqlite:///{TEST_ROOT / 'legacy.db'}")
    with legacy_engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE resumes (id VARCHAR(39) PRIMARY KEY, original_filename VARCHAR(255))"
        ))

    _ensure_resume_owner_column(legacy_engine)

    columns = {column["name"] for column in inspect(legacy_engine).get_columns("resumes")}
    indexes = {index["name"] for index in inspect(legacy_engine).get_indexes("resumes")}
    legacy_engine.dispose()
    assert "owner_id" in columns
    assert "ix_resumes_owner_id" in indexes
