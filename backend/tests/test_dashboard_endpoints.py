from fastapi.testclient import TestClient
import pytest

from app.main import app


def test_dashboard_endpoints_return_real_seed_data() -> None:
    with TestClient(app) as client:
        summary = client.get("/api/v1/dashboard/summary")
        trends = client.get("/api/v1/dashboard/trends")
        events = client.get("/api/v1/dashboard/recent-events")

        assert summary.status_code == 200
        assert trends.status_code == 200
        assert events.status_code == 200

        summary_data = summary.json()["data"]
        assert summary_data["job_count"] > 0
        assert summary_data["skill_count"] > 0
        assert summary_data["emerging_role_count"] >= 0
        assert summary_data["last_updated_at"]

        assert trends.json()["data"]
        assert events.json()["data"]


@pytest.mark.parametrize("total,valid", [(60001, 59622), (0, 0)])
def test_summary_uses_database_jd_counts(monkeypatch, total, valid) -> None:
    from app.api.v1.endpoints.evaluation_ops import dashboard

    monkeypatch.setattr(dashboard, "get_jd_overview", lambda: {"total": total, "valid": valid})
    with TestClient(app) as client:
        data = client.get("/api/v1/dashboard/summary").json()["data"]
        assert data["jd_total"] == total
        assert data["jd_valid"] == valid


def test_summary_does_not_estimate_jds_when_database_is_unavailable(monkeypatch) -> None:
    from app.api.v1.endpoints.evaluation_ops import dashboard

    monkeypatch.setattr(dashboard, "get_jd_overview", lambda: None)
    with TestClient(app) as client:
        data = client.get("/api/v1/dashboard/summary").json()["data"]
        assert data["jd_total"] is None
        assert data["jd_valid"] is None


def test_summary_does_not_compute_every_role_detail(monkeypatch) -> None:
    from app.services.role_evolution.evolution_service import RoleEvolutionService

    monkeypatch.setattr(RoleEvolutionService, "role_count", lambda self: 17)

    def unexpected(*args, **kwargs):
        raise AssertionError("Summary must not load per-role analyses")

    monkeypatch.setattr(RoleEvolutionService, "emerging_roles", unexpected)
    monkeypatch.setattr(RoleEvolutionService, "list_jobs", unexpected)
    monkeypatch.setattr(RoleEvolutionService, "job_detail", unexpected)
    with TestClient(app) as client:
        data = client.get("/api/v1/dashboard/summary").json()["data"]
        assert data["emerging_role_count"] == 17
