from datetime import date
from types import SimpleNamespace

import pytest

from app.services.role_evolution.evolution_service import EvolutionRole, RoleEvolutionService, RoleEvolutionServiceError
from app.services.role_evolution.temporal_analysis import TemporalEvolutionAnalyzer


AS_OF = date(2026, 11, 14)


def record(key, day, skills, company="A", source="A", **kwargs):
    return dict(record_id=key, published_at=day, skills=skills, company_name=company, source_name=source, **kwargs)


def service_for(records, monkeypatch):
    service = object.__new__(RoleEvolutionService)
    role = EvolutionRole(id="ios", name="iOS开发工程师", industry="技术", description="")
    service._role = lambda _: role
    service.evolution_storage = SimpleNamespace(fetch_governed_jds=lambda _: records)
    monkeypatch.setattr("app.services.role_evolution.evolution_service.TemporalEvolutionAnalyzer",
                        lambda rows: TemporalEvolutionAnalyzer(rows, analysis_date=AS_OF))
    return service


def test_sparse_history_defaults_keeps_gaps_and_scopes_evidence(monkeypatch):
    svc = service_for([
        record("a", "2024-03-05", ["C", "C#", "C++"]),
        record("b", "2025-05-05", ["C", "C++"], requirements=["熟练使用Python。"]),
        record("c", None, ["C++"], crawled_at="2025-05-10"),
        record("d", "2026-01-01", ["年度技能"], raw_payload={"historical_date_precision": "year_only"}),
        record("e", "2027-01-01", ["隔离技能"]),
    ], monkeypatch)
    data = svc.quarter_workspace("ios")
    assert (data["previous_period"], data["current_period"], data["calendar_period"]) == ("2024-Q1", "2025-Q2", "2026-Q4")
    assert data["year_only_jd_count"] == 1 and data["events"] == []
    skills = {s["skill"]: s for s in data["skills"]}
    assert set(skills) == {"C", "C#", "C++", "Python"}
    assert len({row["skill_id"] for row in skills.values()}) == 4
    assert skills["C"]["previous_mentions"] == skills["C"]["current_mentions"] == 1
    assert skills["C"]["previous_rate"] == 1 and skills["C"]["current_rate"] == 0.5
    assert skills["C#"]["current_rate"] == 0
    assert data["comparison"]["current_sample"]["jd_count"] == 2
    assert data["comparison"]["current_sample"]["observation_only_count"] == 1
    assert data["periods"][-1]["year_only_excluded_count"] == 1
    assert data["comparison"]["evidence_count"] == 3
    assert data["annual_periods"][-1]["year_only_jd_count"] == 1
    assert {row["skill"] for row in data["skill_options"]} == set(skills) | {"年度技能"}
    assert all(point["range"] < "2025-07-01" for point in data["trend"]["points"])
    assert any(point["weight"] is None for point in data["trend"]["points"])
    evidence = svc.quarter_evidences("ios", "2024-Q1", "2025-Q2", skills["Python"]["skill_id"])
    assert len(evidence) == 1 and evidence[0]["period_id"] == "2025-Q2" and "Python" in evidence[0]["excerpt"]

    empty = svc.quarter_workspace("ios", "2025-Q2", "2026-Q4")
    assert all(row["current_rate"] is None and row["delta"] is None for row in empty["skills"])
    assert not empty["comparison"]["sample_assessment"]["sufficient"]
    for pair in [("2025-Q2", "2024-Q1"), ("2024-Q1", "2024-Q1"), ("1990-Q0", "2024-Q1")]:
        with pytest.raises(RoleEvolutionServiceError):
            svc.quarter_workspace("ios", *pair)


def test_reliable_quarters_have_rate_based_events(monkeypatch):
    records = []
    for prefix, day in [("old", "2025-12-10"), ("new", "2026-01-12")]:
        for i in range(10):
            terms = ["Swift"]
            if i < 5 and prefix == "old":
                terms.append("Objective-C")
            if i < 4 and prefix == "new":
                terms.append("UIKit")
            records.append(record(f"{prefix}{i}", day, terms, str(i % 4), str(i % 2)))
    svc = service_for(records, monkeypatch)
    data = svc.quarter_workspace("ios")
    by_skill = {row["skill"]: row for row in data["diffs"]}
    assert data["comparison"]["sample_assessment"]["sufficient"]
    assert data["comparison"]["change_counts"] == {"add": 1, "enhance": 0, "decrease": 0, "remove": 1}
    assert by_skill["Objective-C"]["weight_before"] == 0.5
    assert by_skill["UIKit"]["weight_after"] == 0.4
    assert "2025-Q4_2026-Q1" in by_skill["UIKit"]["related_event_id"]
    for row in data["skills"]:
        evidence = svc.quarter_evidences("ios", data["previous_period"], data["current_period"], row["skill_id"])
        assert {e["id"] for e in evidence} == set(row["previous_evidence_ids"] + row["current_evidence_ids"])


def test_year_only_role_exposes_annual_series_and_no_quarter_claims(monkeypatch):
    svc = service_for([record("x", "2024-01-01", ["Rust"], date_confidence="year")], monkeypatch)
    data = svc.quarter_workspace("ios")
    assert data["year_only_jd_count"] == 1
    assert not data["skills"] and not data["events"]
    assert [p["weight"] for p in data["annual_trend"]["points"]] == [1, None, None]
