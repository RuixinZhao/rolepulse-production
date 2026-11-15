from dataclasses import replace
from pathlib import Path

from sqlalchemy import create_engine, text

from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.repositories.data_governance.governance_storage import GovernanceStorageRepository
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.schemas.data_governance.knowledge_graph_mutation import KnowledgeGraphNodeUpdate
from app.services.data_governance import library_overview
from app.services.data_governance.knowledge_graph_mutation import KnowledgeGraphMutationService


def test_jd_overview_aggregates_stored_rows_and_distinct_companies():
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
            connection.exec_driver_sql("""
                CREATE TABLE core.normalized_jds (
                    cleaning_status TEXT, normalized_company_name TEXT, company_name TEXT,
                    source_name TEXT, source_layer TEXT
                )
            """)
            connection.execute(text("""
                INSERT INTO core.normalized_jds VALUES
                ('valid', 'Example', 'Example Ltd', 'Example Careers', 'leading_company'),
                ('exact_duplicate', ' example ', 'Another display name', ' example careers ', 'leading_company'),
                ('near_duplicate', '', 'Example', 'Job Site', 'platform'),
                ('valid', NULL, 'Studio', 'Job Site', 'platform'),
                ('invalid_format', NULL, ' ', 'unknown', NULL)
            """))
        repository = GovernanceStorageRepository("", engine=engine)
        assert repository.read_library_overview() == {
            "total": 5, "valid": 2, "duplicate": 2, "company_count": 2,
            "source_count": 2,
            "companies": [{"name": "Example", "count": 3}, {"name": "Studio", "count": 1}],
            "top_companies": [{"name": "Example", "count": 3}, {"name": "Studio", "count": 1}],
            "source_layers": [
                {"layer": "leading_company", "count": 2},
                {"layer": "platform", "count": 2},
                {"layer": "unclassified", "count": 1},
            ],
        }
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM core.normalized_jds"))
        assert repository.read_library_overview() == {
            "total": 0, "valid": 0, "duplicate": 0, "company_count": 0,
            "source_count": 0, "companies": [], "top_companies": [], "source_layers": [],
        }
        with engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO core.normalized_jds VALUES ('valid', :company, NULL, NULL, NULL)
            """), [{"company": f"Company {index}"} for index in range(9)])
        summary = repository.read_library_overview()
        assert len(summary["companies"]) == summary["company_count"] == 9
        assert summary["top_companies"] == summary["companies"][:8]
    finally:
        engine.dispose()


def test_graph_counts_roles_separately_from_versions_when_jd_store_is_unconfigured(tmp_path, monkeypatch):
    monkeypatch.setattr(library_overview, "settings", replace(
        library_overview.settings, governance_storage_database_url="", knowledge_graph_store_path=tmp_path,
    ))
    fixture = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    graph = JobKnowledgeGraph.model_validate_json(fixture.read_bytes())
    repository = FileKnowledgeGraphRepository(tmp_path)
    repository.save(graph)
    KnowledgeGraphMutationService(repository).update_node(
        graph.graph_id, "skill_python", KnowledgeGraphNodeUpdate(name="Python 工程化"),
    )

    assert library_overview.get_library_overview() == {
        "jd": None,
        "graphs": {"role_count": 1, "version_count": 2, "published": 1, "draft": 1},
    }


def test_active_evidence_average_uses_stored_scores_only():
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS core")
            connection.exec_driver_sql("CREATE TABLE core.evidence_items (status TEXT, confidence REAL)")
        repository = GovernanceStorageRepository("", engine=engine)
        assert repository.read_active_evidence_overview() == {"total": 0, "scored": 0, "average": None}
        with engine.begin() as connection:
            connection.exec_driver_sql("""INSERT INTO core.evidence_items VALUES
                ('active', 0), ('active', 0.9), ('active', NULL), ('expired', 1)""")
        assert repository.read_active_evidence_overview() == {"total": 3, "scored": 2, "average": 0.45}
    finally:
        engine.dispose()
