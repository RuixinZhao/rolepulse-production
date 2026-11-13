import json

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.base import Base
from app.domain.career_path.models import SkillRelation
from app.domain.matching_diagnosis.models import Job
from app.domain.talent_profile.profile import SkillCatalog
from app.services.demo_seed_service import seed_demo_data
from app.services.talent_profile.profile_service import extract_resume_text
from tests.conftest import TEST_ROOT


def test_seed_catalog_has_approved_competition_scale() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            seed_demo_data(session, settings.seed_data_dir)
            assert session.scalar(select(func.count()).select_from(SkillCatalog)) == 180
            assert session.scalar(select(func.count()).select_from(Job)) == 12
            assert session.scalar(select(func.count()).select_from(SkillRelation)) >= 150
    finally:
        engine.dispose()


def test_synthetic_resume_and_gold_assets_are_readable() -> None:
    root = TEST_ROOT.parents[1] / "tests" / "fixtures"
    resumes = sorted((root / "resumes").glob("synthetic_*"))
    annotations = sorted((root / "annotations").glob("synthetic_*.json"))
    assert len(resumes) == 30
    assert len(annotations) == 12
    assert "Python" in extract_resume_text(resumes[0])
    assert json.loads(annotations[0].read_text(encoding="utf-8"))["privacy"] == "synthetic"
