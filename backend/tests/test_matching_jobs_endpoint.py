from fastapi.testclient import TestClient

from app.main import app


def test_matching_jobs_reads_operational_catalog_not_governance_jobs() -> None:
    """The matching selector must remain available without role-evolution I/O."""
    with TestClient(app) as client:
        response = client.get("/api/v1/matches/jobs")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload
    assert all(item["status"] == "active" for item in payload)
    assert all(item["current_version"] for item in payload)
