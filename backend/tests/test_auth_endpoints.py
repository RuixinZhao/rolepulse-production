from uuid import uuid4

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.services.auth import AuthService, ROLE_HR


def test_personal_registration_creates_cookie_session_and_restores_user() -> None:
    account = f"candidate-{uuid4().hex[:8]}@example.com"
    with TestClient(app) as client:
        registered = client.post(
            "/api/v1/auth/register",
            json={
                "account": account,
                "password": "RolePulse2026!",
                "display_name": "测试用户",
                "consent": True,
            },
        )
        assert registered.status_code == 201
        assert registered.json()["data"]["user"]["role"] == "ROLE_USER"
        assert "rolepulse_session=" in registered.headers["set-cookie"]
        assert "HttpOnly" in registered.headers["set-cookie"]

        current = client.get("/api/v1/auth/me")
        assert current.status_code == 200
        assert current.json()["data"]["display_name"] == "测试用户"

        sessions = client.get("/api/v1/auth/sessions")
        assert sessions.status_code == 200
        assert sessions.json()["data"][0]["current"] is True

        logged_out = client.post("/api/v1/auth/logout")
        assert logged_out.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401


def test_login_type_does_not_allow_frontend_role_selection() -> None:
    account = f"hr-{uuid4().hex[:8]}@example.com"
    password = "RolePulseHR2026!"
    with TestClient(app) as client:
        with SessionLocal() as session:
            AuthService(session).create_system_user(
                account,
                password,
                "测试企业 HR",
                ROLE_HR,
                enterprise_id="enterprise_test",
            )

        wrong_entry = client.post(
            "/api/v1/auth/login",
            json={
                "account": account,
                "password": password,
                "login_type": "personal",
                "remember_me": False,
            },
        )
        assert wrong_entry.status_code == 403

        logged_in = client.post(
            "/api/v1/auth/login",
            json={
                "account": account,
                "password": password,
                "login_type": "organization",
                "remember_me": True,
            },
        )
        assert logged_in.status_code == 200
        user = logged_in.json()["data"]["user"]
        assert user["role"] == "ROLE_HR"
        assert user["enterprise_id"] == "enterprise_test"
        assert "Max-Age=" in logged_in.headers["set-cookie"]
