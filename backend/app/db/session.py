from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.base import Base


def _ensure_sqlite_directory(database_url: str) -> None:
    prefix = "sqlite:///"
    if database_url.startswith(prefix) and database_url != "sqlite:///:memory:":
        Path(database_url.removeprefix(prefix)).parent.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_directory(settings.database_url)
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False}
    if settings.database_url.startswith("sqlite")
    else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _ensure_resume_columns(target_engine: Engine = engine) -> None:
    inspector = inspect(target_engine)
    if "resumes" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("resumes")}
    with target_engine.begin() as connection:
        if "owner_id" not in columns:
            connection.execute(text("ALTER TABLE resumes ADD COLUMN owner_id VARCHAR(36)"))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_resumes_owner_id ON resumes (owner_id)"
            ))
        if "storage_policy" not in columns:
            connection.execute(text(
                "ALTER TABLE resumes ADD COLUMN storage_policy VARCHAR(32) NOT NULL DEFAULT 'private'"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_resumes_storage_policy ON resumes (storage_policy)"
            ))
        if "talent_pool_visible" not in columns:
            connection.execute(text(
                "ALTER TABLE resumes ADD COLUMN talent_pool_visible BOOLEAN NOT NULL DEFAULT 0"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_resumes_talent_pool_visible ON resumes (talent_pool_visible)"
            ))
        if "original_file_retained" not in columns:
            connection.execute(text(
                "ALTER TABLE resumes ADD COLUMN original_file_retained BOOLEAN NOT NULL DEFAULT 1"
            ))


def _ensure_resume_owner_column(target_engine: Engine = engine) -> None:
    """Backward-compatible entrypoint for legacy resume ownership migrations."""
    _ensure_resume_columns(target_engine)


def _require_migrated_schema(target_engine: Engine = engine) -> None:
    """Prevent a PostgreSQL deployment from silently bypassing Alembic."""
    inspector = inspect(target_engine)
    table_names = set(inspector.get_table_names())
    missing_tables = sorted(set(Base.metadata.tables) - table_names)
    missing_columns: list[str] = []
    for table_name, table in Base.metadata.tables.items():
        if table_name not in table_names:
            continue
        database_columns = {
            column["name"] for column in inspector.get_columns(table_name)
        }
        missing_columns.extend(
            f"{table_name}.{column.name}"
            for column in table.columns
            if column.name not in database_columns
        )

    if "alembic_version" not in table_names or missing_tables or missing_columns:
        missing = ", ".join(missing_tables[:5])
        details = []
        if missing:
            details.append(f"Missing tables: {missing}.")
        if missing_columns:
            details.append(
                "Missing columns: " + ", ".join(missing_columns[:10]) + "."
            )
        suffix = f" {' '.join(details)}" if details else ""
        raise RuntimeError(
            "Primary database schema is not migrated. Run `alembic upgrade head` "
            "before starting the backend." + suffix
        )


def _ensure_resume_profile_columns(target_engine: Engine = engine) -> None:
    """Add evidence-anchor columns to a resume_profiles table created before them."""

    inspector = inspect(target_engine)
    if "resume_profiles" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("resume_profiles")}
    with target_engine.begin() as connection:
        if "source_blocks" not in columns:
            connection.execute(text(
                "ALTER TABLE resume_profiles ADD COLUMN source_blocks JSON NOT NULL DEFAULT '[]'"
            ))
        if "parse_diagnostics" not in columns:
            connection.execute(text(
                "ALTER TABLE resume_profiles ADD COLUMN parse_diagnostics JSON NOT NULL DEFAULT '[]'"
            ))
        if "unclassified_blocks" not in columns:
            connection.execute(text(
                "ALTER TABLE resume_profiles ADD COLUMN unclassified_blocks JSON NOT NULL DEFAULT '[]'"
            ))


def _ensure_learning_resource_columns(target_engine: Engine = engine) -> None:
    inspector = inspect(target_engine)
    if "learning_resources" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("learning_resources")}
    with target_engine.begin() as connection:
        if "description" not in columns:
            connection.execute(text(
                "ALTER TABLE learning_resources ADD COLUMN description VARCHAR(2000) NOT NULL DEFAULT ''"
            ))
        if "covered_skill_ids" not in columns:
            connection.execute(text(
                "ALTER TABLE learning_resources ADD COLUMN covered_skill_ids JSON NOT NULL DEFAULT '[]'"
            ))
        if "prerequisite_skill_ids" not in columns:
            connection.execute(text(
                "ALTER TABLE learning_resources ADD COLUMN prerequisite_skill_ids JSON NOT NULL DEFAULT '[]'"
            ))
        if "quality_score" not in columns:
            connection.execute(text(
                "ALTER TABLE learning_resources ADD COLUMN quality_score FLOAT NOT NULL DEFAULT 0.5"
            ))
        if "last_verified_at" not in columns:
            connection.execute(text(
                "ALTER TABLE learning_resources ADD COLUMN last_verified_at DATETIME"
            ))


def _ensure_role_application_source_columns(target_engine: Engine = engine) -> None:
    """Migrate pre-existing local SQLite databases without changing old rows."""
    inspector = inspect(target_engine)
    if "role_application" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("role_application")}
    with target_engine.begin() as connection:
        if "source_candidate_id" not in columns:
            connection.execute(text("ALTER TABLE role_application ADD COLUMN source_candidate_id VARCHAR(100)"))
        if "source_snapshot_json" not in columns:
            connection.execute(text("ALTER TABLE role_application ADD COLUMN source_snapshot_json TEXT"))


def init_db() -> None:
    from app.domain.auth.models import AuthSession, AuthUser, LoginAudit  # noqa: F401
    from app.domain.emerging_role_radar.models import RoleApplication  # noqa: F401
    from app.domain.emerging_role_radar.prototype_models import PrototypeDefinition  # noqa: F401
    from app.domain.role_evolution.models import EvolutionReviewCandidate  # noqa: F401
    from app.domain.talent_profile.resume import Resume  # noqa: F401
    from app.domain.talent_profile.profile import (  # noqa: F401
        ProfileRevision,
        ResumeParseTask,
        ResumeProfile,
        SkillCatalog,
    )
    from app.domain.talent_profile.skill_governance import (  # noqa: F401
        SkillCandidate,
        SkillObservation,
        SkillSyncBatch,
    )
    from app.domain.matching_diagnosis.models import (  # noqa: F401
        CapabilityModel,
        JdAnalysis,
        Job,
        JobVersion,
        MatchResult,
        TalentReport,
    )
    from app.domain.career_path.models import (  # noqa: F401
        LearningResource,
        PathPlan,
        PathSimulation,
        SkillRelation,
    )

    if settings.database_auto_create_schema:
        _ensure_sqlite_directory(settings.database_url)
        _ensure_resume_columns()
        Base.metadata.create_all(bind=engine)
        _ensure_role_application_source_columns()
        _ensure_resume_profile_columns()
        _ensure_learning_resource_columns()
    else:
        _require_migrated_schema()
    from app.services.demo_seed_service import seed_demo_data
    from app.services.data_governance.matching_catalog_sync import (
        sync_expanded_benchmark_catalog,
    )
    from app.services.auth import seed_auth_users

    with SessionLocal() as session:
        seed_demo_data(session, settings.seed_data_dir)
        sync_expanded_benchmark_catalog(
            session,
            settings.seed_data_dir / "expanded_rolepulse",
        )
        seed_auth_users(session)


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
