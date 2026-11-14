from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal, engine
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


def test_upload_resume_persists_file_and_metadata() -> None:
    with TestClient(app) as client:
        user = register_test_user(client)
        response = client.post(
            "/api/v1/resumes",
            files={"file": ("candidate.PDF", b"%PDF-resume content", "application/pdf")},
        )

    assert response.status_code == 201
    payload = response.json()
    assert payload["code"] == 0
    assert payload["data"]["status"] == "uploaded"
    assert payload["data"]["size_bytes"] == 19
    assert payload["data"]["sha256"] == sha256(b"%PDF-resume content").hexdigest()
    assert payload["data"]["security_scan_status"] == "basic_checks_passed"
    stored_files = list((TEST_ROOT / "resumes").rglob("original.pdf"))
    assert len(stored_files) == 1
    assert stored_files[0].read_bytes() == b"%PDF-resume content"
    with SessionLocal() as session:
        resume = session.scalar(
            select(Resume).where(Resume.id == payload["data"]["resume_id"])
        )
    assert resume is not None
    assert resume.owner_id == user["id"]
    assert resume.original_filename == "candidate.PDF"
    assert resume.size_bytes == 19
    assert resume.sha256 == sha256(b"%PDF-resume content").hexdigest()


def test_upload_rejects_unsupported_extension() -> None:
    with TestClient(app) as client:
        register_test_user(client)
        response = client.post(
            "/api/v1/resumes",
            files={"file": ("candidate.exe", b"binary", "application/octet-stream")},
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400102
    assert response.json()["details"]["supported_types"] == ["pdf", "doc", "docx", "txt", "jpg", "jpeg", "png", "webp"]


def test_upload_rejects_empty_file() -> None:
    with TestClient(app) as client:
        register_test_user(client)
        response = client.post(
            "/api/v1/resumes",
            files={"file": ("candidate.pdf", b"", "application/pdf")},
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400103


def test_upload_rejects_file_over_limit_and_removes_partial_file() -> None:
    with TestClient(app) as client:
        register_test_user(client)
        response = client.post(
            "/api/v1/resumes",
            files={"file": ("candidate.pdf", b"x" * 33, "application/pdf")},
        )

    assert response.status_code == 413
    assert response.json()["code"] == 413101
    assert response.json()["details"]["max_size_bytes"] == 32
    assert not list((TEST_ROOT / "resumes").rglob("original.pdf"))


def test_delete_uploaded_resume_removes_database_record_and_file() -> None:
    with TestClient(app) as client:
        register_test_user(client)
        uploaded = client.post(
            "/api/v1/resumes",
            files={"file": ("cancel.pdf", b"%PDF-cancel upload", "application/pdf")},
        )
        resume_id = uploaded.json()["data"]["resume_id"]
        stored_files = list((TEST_ROOT / "resumes").rglob("original.pdf"))
        assert len(stored_files) == 1

        deleted = client.delete(f"/api/v1/resumes/{resume_id}")

    assert deleted.status_code == 200
    assert deleted.json()["data"] == {"resume_id": resume_id, "deleted": True}
    assert not stored_files[0].exists()
    with SessionLocal() as session:
        assert session.get(Resume, resume_id) is None


def test_upload_plain_text_extracts_original_lines() -> None:
    from app.services.talent_profile.document_parser import extract_document

    with TestClient(app) as client:
        register_test_user(client)
        response = client.post("/api/v1/resumes", files={"file": ("test.TXT", "技能：Python".encode("gb18030"), "text/plain")})
    assert response.status_code == 201
    document = extract_document(next((TEST_ROOT / "resumes").rglob("original.txt")))
    assert document.source_lines[0].text == "技能：Python"


def test_reject_disguised_image_and_binary_text() -> None:
    with TestClient(app) as client:
        register_test_user(client)
        for name in ("bad.png", "bad.txt"):
            response = client.post("/api/v1/resumes", files={"file": (name, b"\x00binary", "application/octet-stream")})
            assert response.status_code == 400
    assert not list((TEST_ROOT / "resumes").rglob("original.*"))
