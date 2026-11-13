from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.domain.career_path import models as career_models  # noqa: F401
from app.domain.matching_diagnosis.models import Job, JobVersion
from app.domain.talent_profile import profile as profile_models  # noqa: F401
from app.services.data_governance.matching_catalog_sync import (
    sync_expanded_benchmark_catalog,
)


def test_expanded_benchmark_syncs_320_matchable_jobs(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'catalog.db').as_posix()}")
    Base.metadata.create_all(engine)
    dataset_dir = Path(__file__).resolve().parents[1] / "data" / "seed" / "expanded_rolepulse"

    with Session(engine) as session:
        assert sync_expanded_benchmark_catalog(session, dataset_dir) == 320
        assert session.scalar(select(func.count()).select_from(Job)) == 320
        assert session.scalar(select(func.count()).select_from(JobVersion)) == 320
        assert session.scalar(select(func.count(func.distinct(Job.name)))) == 320
        target_levels = Counter(session.scalars(select(JobVersion.target_level)).all())
        assert target_levels == {
            "intern": 40,
            "junior": 40,
            "mid": 120,
            "senior": 40,
            "expert": 80,
        }
        assert all(len(level) <= 32 for level in target_levels)

        assert sync_expanded_benchmark_catalog(session, dataset_dir) == 320
        assert session.scalar(select(func.count()).select_from(Job)) == 320
        assert session.scalar(select(func.count()).select_from(JobVersion)) == 320
