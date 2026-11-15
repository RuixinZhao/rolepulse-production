from dataclasses import replace
import json

from fastapi.testclient import TestClient
import pytest

from app.main import app


@pytest.fixture
def radar_file(monkeypatch, tmp_path):
    from app.api.v1.endpoints.evaluation_ops import dashboard

    path = tmp_path / "governed.json"
    monkeypatch.setattr(dashboard, "settings", replace(
        dashboard.settings, governed_jds_path=path, emerging_role_cutoff_date="2025-01-01",
    ))
    return path


def test_dashboard_endpoints_return_observed_counts(radar_file) -> None:
    def row(title, day, **extra):
        return {"job_title": title, "published_at": day, "company_name": "A", "source_name": "S",
                "cleaning_status": "valid", **extra}

    radar_file.write_text(json.dumps({"records": [
        row("Early", "2024-12-01", cleaning_status="exact_duplicate"), row("Early", "2025-01-03"),
        row("A", "2025-02-02"), row("A", "2025-04-03"), row("B", "2025-04-01"),
        row("Undated", ""), row("Future", "2099-01-01"), row("Undisclosed", "2025-04-01", company_name=""),
    ]}))
    with TestClient(app) as client:
        data = client.get("/api/v1/dashboard/summary").json()["data"]
        radar = data["radar"]
        assert data["job_count"] > 0 and data["skill_count"] > 0
        assert data["emerging_role_count"] == len(radar["roles"]) == 2
        assert radar["record_count"] == 8
        assert [(r["name"], r["effective_jd_count"]) for r in radar["roles"]] == [("B", 1), ("A", 2)]
        assert radar["roles"][1]["company_count"] == radar["roles"][1]["source_count"] == 1
        assert [(p["date"], p["value"]) for p in radar["trends"]] == [
            ("2025-02", 1), ("2025-03", 0), ("2025-04", 1),
        ]
        assert client.get("/api/v1/dashboard/trends").json()["data"] == radar["trends"]
        assert client.get("/api/v1/dashboard/recent-events").json()["data"]
        assert data["matching_accuracy"] is None


def test_role_variants_keep_separate_ids_and_months(radar_file):
    records = [
        {"job_title": f"AI 应用开发工程师（{tag}）(A12345)", "normalized_title": f"AI应用开发工程师（{tag}）",
         "company_name": "A", "cleaning_status": "valid", "published_at": day}
        for tag, day in [("Java开发", "2025-03-01"), ("全栈", "2025-04-01")]
    ]
    radar_file.write_text(json.dumps(records))
    with TestClient(app) as client:
        radar = client.get("/api/v1/dashboard/summary").json()["data"]["radar"]
    roles = radar["roles"]
    assert len({role["id"] for role in roles}) == 2
    assert {role["display_name"] for role in roles} == {"AI 应用开发工程师"}
    assert [role["tags"] for role in roles] == [["全栈"], ["Java开发"]]
    assert [month["value"] for month in radar["trends"]] == [1, 1]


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


def test_missing_and_empty_snapshot_are_distinct(radar_file) -> None:
    with TestClient(app) as client:
        def summary():
            return client.get("/api/v1/dashboard/summary").json()["data"]
        for invalid in [None, "{}", "invalid", "[null]"]:
            if invalid is not None:
                radar_file.write_text(invalid)
            assert summary()["emerging_role_count"] is None
            assert client.get("/api/v1/dashboard/trends").status_code == 503
        radar_file.write_text("[]")
        assert summary()["emerging_role_count"] == 0
        assert summary()["radar"]["trends"] == []


def test_review_metric_counts_only_submitted_applications(radar_file):
    from app.api.v1.endpoints.evaluation_ops.dashboard import get_summary
    from app.domain.emerging_role_radar.models import RoleApplication
    from app.db.session import SessionLocal

    radar_file.write_text("[]")
    with TestClient(app), SessionLocal() as session:
        previous = get_summary(session)["data"]["pending_review_count"]
        for state in ["submitted", "approved"]:
            session.add(RoleApplication(
                id="dashboard-test-" + state, applicant_user_id="test", role_name="test",
                applicant_company="", applicant_name="", industry="", scenario="", reason="",
                responsibilities_json="[]", tech_stacks_json="[]", skill_points_json="[]",
                evidence_summary="", status=state,
            ))
        session.flush()
        assert get_summary(session)["data"]["pending_review_count"] == previous + 1
        session.rollback()
