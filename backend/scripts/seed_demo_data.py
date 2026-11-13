"""Idempotently import generated demo data into the configured database."""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import delete, select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings
from app.db.session import SessionLocal, init_db
from app.domain.career_path.models import (
    LearningResource,
    PathPlan,
    PathSimulation,
    SkillRelation,
)
from app.domain.matching_diagnosis.models import (
    CapabilityModel,
    Job,
    JobVersion,
    MatchResult,
)
from app.domain.talent_profile.profile import SkillCatalog
from app.services.demo_seed_service import seed_demo_data


def _ids(name: str, *, nested_versions: bool = False) -> list[str]:
    path = settings.seed_data_dir / name
    if not path.exists():
        return []
    records = json.loads(path.read_text(encoding="utf-8"))
    if nested_versions:
        return [version["id"] for record in records for version in record.get("versions", [])]
    return [record["id"] for record in records]


def reset_demo_data() -> None:
    skill_ids = _ids("skills.json")
    relation_ids = _ids("skill_relations.json")
    resource_ids = _ids("learning_resources.json")
    job_ids = _ids("jobs.json")
    version_ids = _ids("jobs.json", nested_versions=True)
    capability_ids = [f"capability_{job_id}" for job_id in job_ids]

    with SessionLocal() as session:
        plan_ids = list(session.scalars(select(PathPlan.id).where(PathPlan.job_id.in_(job_ids)))) if job_ids else []
        if plan_ids:
            session.execute(delete(PathSimulation).where(PathSimulation.plan_id.in_(plan_ids)))
            session.execute(delete(PathPlan).where(PathPlan.id.in_(plan_ids)))
        if job_ids:
            session.execute(delete(MatchResult).where(MatchResult.job_id.in_(job_ids)))
        if capability_ids:
            session.execute(delete(CapabilityModel).where(CapabilityModel.id.in_(capability_ids)))
        if version_ids:
            session.execute(delete(JobVersion).where(JobVersion.id.in_(version_ids)))
        if job_ids:
            session.execute(delete(Job).where(Job.id.in_(job_ids)))
        if relation_ids:
            session.execute(delete(SkillRelation).where(SkillRelation.id.in_(relation_ids)))
        if resource_ids:
            session.execute(delete(LearningResource).where(LearningResource.id.in_(resource_ids)))
        if skill_ids:
            session.execute(delete(SkillCatalog).where(SkillCatalog.id.in_(skill_ids)))
        session.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reset-demo-data",
        action="store_true",
        help="Remove records identified by the generated seed files before importing them again.",
    )
    args = parser.parse_args()
    init_db()
    if args.reset_demo_data:
        reset_demo_data()
    with SessionLocal() as session:
        seed_demo_data(session, settings.seed_data_dir)
    print("Demo data is ready.")


if __name__ == "__main__":
    main()
