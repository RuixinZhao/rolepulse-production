import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.career_path.models import LearningResource, SkillRelation
from app.domain.matching_diagnosis.models import CapabilityModel, Job, JobVersion
from app.domain.talent_profile.profile import SkillCatalog


def _read(seed_dir: Path, name: str) -> list:
    path = seed_dir / name
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def seed_demo_data(session: Session, seed_dir: Path) -> None:
    # Do not short-circuit on skills alone: older databases may contain the
    # catalog while jobs/resources were reset or partially imported.
    if (
        session.scalar(select(SkillCatalog.id).limit(1)) is not None
        and session.scalar(select(Job.id).limit(1)) is not None
        and session.scalar(select(LearningResource.id).limit(1)) is not None
    ):
        return

    existing_skills = list(session.scalars(select(SkillCatalog)).all())
    existing_skill_ids = {skill.id for skill in existing_skills}
    skill_ids_by_name = {skill.name.casefold(): skill.id for skill in existing_skills}
    # A migrated catalogue can already contain a skill with the same name but
    # a different identifier.  Keep that canonical record and remap the demo
    # fixtures so their foreign keys remain valid instead of inserting a
    # duplicate skill name.
    seed_skill_id_map: dict[str, str] = {}
    for raw_item in _read(seed_dir, "skills.json"):
        item = dict(raw_item)
        source_id = str(item["id"])
        existing_by_name = skill_ids_by_name.get(str(item["name"]).casefold())
        if source_id in existing_skill_ids:
            seed_skill_id_map[source_id] = source_id
            continue
        if existing_by_name is not None:
            seed_skill_id_map[source_id] = existing_by_name
            continue
        verified_at = item.get("verified_at")
        if verified_at:
            item["verified_at"] = datetime.fromisoformat(verified_at)
        session.add(SkillCatalog(**item))
        existing_skill_ids.add(source_id)
        skill_ids_by_name[str(item["name"]).casefold()] = source_id
        seed_skill_id_map[source_id] = source_id
    # The ORM models do not declare object relationships for these fixture
    # foreign keys, so flush skills before adding dependent records.
    session.flush()

    existing_relation_ids = set(session.scalars(select(SkillRelation.id)).all())
    for raw_item in _read(seed_dir, "skill_relations.json"):
        item = dict(raw_item)
        if item["id"] in existing_relation_ids:
            continue
        item["source_skill_id"] = seed_skill_id_map.get(item["source_skill_id"], item["source_skill_id"])
        item["target_skill_id"] = seed_skill_id_map.get(item["target_skill_id"], item["target_skill_id"])
        session.add(SkillRelation(**item))
    session.flush()

    existing_resource_ids = set(session.scalars(select(LearningResource.id)).all())
    resources = _read(seed_dir, "learning_resources.json")
    for raw_item in resources:
        item = dict(raw_item)
        if item["id"] in existing_resource_ids:
            continue
        verified = item.get("last_verified_at")
        if isinstance(verified, str):
            item["last_verified_at"] = datetime.fromisoformat(verified.replace("Z", "+00:00"))
        item["skill_id"] = seed_skill_id_map.get(item["skill_id"], item["skill_id"])
        item["covered_skill_ids"] = [
            seed_skill_id_map.get(skill_id, skill_id)
            for skill_id in item.get("covered_skill_ids", [])
        ]
        item["prerequisite_skill_ids"] = [
            seed_skill_id_map.get(skill_id, skill_id)
            for skill_id in item.get("prerequisite_skill_ids", [])
        ]
        session.add(LearningResource(**item))
    session.flush()

    existing_job_ids = set(session.scalars(select(Job.id)).all())
    existing_version_ids = set(session.scalars(select(JobVersion.id)).all())
    existing_model_ids = set(session.scalars(select(CapabilityModel.id)).all())
    for raw_item in _read(seed_dir, "jobs.json"):
        item = dict(raw_item)
        versions = item.pop("versions", [])
        if item["id"] in existing_job_ids:
            continue
        session.add(Job(**item))
        for version in versions:
            version = dict(version)
            if version["id"] in existing_version_ids:
                continue
            version["job_id"] = item["id"]
            version["requirements"] = [
                dict(requirement, skill_id=seed_skill_id_map.get(requirement["skill_id"], requirement["skill_id"]))
                for requirement in version.get("requirements", [])
            ]
            session.add(JobVersion(**version))
        current = versions[-1] if versions else {"version": "2026.1", "requirements": []}
        model_id = f"capability_{item['id']}"
        if model_id in existing_model_ids:
            continue
        session.add(CapabilityModel(
            id=model_id,
            role_id=item["id"],
            owner_id="demo_enterprise",
            status="published",
            payload={
                "id": model_id,
                "role_id": item["id"],
                "role_name": item["name"],
                "version": current["version"],
                "industry": item["industry"],
                "required_skills": [r for r in current["requirements"] if r["requirement"] == "required"],
                "optional_skills": [r for r in current["requirements"] if r["requirement"] == "optional"],
                "status": "已发布",
            },
        ))
    session.commit()
