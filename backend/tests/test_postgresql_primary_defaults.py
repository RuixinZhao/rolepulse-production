from pathlib import Path

from app.core.config import DEFAULT_PRIMARY_DATABASE_URL
from scripts.migrate_sqlite_business_data import TABLE_ORDER, _normalize_resume_path


ROOT = Path(__file__).resolve().parents[1]


def test_primary_database_default_is_postgresql() -> None:
    assert DEFAULT_PRIMARY_DATABASE_URL.startswith("postgresql+")


def test_legacy_matching_catalogue_is_not_reimported() -> None:
    assert "talent_jobs" not in TABLE_ORDER
    assert "talent_job_versions" not in TABLE_ORDER
    assert "capability_models" not in TABLE_ORDER


def test_absolute_resume_paths_are_normalized_for_container_use() -> None:
    original = (ROOT / "storage" / "resumes" / "example.pdf").resolve()
    normalized, changed = _normalize_resume_path(str(original))

    assert changed is True
    assert normalized == "storage/resumes/example.pdf"


def test_compose_constructs_postgresql_url_without_sqlite_fallback() -> None:
    compose = (ROOT.parent / "docker-compose.yml").read_text(encoding="utf-8")

    assert "BACKEND_DATABASE_URL: postgresql+psycopg2://" in compose
    assert "sqlite:////app/backend/runtime/jobgraph.db" not in compose
