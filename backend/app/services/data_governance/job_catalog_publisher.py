"""Publish an approved knowledge-graph version into the operational job catalogue."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.matching_diagnosis.models import CapabilityModel, Job, JobVersion
from app.domain.talent_profile.profile import SkillCatalog
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph


LEVEL_NAMES = {
    1: "beginner",
    2: "intermediate",
    3: "advanced",
    4: "expert",
}


class JobCatalogPublishError(ValueError):
    """Raised when a graph cannot be safely represented in the job catalogue."""


@dataclass(frozen=True, slots=True)
class JobCatalogPublication:
    job_id: str
    job_version_id: str
    capability_model_id: str
    skill_count: int
    required_skill_count: int
    optional_skill_count: int

    def to_dict(self) -> dict[str, int | str]:
        return asdict(self)


def _stable_skill_id(graph_skill_id: str, skill_name: str) -> str:
    suffix = hashlib.sha1(
        f"{graph_skill_id}:{skill_name}".encode("utf-8")
    ).hexdigest()[:16]
    return f"catalog_skill_{suffix}"


def _merge_aliases(current: list[str], incoming: list[str]) -> list[str]:
    return list(dict.fromkeys([*current, *incoming]))


def _publish_skills(
    session: Session,
    graph: JobKnowledgeGraph,
) -> dict[str, SkillCatalog]:
    catalog_by_graph_id: dict[str, SkillCatalog] = {}
    for skill in graph.skills:
        catalog_skill = session.scalar(
            select(SkillCatalog).where(SkillCatalog.name == skill.name)
        )
        if catalog_skill is None:
            candidate_id = skill.id
            existing_by_id = session.get(SkillCatalog, candidate_id)
            if existing_by_id is not None:
                candidate_id = _stable_skill_id(skill.id, skill.name)
            catalog_skill = SkillCatalog(
                id=candidate_id,
                name=skill.name,
                aliases=list(skill.aliases),
                category=skill.category,
                difficulty=2,
                estimated_hours=20,
                source_type="knowledge_graph",
                source_note=f"来自正式岗位图谱 {graph.graph_id}",
                version=f"graph-{graph.version_meta.content_version}",
            )
            session.add(catalog_skill)
        else:
            catalog_skill.aliases = _merge_aliases(
                list(catalog_skill.aliases or []),
                list(skill.aliases),
            )
        catalog_by_graph_id[skill.id] = catalog_skill
    session.flush()
    return catalog_by_graph_id


def publish_graph_to_job_catalog(
    session: Session,
    graph: JobKnowledgeGraph,
    *,
    allow_draft: bool = False,
) -> JobCatalogPublication:
    """Upsert a graph-backed matching catalogue record.

    Draft graphs are normally excluded from the operational catalogue.  The
    bulk synchronizer may explicitly opt in so that evidence-backed drafts are
    available for *candidate* matching without changing their graph status.
    """

    is_published = graph.version_meta.status == "published"
    if not is_published and not allow_draft:
        raise JobCatalogPublishError("只有已发布图谱可以写入岗位库")

    job = session.get(Job, graph.role.id)
    name_match = session.scalar(
        select(Job).where(Job.name == graph.role.name)
    )
    if name_match is not None and (job is None or name_match.id != job.id):
        if job is None and allow_draft:
            # Candidate graphs may intentionally be a later source
            # representation of an existing canonical display name. Reuse that
            # job and keep this graph as a separately traceable matching version.
            job = name_match
        else:
            raise JobCatalogPublishError(
                f"岗位名称 {graph.role.name} 已绑定到不同岗位 ID {name_match.id}"
            )
    catalog_skills = _publish_skills(session, graph)

    industry = graph.role.industries[0] if graph.role.industries else "待确认"
    if job is None:
        job = Job(
            id=graph.role.id,
            name=graph.role.name,
            industry=industry,
            description=graph.role.definition,
            source_type="knowledge_graph" if is_published else "knowledge_graph_candidate",
            active=True,
        )
        session.add(job)
    else:
        job.name = graph.role.name
        job.industry = industry
        job.description = graph.role.definition
        job.source_type = "knowledge_graph" if is_published else "knowledge_graph_candidate"
        job.active = True

    requirements = []
    for edge in graph.requirements:
        skill = next(item for item in graph.skills if item.id == edge.skill_id)
        catalog_skill = catalog_skills[edge.skill_id]
        requirements.append(
            {
                "skill_id": catalog_skill.id,
                "name": skill.name,
                "requirement": edge.requirement_type,
                "level_required": LEVEL_NAMES[edge.required_level],
                "importance": edge.weight,
                "hard_gate": (
                    edge.requirement_type == "required" and edge.weight >= 0.8
                ),
            }
        )

    version = session.get(JobVersion, graph.graph_id)
    if version is None:
        version = JobVersion(
            id=graph.graph_id,
            job_id=job.id,
            version=f"v{graph.version_meta.content_version}",
            requirements=requirements,
            responsibilities=[item.name for item in graph.responsibilities],
        )
        session.add(version)
    elif version.job_id != job.id:
        raise JobCatalogPublishError(
            f"图谱版本 ID {graph.graph_id} 已绑定到其他岗位 {version.job_id}"
        )
    else:
        version.version = f"v{graph.version_meta.content_version}"
        version.requirements = requirements
        version.responsibilities = [item.name for item in graph.responsibilities]

    model_id = f"capability_{job.id}"
    model = session.get(CapabilityModel, model_id)
    if model is None:
        model = session.scalar(
            select(CapabilityModel).where(CapabilityModel.role_id == job.id)
        )
    model_payload = {
        "id": model_id,
        "role_id": job.id,
        "role_name": job.name,
        "version": f"v{graph.version_meta.content_version}",
        "industry": industry,
        "required_skills": [
            item for item in requirements if item["requirement"] == "required"
        ],
        "optional_skills": [
            item for item in requirements if item["requirement"] == "optional"
        ],
        "status": "已发布" if is_published else "候选，待审核",
        "graph_id": graph.graph_id,
        "graph_status": graph.version_meta.status,
        "review_required": not is_published,
    }
    if model is None:
        model = CapabilityModel(
            id=model_id,
            role_id=job.id,
            owner_id="system",
            payload=model_payload,
            status="published" if is_published else "candidate",
        )
        session.add(model)
    else:
        model.payload = model_payload
        model.status = "published" if is_published else "candidate"

    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise JobCatalogPublishError(
            "岗位库发布失败：岗位名称、版本或能力模型存在唯一性冲突"
        ) from error
    except Exception:
        session.rollback()
        raise

    return JobCatalogPublication(
        job_id=job.id,
        job_version_id=version.id,
        capability_model_id=model.id,
        skill_count=len(catalog_skills),
        required_skill_count=sum(
            item["requirement"] == "required" for item in requirements
        ),
        optional_skill_count=sum(
            item["requirement"] == "optional" for item in requirements
        ),
    )
