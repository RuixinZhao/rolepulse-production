import json
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.domain.career_path import models as career_models  # noqa: F401
from app.domain.matching_diagnosis.models import CapabilityModel, Job, JobVersion
from app.domain.talent_profile import profile as profile_models  # noqa: F401
from app.domain.talent_profile import resume as resume_models  # noqa: F401
from app.services.data_governance.matching_catalog_sync import (
    sync_sqlite_matching_catalog,
)


def test_sqlite_catalog_sync_is_idempotent(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'catalog.db').as_posix()}")
    Base.metadata.create_all(engine)
    source = tmp_path / "source.db"
    with sqlite3.connect(source) as source_connection:
        source_connection.executescript(
            """
            CREATE TABLE skill_catalog (
                id TEXT PRIMARY KEY, name TEXT, aliases TEXT, category TEXT,
                difficulty INTEGER, estimated_hours INTEGER, source_type TEXT,
                source_note TEXT, version TEXT
            );
            CREATE TABLE talent_jobs (
                id TEXT PRIMARY KEY, name TEXT, industry TEXT, description TEXT,
                source_type TEXT, active INTEGER
            );
            CREATE TABLE talent_job_versions (
                id TEXT PRIMARY KEY, job_id TEXT, version TEXT,
                target_level TEXT, requirements TEXT, responsibilities TEXT
            );
            """
        )
        source_connection.executemany(
            "INSERT INTO skill_catalog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("skill-python", "Python", "[]", "技术", 2, 20, "fixture", None, "v1"),
                ("skill-sql", "SQL", "[]", "技术", 2, 16, "fixture", None, "v1"),
            ],
        )
        source_connection.executemany(
            "INSERT INTO talent_jobs VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("job-data", "数据工程师", "互联网", "数据平台开发", "fixture", 1),
                ("job-ai", "AI 工程师", "人工智能", "AI 系统开发", "fixture", 1),
            ],
        )
        requirement = json.dumps(
            [{
                "skill_id": "skill-python",
                "name": "Python",
                "requirement": "required",
            }],
            ensure_ascii=False,
        )
        responsibilities = json.dumps(["系统开发"], ensure_ascii=False)
        source_connection.executemany(
            "INSERT INTO talent_job_versions VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("job-data-v1", "job-data", "1.0", "junior", requirement, responsibilities),
                ("job-data-v2", "job-data", "2.0", "mid", requirement, responsibilities),
                ("job-ai-v1", "job-ai", "1.0", "mid", requirement, responsibilities),
            ],
        )

    with Session(engine) as session:
        assert sync_sqlite_matching_catalog(session, source) == 2
        assert len(list(session.scalars(select(Job.id)))) == 2
        assert len(list(session.scalars(select(JobVersion.id)))) == 3
        assert len(list(session.scalars(select(CapabilityModel.id)))) == 2
        assert len(list(session.scalars(select(profile_models.SkillCatalog.id)))) == 2

        assert sync_sqlite_matching_catalog(session, source) == 2
        assert len(list(session.scalars(select(Job.id)))) == 2
        assert len(list(session.scalars(select(JobVersion.id)))) == 3
        assert len(list(session.scalars(select(CapabilityModel.id)))) == 2
