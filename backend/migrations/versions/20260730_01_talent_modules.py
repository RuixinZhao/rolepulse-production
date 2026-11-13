"""Initial talent profile, matching diagnosis and career path schema."""

from alembic import op
from sqlalchemy import MetaData

from app.db.base import Base
from app.domain.auth import models as auth_models  # noqa: F401
from app.domain.career_path import models as career_models  # noqa: F401
from app.domain.emerging_role_radar import models as emerging_role_models  # noqa: F401
from app.domain.matching_diagnosis import models as matching_models  # noqa: F401
from app.domain.talent_profile import profile as profile_models  # noqa: F401
from app.domain.talent_profile import resume as resume_models  # noqa: F401
from app.domain.talent_profile import skill_governance as skill_governance_models  # noqa: F401

revision = "20260730_01"
down_revision = None
branch_labels = None
depends_on = None


INITIAL_TABLES = (
    "auth_user", "auth_session", "login_audit", "role_application",
    "resumes", "skill_catalog", "resume_parse_tasks", "resume_profiles",
    "profile_revisions", "talent_jobs", "talent_job_versions", "match_results",
    "jd_analyses", "capability_models", "talent_reports", "skill_relations",
    "learning_resources", "path_plans", "path_simulations",
)


def _initial_metadata() -> MetaData:
    """Reconstruct this revision rather than using the current ORM schema."""
    metadata = MetaData()
    for table_name in INITIAL_TABLES:
        Base.metadata.tables[table_name].to_metadata(metadata)

    columns_added_later = {
        "role_application": {"source_candidate_id", "source_snapshot_json"},
        "resumes": {
            "owner_id", "sha256", "security_scan_status", "security_scan_details",
        },
        "resume_profiles": {
            "source_blocks", "parse_diagnostics", "unclassified_blocks",
        },
        "learning_resources": {
            "description", "covered_skill_ids", "prerequisite_skill_ids",
            "quality_score", "last_verified_at",
        },
    }
    for table_name, column_names in columns_added_later.items():
        table = metadata.tables[table_name]
        for index in list(table.indexes):
            if any(column.name in column_names for column in index.columns):
                table.indexes.remove(index)
        for column_name in column_names:
            table._columns.remove(table.c[column_name])
    return metadata


def upgrade() -> None:
    _initial_metadata().create_all(bind=op.get_bind())


def downgrade() -> None:
    for name in (
        "path_simulations", "path_plans", "learning_resources", "skill_relations",
        "talent_reports", "capability_models", "jd_analyses", "match_results",
        "talent_job_versions", "talent_jobs", "profile_revisions", "resume_profiles",
        "resume_parse_tasks", "skill_catalog", "resumes", "role_application",
        "login_audit", "auth_session", "auth_user",
    ):
        op.drop_table(name)
