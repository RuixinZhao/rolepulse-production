from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.auth import auth_error_handler
from app.api.v1.endpoints.emerging_role_radar import role_prototypes
from app.services.auth import AuthError, ROLE_ADMIN, ROLE_EXPERT, ROLE_HR, ROLE_USER


def _client_for_role(role: str) -> TestClient:
    app = FastAPI()
    app.include_router(role_prototypes.router, prefix="/role-prototypes")
    app.add_exception_handler(AuthError, auth_error_handler)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role=role)
    return TestClient(app)


def test_only_organization_roles_can_read_role_prototypes(monkeypatch) -> None:
    monkeypatch.setattr(
        role_prototypes,
        "read_prototype_report",
        lambda _: {"schema_version": "role-prototype-radar.v1", "items": []},
    )
    monkeypatch.setattr(
        role_prototypes,
        "trend_keyword_suggestions",
        lambda _: {"items": []},
    )

    for role in (ROLE_HR, ROLE_ADMIN):
        with _client_for_role(role) as client:
            assert client.get("/role-prototypes").status_code == 200
            assert client.get("/role-prototypes/keyword-suggestions").status_code == 200

    for role in (ROLE_USER, ROLE_EXPERT):
        with _client_for_role(role) as client:
            assert client.get("/role-prototypes").status_code == 403
            assert client.get("/role-prototypes/keyword-suggestions").status_code == 403


def test_hr_cannot_create_discovery_task_but_admin_can(monkeypatch) -> None:
    created_with: list[str | None] = []

    def create_task(evidence_task_id: str | None) -> dict[str, str]:
        created_with.append(evidence_task_id)
        return {"task_id": "prototype_discovery_test", "status": "pending"}

    monkeypatch.setattr(role_prototypes.prototype_tasks, "create", create_task)

    with _client_for_role(ROLE_HR) as client:
        forbidden = client.post(
            "/role-prototypes/discovery-tasks",
            json={"evidence_task_id": "external_evidence_test"},
        )
        assert forbidden.status_code == 403
        assert created_with == []

    with _client_for_role(ROLE_ADMIN) as client:
        accepted = client.post(
            "/role-prototypes/discovery-tasks",
            json={"evidence_task_id": "external_evidence_test"},
        )
        assert accepted.status_code == 202
        assert accepted.json()["data"]["task_id"] == "prototype_discovery_test"
        assert created_with == ["external_evidence_test"]


def test_only_admin_can_inspect_discovery_task(monkeypatch) -> None:
    monkeypatch.setattr(
        role_prototypes.prototype_tasks,
        "get",
        lambda task_id: {"task_id": task_id, "status": "pending"},
    )

    with _client_for_role(ROLE_HR) as client:
        response = client.get(
            "/role-prototypes/discovery-tasks/prototype_discovery_test"
        )
        assert response.status_code == 403

    with _client_for_role(ROLE_ADMIN) as client:
        response = client.get(
            "/role-prototypes/discovery-tasks/prototype_discovery_test"
        )
        assert response.status_code == 200
        assert response.json()["data"]["status"] == "pending"
