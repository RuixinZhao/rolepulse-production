import os
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient


TEST_ROOT = Path(__file__).parent / ".runtime"
os.environ["BACKEND_DATABASE_URL"] = f"sqlite:///{(TEST_ROOT / 'test.db').as_posix()}"
os.environ["BACKEND_RESUME_STORAGE_DIR"] = str(TEST_ROOT / "resumes")
os.environ["KNOWLEDGE_GRAPH_STORE_PATH"] = str(TEST_ROOT / "knowledge-graphs")
os.environ["BACKEND_MAX_RESUME_SIZE_BYTES"] = "32"


def register_test_user(
    client: TestClient,
    label: str = "candidate",
) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "account": f"{label}-{uuid4().hex[:10]}@example.com",
            "password": "RolePulse2026!",
            "display_name": f"测试用户 {label}",
            "consent": True,
        },
    )
    assert response.status_code == 201
    return response.json()["data"]["user"]
