import asyncio
from types import SimpleNamespace

from app.services.role_evolution.evolution_service import RoleEvolutionService


def test_quarter_report_and_ai_use_only_selected_observations(monkeypatch):
    service = object.__new__(RoleEvolutionService)
    service._role = lambda _: SimpleNamespace(name="iOS开发工程师")
    workspace = {
        "comparison": {"role_id": "ios", "sample_assessment": {"sufficient": False, "message": "样本较少"},
                       "previous_sample": {"jd_count": 2}, "current_sample": {"jd_count": 12}, "evidence_count": 0},
        "previous_period": "2026-Q2", "current_period": "2026-Q3",
        "skills": [{"skill_id": "swift", "skill": "Swift", "previous_rate": 0.5, "current_rate": 0.75}],
        "diffs": [], "events": [],
    }
    def selected(job_id, old, new):
        assert (job_id, old, new) == ("ios", "2026-Q2", "2026-Q3")
        return workspace
    service.quarter_workspace = selected
    payload = {"job_id": "ios", "previous_period": "2026-Q2", "current_period": "2026-Q3", "scope_mode": "quarter"}
    report = service.report(payload)
    assert "2026-Q2 → 2026-Q3" in report["title"]
    assert report["sections"][1]["bullets"] == ["Swift：50.0% → 75.0%"]
    assert report["sample_sufficient"] is False
    def unexpected(*args):
        raise AssertionError("Insufficient samples should return the local quarter summary")
    monkeypatch.setattr("app.services.role_evolution.evolution_service.build_spark_client", unexpected)
    response = asyncio.run(service.ai_analysis(payload))
    assert "2026-Q2 → 2026-Q3" in response["executive_opinion"]
