"""Build the operational matching catalogue from governed source data.

The matching engine reads ``talent_jobs`` and ``talent_job_versions`` while
the canonical role evidence remains in SQLite, graph JSON, and ``core``.
This module provides an idempotent projection without changing source data.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterable

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.domain.matching_diagnosis.models import CapabilityModel, Job, JobVersion
from app.domain.talent_profile.profile import SkillCatalog
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.services.data_governance.job_catalog_publisher import publish_graph_to_job_catalog


LEVEL_NAMES = {1: "beginner", 2: "intermediate", 3: "advanced", 4: "expert"}
TARGET_LEVEL_PREFIXES = (
    ("实习", "intern"),
    ("初级", "junior"),
    ("中级", "mid"),
    ("高级", "senior"),
    ("资深", "expert"),
    ("专家", "expert"),
)


@dataclass(slots=True)
class MatchingCatalogSyncSummary:
    sqlite_jobs: int = 0
    graph_jobs: int = 0
    graph_pending_evidence: int = 0
    governed_jobs: int = 0
    governed_pending_evidence: int = 0
    versions: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "sqlite_jobs": self.sqlite_jobs,
            "graph_jobs": self.graph_jobs,
            "graph_pending_evidence": self.graph_pending_evidence,
            "governed_jobs": self.governed_jobs,
            "governed_pending_evidence": self.governed_pending_evidence,
            "versions": self.versions,
        }


def _json_value(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


def _upsert_job(
    session: Session,
    *,
    job_id: str,
    name: str,
    industry: str,
    description: str,
    source_type: str,
    active: bool,
) -> Job:
    job = session.get(Job, job_id)
    if job is None:
        job = session.scalar(select(Job).where(Job.name == name))
    if job is None:
        job = Job(
            id=job_id,
            name=name,
            industry=industry or "待确认",
            description=description or name,
            source_type=source_type,
            active=active,
        )
        session.add(job)
        session.flush()
        return job

    # Never downgrade an existing usable job to inactive merely because a
    # lower-quality source has no evidence.
    job.name = name or job.name
    job.industry = industry or job.industry or "待确认"
    job.description = description or job.description or job.name
    if active:
        job.active = True
        candidate_source = source_type.endswith("_candidate")
        verified_source = job.source_type in {
            "demo_curated",
            "sqlite_catalog",
            "knowledge_graph",
        }
        if not (candidate_source and verified_source):
            job.source_type = source_type
    return job


def _upsert_skill(session: Session, *, name: str, source_type: str) -> SkillCatalog:
    skill = session.scalar(select(SkillCatalog).where(SkillCatalog.name == name))
    if skill is not None:
        return skill
    skill_id = "catalog_skill_" + hashlib.sha1(name.casefold().encode("utf-8")).hexdigest()[:16]
    existing = session.get(SkillCatalog, skill_id)
    if existing is not None:
        return existing
    skill = SkillCatalog(
        id=skill_id,
        name=name,
        aliases=[],
        category="岗位治理技能",
        difficulty=2,
        estimated_hours=20,
        source_type=source_type,
        source_note="由治理 JD 聚合生成，待岗位审核确认",
        version="governed-jd-v1",
    )
    session.add(skill)
    session.flush()
    return skill


def _upsert_capability_model(session: Session, job: Job, version: JobVersion, status: str) -> None:
    model_id = f"capability_{job.id}"
    model = session.get(CapabilityModel, model_id)
    payload = {
        "id": model_id,
        "role_id": job.id,
        "role_name": job.name,
        "version": version.version,
        "industry": job.industry,
        "required_skills": [item for item in version.requirements if item.get("requirement") == "required"],
        "optional_skills": [item for item in version.requirements if item.get("requirement") == "optional"],
        "status": "已发布" if status == "published" else "候选，待审核",
        "review_required": status != "published",
    }
    if model is None:
        session.add(CapabilityModel(id=model_id, role_id=job.id, owner_id="system", payload=payload, status=status))
        # A source job can have several historical versions in one sync run.
        # Flush so the next version updates this same capability model instead
        # of staging a second row with the same primary key.
        session.flush()
    else:
        if model.status == "published" and status == "candidate":
            return
        model.payload = payload
        model.status = status


def _read_jsonl_by_id(path: Path, id_field: str) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if isinstance(item, dict) and item.get(id_field):
            records[str(item[id_field])] = item
    return records


def _target_level_from_title(title: str) -> str:
    normalized_title = title.strip()
    for prefix, target_level in TARGET_LEVEL_PREFIXES:
        if normalized_title.startswith(prefix):
            return target_level
    return "mid"


def sync_expanded_benchmark_catalog(session: Session, dataset_dir: Path) -> int:
    """Project the frozen 320-job synthetic benchmark into the match engine.

    The benchmark contains a unique JD identifier for each position and gold
    requirements for that exact identifier.  Keeping the same identifier in
    ``talent_jobs`` guarantees that every card returned to the frontend is
    resolvable by the matching endpoint.
    """
    manifest_path = dataset_dir / "manifest.json"
    inputs_path = dataset_dir / "jd_inputs_320.jsonl"
    gold_path = dataset_dir / "jd_gold_320.jsonl"
    cases_path = dataset_dir / "jd_cases_320.csv"
    required_paths = (manifest_path, inputs_path, gold_path, cases_path)
    if not all(path.is_file() for path in required_paths):
        return 0

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dataset_version = str(manifest.get("dataset_version") or "1.0-expanded")
    expected_count = int((manifest.get("counts") or {}).get("jobs") or 0)
    inputs = _read_jsonl_by_id(inputs_path, "jd_id")
    gold_records = _read_jsonl_by_id(gold_path, "jd_id")
    with cases_path.open(encoding="utf-8-sig", newline="") as stream:
        cases = {str(item["jd_id"]): item for item in csv.DictReader(stream)}

    common_ids = sorted(set(inputs) & set(gold_records) & set(cases))
    if expected_count and len(common_ids) != expected_count:
        raise ValueError(
            f"Expanded benchmark is incomplete: expected {expected_count}, found {len(common_ids)}"
        )

    for job_id in common_ids:
        source = inputs[job_id]
        gold = gold_records[job_id].get("gold") or {}
        case = cases[job_id]
        company = str(source.get("company_name") or "合成企业").replace("（虚构）", "")
        city = str(gold.get("city") or "全国")
        display_name = f"{case['title']} · {company}（{city}）"
        target_level = _target_level_from_title(str(case.get("title") or ""))
        job = _upsert_job(
            session,
            job_id=job_id,
            name=display_name,
            industry=str(gold.get("industry") or case.get("family") or "新一代信息技术"),
            description=str(source.get("raw_text") or display_name),
            source_type="synthetic_benchmark",
            active=True,
        )

        requirements = []
        for raw_skill in gold.get("skills") or []:
            name = str(raw_skill.get("skill_name") or "").strip()
            if not name:
                continue
            catalog_skill = _upsert_skill(
                session,
                name=name,
                source_type="synthetic_benchmark",
            )
            required_level = max(1, min(4, int(raw_skill.get("required_level") or 2)))
            requirements.append({
                "skill_id": catalog_skill.id,
                "name": catalog_skill.name,
                "requirement": str(raw_skill.get("requirement_type") or "optional"),
                "level_required": LEVEL_NAMES[required_level],
                "importance": float(raw_skill.get("importance") or 0.5),
                "hard_gate": bool(raw_skill.get("hard_gate")),
                "years_required": int(raw_skill.get("years_required") or 0),
                "evidence_basis": {
                    "source": "expanded_synthetic_benchmark",
                    "dataset_id": gold_records[job_id].get("dataset_id"),
                    "annotation_status": gold_records[job_id].get("annotation_status"),
                },
            })

        responsibilities = [
            str(item.get("description") or item.get("responsibility_name") or "").strip()
            for item in gold.get("responsibilities") or []
        ]
        responsibilities = [item for item in responsibilities if item]
        version_id = f"{job_id}_expanded_v1"
        version = session.get(JobVersion, version_id)
        published_at = datetime.fromisoformat(str(source.get("published_at") or "2026-01-01"))
        if version is None:
            version = JobVersion(
                id=version_id,
                job_id=job.id,
                version=dataset_version,
                target_level=target_level,
                requirements=requirements,
                responsibilities=responsibilities,
                published_at=published_at,
            )
            session.add(version)
        else:
            version.job_id = job.id
            version.version = dataset_version
            version.target_level = target_level
            version.requirements = requirements
            version.responsibilities = responsibilities
            version.published_at = published_at
        _upsert_capability_model(session, job, version, "published")

    session.commit()
    return len(common_ids)


def sync_sqlite_matching_catalog(session: Session, sqlite_path: Path) -> int:
    """Copy the legacy operational job catalogue, excluding resumes and users."""
    source = sqlite3.connect(sqlite_path)
    source.row_factory = sqlite3.Row
    try:
        skills = source.execute("SELECT * FROM skill_catalog").fetchall()
        for row in skills:
            name = str(row["name"])
            existing = session.scalar(select(SkillCatalog).where(SkillCatalog.name == name))
            if existing is None:
                session.add(SkillCatalog(
                    id=str(row["id"]), name=name,
                    aliases=list(_json_value(row["aliases"], [])),
                    category=str(row["category"] or "通用技术"),
                    difficulty=int(row["difficulty"] or 2),
                    estimated_hours=int(row["estimated_hours"] or 20),
                    source_type=str(row["source_type"] or "sqlite_catalog"),
                    source_note=row["source_note"],
                    version=str(row["version"] or "legacy"),
                ))
        session.flush()

        jobs = source.execute("SELECT * FROM talent_jobs").fetchall()
        versions_by_job: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for row in source.execute("SELECT * FROM talent_job_versions").fetchall():
            versions_by_job[str(row["job_id"])].append(row)
        for row in jobs:
            job = _upsert_job(
                session,
                job_id=str(row["id"]), name=str(row["name"]),
                industry=str(row["industry"] or "待确认"),
                description=str(row["description"] or row["name"]),
                source_type=str(row["source_type"] or "sqlite_catalog"),
                active=bool(row["active"]),
            )
            for version_row in versions_by_job[str(row["id"])]:
                version_id = str(version_row["id"])
                version = session.get(JobVersion, version_id)
                requirements = list(_json_value(version_row["requirements"], []))
                responsibilities = list(_json_value(version_row["responsibilities"], []))
                if version is None:
                    version = JobVersion(
                        id=version_id, job_id=job.id,
                        version=str(version_row["version"]),
                        target_level=str(version_row["target_level"] or "mid"),
                        requirements=requirements, responsibilities=responsibilities,
                    )
                    session.add(version)
                else:
                    version.job_id = job.id
                    version.version = str(version_row["version"])
                    version.target_level = str(version_row["target_level"] or "mid")
                    version.requirements = requirements
                    version.responsibilities = responsibilities
                _upsert_capability_model(session, job, version, "published")
        session.commit()
        return len(jobs)
    finally:
        source.close()


def sync_graph_catalog(session: Session, repository: FileKnowledgeGraphRepository) -> tuple[int, int, int]:
    """Project every latest graph with evidence; retain empty drafts as inactive."""
    synced = pending = versions = 0
    for graph in repository.latest():
        if not graph.requirements:
            _upsert_job(
                session,
                job_id=graph.role.id,
                name=graph.role.name,
                industry=graph.role.industries[0] if graph.role.industries else "待确认",
                description=graph.role.definition,
                source_type="knowledge_graph_pending_evidence",
                active=False,
            )
            pending += 1
            continue
        publication = publish_graph_to_job_catalog(session, graph, allow_draft=True)
        synced += 1
        versions += 1
    session.commit()
    return synced, pending, versions


def _skill_names(value: Any) -> Iterable[str]:
    for item in _json_value(value, []):
        if isinstance(item, str):
            name = item.strip()
        elif isinstance(item, dict):
            name = str(item.get("name") or item.get("skill_name") or item.get("normalized_name") or "").strip()
        else:
            name = ""
        if name:
            yield name


def sync_governed_roles(session: Session) -> tuple[int, int, int]:
    """Create candidate matching versions from approved governed JD evidence."""
    roles = session.execute(text(
        "SELECT role_id, name, definition, industries FROM core.roles ORDER BY role_id"
    )).mappings().all()
    assignments = session.execute(text(
        "SELECT assignment.role_id, jd.skills, jd.responsibilities "
        "FROM core.jd_role_assignments assignment "
        "JOIN core.active_normalized_jds jd ON jd.record_id=assignment.record_id "
        "WHERE assignment.assignment_type='primary' AND assignment.audit_status='approved' "
        "AND jd.cleaning_status='valid' AND jd.is_latest_version=true"
    )).mappings().all()
    by_role: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in assignments:
        by_role[str(row["role_id"])].append(dict(row))

    synced = pending = versions = 0
    for row in roles:
        role_id = str(row["role_id"])
        evidence_rows = by_role.get(role_id, [])
        industry_values = list(row["industries"] or [])
        job = _upsert_job(
            session,
            job_id=role_id,
            name=str(row["name"]),
            industry=str(industry_values[0]) if industry_values else "待确认",
            description=str(row["definition"]),
            source_type="governed_jd_candidate",
            # An assignment alone is not enough to make a role matchable:
            # at least one normalized skill must be available to build a
            # requirement set.  The role is activated below only after that
            # condition is met.
            active=False,
        )
        skill_counts: Counter[str] = Counter()
        responsibilities: list[str] = []
        for evidence in evidence_rows:
            skill_counts.update(_skill_names(evidence["skills"]))
            responsibilities.extend(_skill_names(evidence["responsibilities"]))
        if not evidence_rows or not skill_counts:
            usable_version_exists = any(
                bool(_json_value(version.requirements, []))
                for version in session.scalars(
                    select(JobVersion).where(JobVersion.job_id == job.id)
                )
            )
            if not usable_version_exists:
                job.active = False
                job.source_type = "governed_jd_pending_evidence"
            pending += 1
            continue

        job.active = True

        sample_size = len(evidence_rows)
        requirements = []
        for name, occurrences in skill_counts.most_common(12):
            frequency = occurrences / sample_size
            catalog_skill = _upsert_skill(session, name=name, source_type="governed_jd")
            requirement_type = "required" if frequency >= 0.60 else "optional"
            level = 3 if frequency >= 0.75 else 2
            requirements.append({
                "skill_id": catalog_skill.id,
                "name": catalog_skill.name,
                "requirement": requirement_type,
                "level_required": LEVEL_NAMES[level],
                "importance": round(max(0.25, min(1.0, frequency)), 4),
                "hard_gate": requirement_type == "required" and frequency >= 0.75,
                "evidence_basis": {
                    "source": "governed_jd_frequency",
                    "approved_jd_count": sample_size,
                    "skill_occurrences": occurrences,
                    "frequency": round(frequency, 4),
                },
            })
        version_id = f"{role_id}_governed_v1"
        version = session.get(JobVersion, version_id)
        if version is None:
            version = JobVersion(
                id=version_id, job_id=job.id, version="governed-v1",
                requirements=requirements,
                responsibilities=list(dict.fromkeys(responsibilities))[:20],
            )
            session.add(version)
        else:
            version.job_id = job.id
            version.version = "governed-v1"
            version.requirements = requirements
            version.responsibilities = list(dict.fromkeys(responsibilities))[:20]
        _upsert_capability_model(session, job, version, "candidate")
        synced += 1
        versions += 1
    session.commit()
    return synced, pending, versions


def sync_matching_catalog(
    session: Session,
    *,
    sqlite_path: Path,
    graph_repository: FileKnowledgeGraphRepository,
) -> MatchingCatalogSyncSummary:
    summary = MatchingCatalogSyncSummary()
    summary.sqlite_jobs = sync_sqlite_matching_catalog(session, sqlite_path)
    summary.graph_jobs, summary.graph_pending_evidence, graph_versions = sync_graph_catalog(session, graph_repository)
    summary.governed_jobs, summary.governed_pending_evidence, governed_versions = sync_governed_roles(session)
    summary.versions = graph_versions + governed_versions
    return summary
