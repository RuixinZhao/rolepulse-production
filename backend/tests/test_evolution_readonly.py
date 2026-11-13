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
    result = service.list_jobs()
    assert result[0]['id'] == 'r1'
    assert result[0]['jd_count'] == expected['current']['raw_jd_count']
    assert result[0]['company_count'] == expected['current']['company_count']
    assert service._analysis(role)['matched_record_count'] == 1
