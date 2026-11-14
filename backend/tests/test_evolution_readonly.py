"""Production reads should not perform whole-dataset classification writes."""
from types import SimpleNamespace
from datetime import date
from app.services.role_evolution.evolution_service import RoleEvolutionService, EvolutionRole
from app.services.role_evolution.temporal_analysis import TemporalEvolutionAnalyzer


def test_catalog_and_detail_analysis_do_not_assign_unmatched_records():
    service = object.__new__(RoleEvolutionService)
    role = EvolutionRole(id='r1', name='Python工程师', industry='IT', description='')
    records = [{'record_id':'jd1', 'published_at':date.today().isoformat(),
                'company_name':'Example', 'source_name':'example', 'skills':['Python'],
                'cleaning_status':'valid', 'is_latest_version':True}]
    def unexpected_write():
        raise AssertionError('A read request attempted whole-dataset classification')
    service.role_normalization = SimpleNamespace(assign_unassigned=unexpected_write)
    service.evolution_storage = SimpleNamespace(fetch_governed_jds=lambda role_id:records)
    service._roles = lambda:[role]
    expected = TemporalEvolutionAnalyzer(records).analyze(role.name, [], records_are_assigned=True)
    current = expected["current"]
    service.evolution_storage.role_catalog_counts = lambda as_of: {
        role.id: {"matched_record_count": 1, "jd_count": current["raw_jd_count"], "company_count": current["company_count"]}
    }
    result = service.list_jobs()
    assert result[0]['id'] == 'r1'
    assert result[0]['jd_count'] == expected['current']['raw_jd_count']
    assert result[0]['company_count'] == expected['current']['company_count']
    assert service._analysis(role)['matched_record_count'] == 1


def test_empty_current_quarter_has_no_numeric_delta_or_exit_in_services():
    import asyncio

    role = EvolutionRole(id="ios", name="iOS开发工程师", industry="技术", description="")
    records = [{"record_id": str(i), "published_at": "2026-08-14", "skills": ["Swift"],
                "company_name": f"企业{i % 11}", "source_name": f"来源{i % 4}"} for i in range(12)]
    service = object.__new__(RoleEvolutionService)
    analysis = TemporalEvolutionAnalyzer(records, analysis_date=date(2026, 11, 14)).analyze(
        role.name, [], records_are_assigned=True)
    service._role = lambda _: role
    service._analysis = lambda _: analysis
    service.evidences = lambda _: []

    trend = service.skill_trend(role.id, "skill_swift", "quarter")
    assert trend["previous_weight"] == 1
    assert trend["current_weight"] is None and trend["delta"] is None
    assert [p["weight"] for p in trend["points"]][-2:] == [1, None]
    assert trend["points"][-1]["jd_count"] == 0
    assert service.events(role.id) == []
    assert service.diff(role.id) == []
    overview = service.version_comparison({"role_id": role.id})
    assert overview["previous_sample"]["jd_count"] == 12
    assert overview["current_sample"]["jd_count"] == 0
    assert not overview["sample_assessment"]["sufficient"]
    assert not any(overview["change_counts"].values())
    assert "暂无法判断" in service.report({"job_id": role.id})["summary"]
    assert "暂无法判断" in asyncio.run(service.ai_analysis({"job_id": role.id}))["executive_opinion"]
