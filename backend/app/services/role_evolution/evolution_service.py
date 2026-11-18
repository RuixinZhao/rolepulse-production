from __future__ import annotations

from datetime import date, datetime, timezone
from dataclasses import dataclass
import hashlib
import json
import unicodedata
from typing import Any
from urllib.parse import unquote, urlsplit

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.domain.matching_diagnosis.models import Job, JobVersion
from app.domain.talent_profile.profile import SkillCatalog
from app.core.config import settings
from app.integrations.spark import SparkApiError, SparkConfigurationError
from app.integrations.spark_factory import build_spark_client
from app.repositories.data_governance.evolution_storage import EvolutionStorageRepository
from app.repositories.data_governance.role_normalization import RoleNormalizationRepository
from app.services.role_evolution.quarter_report import quarter_report
from app.services.role_evolution.temporal_analysis import TemporalEvolutionAnalyzer, skill_frequency


# These catalog records were reviewed as the same occupation. Scope only quarterly evidence.
AI_PRODUCT_MANAGER_ROLE_IDS = ("role_4488e3954c850b1fe8e7", "role_a325454f65df8598894c")


class RoleEvolutionServiceError(Exception):
    def __init__(self, message: str, code: int, http_status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


@dataclass(frozen=True)
class EvolutionRole:
    id: str
    name: str
    industry: str
    description: str
    skills: tuple[str, ...] = ()


def _period(version: str) -> str:
    year, _, month = version.partition(".")
    return f"{year}-{int(month or '1'):02d}"


def _label(version: str) -> str:
    return f"v{version}"


def _normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).strip().lower().split())


def _find_active_job_by_lookup(session: Session, value: str) -> Job | None:
    lookup = _normalized(value)
    if not lookup:
        return None
    for job in session.scalars(select(Job).where(Job.active)).all():
        if _normalized(job.id) == lookup or _normalized(job.name) == lookup:
            return job
    return None


def _graph_aliases(graph_id: str, role_id: str, role_name: str) -> set[str]:
    aliases = {item for item in (graph_id, role_id, role_name) if item}
    if "_v" in graph_id:
        aliases.add(graph_id.rsplit("_v", 1)[0])
    if role_id.startswith("role_"):
        aliases.add(role_id.removeprefix("role_"))
    return {_normalized(item) for item in aliases if item}


def _knowledge_graph_role_name(alias: str) -> str | None:
    normalized_alias = _normalized(alias)
    if not normalized_alias or not settings.knowledge_graph_store_path.is_dir():
        return None
    for path in sorted(settings.knowledge_graph_store_path.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        role = payload.get("role")
        if not isinstance(role, dict):
            continue
        graph_id = str(payload.get("graph_id") or path.stem).strip()
        role_id = str(role.get("id") or "").strip()
        role_name = str(role.get("name") or "").strip()
        if normalized_alias in _graph_aliases(graph_id, role_id, role_name):
            return role_name or None
    return None


def _latest_version(session: Session, job_id: str) -> JobVersion:
    version = session.scalar(
        select(JobVersion)
        .where(JobVersion.job_id == job_id)
        .order_by(JobVersion.published_at.desc(), JobVersion.version.desc())
    )
    if version is None:
        raise RoleEvolutionServiceError("Job has no published version", 404202, 404)
    return version


def _versions(session: Session, job_id: str) -> list[JobVersion]:
    versions = list(
        session.scalars(
            select(JobVersion)
            .where(JobVersion.job_id == job_id)
            .order_by(JobVersion.published_at.asc(), JobVersion.version.asc())
        )
    )
    if not versions:
        raise RoleEvolutionServiceError("Job has no published version", 404202, 404)
    return versions


def _resolve_version(session: Session, job_id: str, value: str | None, fallback: JobVersion) -> JobVersion:
    if not value:
        return fallback
    selected = session.get(JobVersion, value)
    if selected is not None and selected.job_id == job_id:
        return selected
    for version in _versions(session, job_id):
        if _period(version.version) == value or _label(version.version) == value:
            return version
    raise RoleEvolutionServiceError("Job version not found", 404202, 404)


def _job(session: Session, job_id: str) -> Job:
    lookup = unquote(str(job_id)).strip()
    job = session.get(Job, lookup)
    if job is not None and job.active:
        return job

    job = _find_active_job_by_lookup(session, lookup)
    if job is not None:
        return job

    graph_role_name = _knowledge_graph_role_name(lookup)
    if graph_role_name:
        job = _find_active_job_by_lookup(session, graph_role_name)
        if job is not None:
            return job

    raise RoleEvolutionServiceError("Job not found", 404201, 404)


def _responsibilities(version: JobVersion) -> list[str]:
    values = version.responsibilities or []
    result: list[str] = []
    for item in values:
        if isinstance(item, str):
            text = item.strip()
        elif isinstance(item, dict):
            text = str(
                item.get("name")
                or item.get("title")
                or item.get("description")
                or ""
            ).strip()
        else:
            text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result or [
        "围绕岗位版本维护能力要求和证据链",
        "根据行业样本更新职责、技能与匹配规则",
    ]


def _tech_stacks(skills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stacks: dict[str, dict[str, Any]] = {}
    for skill in skills:
        stack_name = str(
            skill.get("tech_stack") or skill.get("category") or "岗位能力"
        ).strip()
        if not stack_name:
            stack_name = "岗位能力"
        stack = stacks.setdefault(
            stack_name,
            {
                "name": stack_name,
                "required_count": 0,
                "missing_count": 0,
                "_total": 0,
                "_importance": 0.0,
                "_evidence_count": 0,
            },
        )
        stack["_total"] += 1
        stack["_importance"] += float(skill.get("importance") or 0.0)
        stack["_evidence_count"] += int(skill.get("evidence_count") or 0)
        if skill.get("is_must"):
            stack["required_count"] += 1

    result: list[dict[str, Any]] = []
    for stack in stacks.values():
        total = int(stack.pop("_total"))
        importance = float(stack.pop("_importance"))
        evidence_count = int(stack.pop("_evidence_count"))
        coverage = round(max(0.0, min(100.0, (importance / max(total, 1)) * 100)))
        if evidence_count <= 0:
            stack["missing_count"] = int(stack["required_count"])
            status = "weak"
        elif coverage >= 85:
            status = "complete"
        elif coverage >= 60:
            status = "partial"
        else:
            status = "weak"
        stack["coverage"] = coverage
        stack["status"] = status
        result.append(stack)
    return sorted(
        result,
        key=lambda item: (
            -int(item["required_count"]),
            -int(item["coverage"]),
            str(item["name"]),
        ),
    )


def _requirement_map(version: JobVersion) -> dict[str, dict[str, Any]]:
    return {str(item.get("skill_id")): item for item in (version.requirements or [])}


def _skill(session: Session, requirement: dict[str, Any]) -> dict[str, Any]:
    catalog = session.get(SkillCatalog, requirement.get("skill_id"))
    name = str(requirement.get("name") or (catalog.name if catalog else "未知技能"))
    evidence_count = len(requirement.get("evidence_ids") or [])
    return {
        "id": str(requirement.get("skill_id") or name),
        "name": name,
        "category": catalog.category if catalog else "岗位能力",
        "skill_type": "skill_point",
        "tech_stack": catalog.category if catalog else "岗位能力",
        "parent_skill": None,
        "prerequisites": [],
        "related_tools": [],
        "importance": float(requirement.get("importance", 0.5)),
        "is_must": requirement.get("requirement") == "required",
        "frequency": float(requirement.get("importance", 0.5)),
        "growth_rate": 0.0,
        "confidence": 0.86 if evidence_count else 0.55,
        "evidence_count": evidence_count,
    }


def _version_summary(version: JobVersion) -> dict[str, Any]:
    requirements = version.requirements or []
    evidence_ids = {
        str(evidence_id)
        for requirement in requirements
        for evidence_id in (requirement.get("evidence_ids") or [])
    }
    return {
        "id": version.id,
        "label": _label(version.version),
        "period": _period(version.version),
        "status": "active",
        "published_at": version.published_at.isoformat(),
        "confidence": 0.86 if evidence_ids else 0.6,
        "evidence_count": len(evidence_ids),
        "active_skill_count": len(requirements),
        "must_skill_count": sum(item.get("requirement") == "required" for item in requirements),
        "optional_skill_count": sum(item.get("requirement") == "optional" for item in requirements),
    }


def _diffs(session: Session, previous: JobVersion, current: JobVersion) -> list[dict[str, Any]]:
    before = _requirement_map(previous)
    after = _requirement_map(current)
    result: list[dict[str, Any]] = []
    for skill_id in sorted(set(before) | set(after)):
        old = before.get(skill_id)
        new = after.get(skill_id)
        item = new or old or {}
        old_weight = float((old or {}).get("importance", 0.0))
        new_weight = float((new or {}).get("importance", 0.0))
        if old is None:
            kind, label = "add", "新增能力"
            description = f"{item.get('name', skill_id)} 在当前岗位版本中首次进入能力要求。"
        elif new is None:
            kind, label = "remove", "逐渐退出"
            description = f"{item.get('name', skill_id)} 不再出现在当前版本的核心能力要求中。"
        elif new_weight > old_weight + 0.05:
            kind, label = "enhance", "重要性增强"
            description = f"{item.get('name', skill_id)} 的能力权重从 {old_weight:.2f} 提升到 {new_weight:.2f}。"
        elif new_weight < old_weight - 0.05:
            kind, label = "decrease", "重要性减弱"
            description = f"{item.get('name', skill_id)} 的能力权重从 {old_weight:.2f} 降低到 {new_weight:.2f}。"
        else:
            continue
        evidence_ids = sorted({
            str(evidence_id)
            for requirement in (old, new)
            if requirement
            for evidence_id in (requirement.get("evidence_ids") or [])
        })
        result.append({
            "id": f"diff_{current.id}_{skill_id}",
            "skill": str(item.get("name") or skill_id),
            "skill_id": skill_id,
            "change_kind": kind,
            "change_label": label,
            "description": description,
            "weight_before": old_weight,
            "weight_after": new_weight,
            "importance_before": old_weight,
            "importance_after": new_weight,
            "evidence_count": len(evidence_ids),
            "evidence_ids": evidence_ids,
            "confidence": 0.8 if evidence_ids else 0.55,
            "evidence_status": "verified" if evidence_ids else "inferred",
            "related_event_id": f"event_{current.id}_{skill_id}",
            "impact": "high" if abs(new_weight - old_weight) >= 0.2 else "medium",
        })
    return result


def _event(diff: dict[str, Any], index: int) -> dict[str, Any]:
    inferred = diff["change_kind"] in {"decrease", "remove"}
    return {
        "id": diff["related_event_id"],
        "title": f"{diff['skill']}{diff['change_label']}",
        "summary": diff["description"],
        "category": f"skill_{diff['change_kind']}",
        "change_kind": diff["change_kind"],
        "confidence": diff["confidence"],
        "evidence_count": diff["evidence_count"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "impact_score": round(5.5 + (index + 1) * 1.1, 1),
        "status_migration": "required -> required" if not inferred else "本期未检出" if diff["change_kind"] == "remove" else "权重下降",
        "is_inferred": inferred,
    }


class RoleEvolutionService:
    def __init__(
        self,
        session: Session,
        evolution_storage: EvolutionStorageRepository | None = None,
    ) -> None:
        self.session = session
        database_url = settings.governance_storage_database_url
        self.evolution_storage = evolution_storage
        self.role_normalization: RoleNormalizationRepository | None = None
        self._repository_initialization_error: Exception | None = None
        if self.evolution_storage is None and database_url:
            try:
                self.evolution_storage = EvolutionStorageRepository(database_url)
            except (ImportError, SQLAlchemyError) as error:
                self._repository_initialization_error = error
                self.evolution_storage = None
        if database_url:
            try:
                self.role_normalization = RoleNormalizationRepository(database_url)
            except (ImportError, SQLAlchemyError) as error:
                self._repository_initialization_error = error
                self.role_normalization = None
        self.temporal = TemporalEvolutionAnalyzer([])

    def _roles(self) -> list[EvolutionRole]:
        if not self.role_normalization:
            raise RoleEvolutionServiceError("PostgreSQL 岗位目录未配置。", 503205, 503)
        try:
            items = self.role_normalization.list_roles()
        except SQLAlchemyError as error:
            raise RoleEvolutionServiceError("PostgreSQL 岗位目录暂时不可用。", 503205, 503) from error
        return [EvolutionRole(
            id=str(item["id"]), name=str(item["name"]), industry=str(item["industry"]),
            description=str(item["description"]), skills=tuple(str(value) for value in item.get("skills", [])),
        ) for item in items]

    def _role(self, role_id: str) -> EvolutionRole:
        lookup = _normalized(unquote(str(role_id)))
        role = next((item for item in self._roles() if _normalized(item.id) == lookup or _normalized(item.name) == lookup), None)
        if role is None:
            raise RoleEvolutionServiceError("Job not found", 404201, 404)
        return role

    def consolidate_roles(self) -> dict[str, Any]:
        if not self.role_normalization:
            raise RoleEvolutionServiceError("PostgreSQL 岗位目录未配置。", 503205, 503)
        result = self.role_normalization.consolidate_recruiting_title_variants()
        return {
            **result,
            "published_role_count": len(self.role_normalization.list_roles()),
            "normalization": self.role_normalization.summary(),
        }

    def bootstrap_roles(self, min_records: int = 2) -> dict[str, Any]:
        if not self.role_normalization:
            raise RoleEvolutionServiceError("PostgreSQL 岗位目录未配置。", 503205, 503)
        created = self.role_normalization.bootstrap_roles_from_jds(min_records)
        removed_assignments = self.role_normalization.reset_automatic_similarity_assignments()
        assignment = self.role_normalization.assign_unassigned()
        return {
            "created_role_count": len(created),
            "created_roles": created,
            "removed_legacy_similarity_assignments": removed_assignments,
            "assignment": assignment,
            "candidate_threshold": 0.75,
            "auto_approve_threshold": 0.85,
        }

    def _prepare_role_assignments(self) -> None:
        if not self.role_normalization:
            return
        try:
            self.role_normalization.assign_unassigned()
        except SQLAlchemyError as error:
            raise RoleEvolutionServiceError("PostgreSQL 岗位归属暂时不可用。", 503206, 503) from error

    def _assigned_records(self, job: EvolutionRole, *, prepare_assignments: bool = False, quarter_scope: bool = False) -> list[dict[str, Any]]:
        try:
            if prepare_assignments:
                self._prepare_role_assignments()
            scope = AI_PRODUCT_MANAGER_ROLE_IDS if quarter_scope and job.id in AI_PRODUCT_MANAGER_ROLE_IDS else job.id
            return self.evolution_storage.fetch_governed_jds(scope) if self.evolution_storage else []
        except SQLAlchemyError as error:
            raise RoleEvolutionServiceError(
                "PostgreSQL 治理 JD 暂时不可用，请检查数据库连接和迁移状态。",
                503203,
                503,
            ) from error

    def _analysis(self, job: EvolutionRole, *, prepare_assignments: bool = False) -> dict[str, Any]:
        self.temporal = TemporalEvolutionAnalyzer(self._assigned_records(job, prepare_assignments=prepare_assignments))
        return self.temporal.analyze(
            job.name,
            [{"name": name} for name in job.skills],
            records_are_assigned=True,
        )

    def _temporal_diffs(
        self,
        job: EvolutionRole,
        analysis: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        analysis = analysis or self._analysis(job)
        sample = analysis["sample_assessment"]
        result: list[dict[str, Any]] = []
        for item in analysis["changes"]:
            delta = abs(float(item["weight_after"]) - float(item["weight_before"]))
            change_label = item["change_label"]
            description = (
                f"{item['skill']} 的需求强度由 {item['weight_before']:.0%} 变化为 "
                f"{item['weight_after']:.0%}，由 {item['company_count']} 家独立企业、"
                f"{item['evidence_count']} 条 JD 支持。"
            )
            if item["change_kind"] == "remove":
                description = (f"{item['skill']} 上一窗口综合权重为 {item['weight_before']:.0%}，"
                               f"由 {item['company_count']} 家企业的 {item['evidence_count']} 条 JD 支持。本期样本未检出该技能。")
            result.append({
                "id": f"diff_{job.id}_{item['skill_id']}",
                "skill": item["skill"],
                "skill_id": item["skill_id"],
                "change_kind": item["change_kind"],
                "change_label": change_label,
                "description": description,
                "weight_before": item["weight_before"],
                "weight_after": item["weight_after"],
                "importance_before": item["weight_before"],
                "importance_after": item["weight_after"],
                "evidence_count": item["evidence_count"],
                "evidence_ids": item["evidence_ids"],
                "confidence": item["confidence"],
                "evidence_status": "verified" if item["evidence_count"] >= 3 else "inferred",
                "related_event_id": f"event_{job.id}_{item['skill_id']}",
                "impact": "high" if delta >= 0.2 else "medium" if delta >= 0.1 else "low",
                "sample_sufficient": sample["sufficient"],
            })
        return result

    @staticmethod
    def _window_version(job: EvolutionRole, key: str, window: dict[str, Any]) -> dict[str, Any]:
        label = "上一窗口" if key == "previous" else "当前窗口"
        return {
            "id": f"{job.id}_window_{key}",
            "label": label,
            "period": f"{window['start']}~{window['end']}" if window["start"] and window["end"] else "—",
            "status": "active" if key == "current" else "historical",
            "published_at": window["end"] or "",
            "confidence": 0.86 if window["raw_jd_count"] else 0.0,
            "evidence_count": window["raw_jd_count"],
            "active_skill_count": len(window["skills"]),
            "must_skill_count": sum(value["weight"] >= 0.5 for value in window["skills"].values()),
            "optional_skill_count": sum(value["weight"] < 0.5 for value in window["skills"].values()),
        }

    def role_count(self) -> int:
        """Count catalog roles without computing per-role evolution or evidence."""
        return len(self._roles())

    def list_jobs(self) -> list[dict[str, Any]]:
        # Read requests must not reclassify the entire unassigned JD pool.
        # Assignments are produced by ingestion and explicit governance actions.
        jobs = sorted(self._roles(), key=lambda item: item.name)
        today = date.today()
        try:
            counts = self.evolution_storage.role_catalog_counts(today) if self.evolution_storage else {}
        except SQLAlchemyError as error:
            raise RoleEvolutionServiceError("PostgreSQL 岗位样本统计暂时不可用。", 503203, 503) from error
        result = []
        for job in jobs:
            current = counts.get(job.id, {})
            available = bool(current.get("matched_record_count", 0))
            result.append({
                "id": job.id,
                "name": job.name,
                "status": "active",
                "stage": "emerging",
                "confidence": 0.86 if available else 0.5,
                "current_version": "当前窗口",
                "company_count": current.get("company_count", 0),
                "jd_count": current.get("jd_count", 0),
                "updated_at": today.isoformat() if available else "—",
                "audit_status": "pending",
            })
        return result

    def _quarter_analysis(self, job: EvolutionRole, previous_period: str | None, current_period: str | None) -> dict[str, Any]:
        from app.services.role_evolution.quarter_skills import enrich_quarter_skills

        self.temporal = TemporalEvolutionAnalyzer(enrich_quarter_skills(self._assigned_records(job, quarter_scope=True)))
        try:
            return self.temporal.quarter_history(previous_period, current_period)
        except ValueError as error:
            raise RoleEvolutionServiceError(str(error), 400207, 400) from error

    def published_skill_market(self, role_id: str, skill_id: str, name: str, aliases: list[str]) -> dict[str, Any]:
        """Quarter observations for one verified requirement in a published graph."""
        result = {"role_id": role_id, "skill_id": skill_id, "status": "unmapped_role", "points": []}
        try:
            role = self._role(role_id)
        except RoleEvolutionServiceError as error:
            if error.http_status == 404:
                return result
            raise
        # The management lookup also accepts display names. Public charts require
        # an exact canonical role ID, so duplicate names can never pool data here.
        if role.id != role_id:
            return result
        history = self._quarter_analysis(role, None, None)
        quarters = history["quarters"]
        observed = {key: item["name"] for q in quarters for key, item in q["skills"].items()}
        if not observed:
            return {**result, "status": "no_data"}
        names = {_normalized(name)}
        candidates = [key for key, label in observed.items() if _normalized(label) in names]
        if not candidates:
            names = {_normalized(alias) for alias in aliases}
            candidates = [key for key, label in observed.items() if _normalized(label) in names]
        if len(candidates) != 1:
            return {**result, "status": "unmapped_skill"}
        key = candidates[0]
        points = []
        ids = set()
        for q in quarters:
            entry = q["skills"].get(key, {})
            rate = skill_frequency(q, key)
            refs = entry.get("evidence_ids", [])[:3]
            ids.update(refs)
            count, companies, sources = (q[k] for k in ("observable_jd_count", "observable_company_count", "observable_source_count"))
            points.append({
                "period": q["id"], "rate": rate, "mentions": entry.get("evidence_count", 0) if rate is not None else None,
                "sample_count": count, "company_count": companies, "source_count": sources,
                "sufficient": rate is not None and count >= 10 and companies >= 3 and sources >= 2,
                "observation_only_count": q.get("observation_only_count", 0), "evidence_ids": refs,
            })
        excerpts = {}
        for item in self.temporal.evidences(ids, skill_name=observed[key]):
            evidence = {k: item.get(k) for k in ("id", "excerpt", "company", "title")}
            url = item.get("source_url")
            try:
                parsed = urlsplit(url) if isinstance(url, str) else None
                valid = parsed and parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password
            except ValueError:
                valid = False
            evidence["source_url"] = url if valid else None
            excerpts[item["id"]] = evidence
        for point in points:
            point["evidences"] = [excerpts[ref] for ref in point["evidence_ids"] if ref in excerpts]
        return {**result, "status": "available", "points": points}

    def quarter_workspace(
        self, job_id: str, previous_period: str | None = None, current_period: str | None = None, skill_id: str = "all"
    ) -> dict[str, Any]:
        job = self._role(job_id)
        history = self._quarter_analysis(job, previous_period, current_period)
        previous, current = history["previous"], history["current"]
        diffs = self._temporal_diffs(job, history)
        by_skill = {diff["skill_id"]: diff for diff in diffs}
        scope = f"{job.id}_{previous['id']}_{current['id']}"
        for diff in diffs:
            diff["id"] = f"diff_{scope}_{diff['skill_id']}"
            diff["related_event_id"] = f"event_{scope}_{diff['skill_id']}"
            evidence_window = previous if diff["change_kind"] == "remove" else current
            diff["description"] = (
                f"{diff['skill']}的加权提及率从 {previous['label']} 的 {diff['weight_before']:.1%}"
                f"变为 {current['label']} 的 {diff['weight_after']:.1%}。"
                f"{evidence_window['label']} 有 {diff['evidence_count']} 条 JD 提及。"
            )

        skills = []
        for key, item in (previous["skills"] | current["skills"]).items():
            before, after = skill_frequency(previous, key), skill_frequency(current, key)
            old, new = previous["skills"].get(key, {}), current["skills"].get(key, {})
            skills.append({
                "skill_id": key, "skill": item["name"], "previous_rate": before, "current_rate": after,
                "delta": round(after - before, 4) if before is not None and after is not None else None,
                "previous_mentions": old.get("evidence_count", 0) if before is not None else None,
                "current_mentions": new.get("evidence_count", 0) if after is not None else None,
                "previous_evidence_ids": old.get("evidence_ids", []), "current_evidence_ids": new.get("evidence_ids", []),
                "change_kind": by_skill.get(key, {}).get("change_kind"),
            })
        skills.sort(key=lambda row: (-max(row["current_rate"] or 0, row["previous_rate"] or 0), row["skill"].casefold()))
        periods = [
            {"id": q["id"], "label": q["label"], "start": q["start"], "end": q["end"], "jd_count": q["raw_jd_count"],
             "observable_jd_count": q["observable_jd_count"], "company_count": q["company_count"], "source_count": q["source_count"],
             "observation_only_count": q["observation_only_count"], "year_only_excluded_count": q["year_only_excluded_count"]}
            for q in history["quarters"]
        ]
        windows = [q for q in history["quarters"] if q["id"] <= current["id"]]
        selected_ids = [row["skill_id"] for row in skills[:5]] if skill_id == "all" else [skill_id]
        trend = self._trend_payload(history, windows, skill_id, "quarter", selected_ids, limit=5)
        years = history["years"]
        annual_scope = dict(history, previous=years[-2] if len(years) > 1 else {"skills": {}}, current=years[-1])
        annual_trend = self._trend_payload(annual_scope, years, skill_id, "year", limit=5)
        all_skills = {key: item["name"] for year in years for key, item in year["skills"].items()}
        skill_options = [{"skill_id": key, "skill": all_skills[key]} for key in sorted(all_skills, key=lambda key: (all_skills[key].casefold(), key))]

        comparison = self._comparison_for_analysis(job.id, history, diffs)
        for key, period in (("previous_sample", previous), ("current_sample", current)):
            comparison[key].update(
                observation_only_count=period.get("observation_only_count", 0),
                year_only_excluded_count=period.get("year_only_excluded_count", 0),
                observable_jd_count=period["observable_jd_count"],
            )
        comparison.update(comparison_id=f"comparison_{scope}", previous_version=previous["label"], current_version=current["label"])
        base = previous["effective_jd_count"]
        segments = [{
            "segment": "季度岗位样本", "region": "全部地区", "industry": job.industry,
            "previous_period": previous["label"], "current_period": current["label"],
            "growth_rate": round((current["effective_jd_count"] - base) / base, 4) if base else None,
            "company_count": current["company_count"], "evidence_count": current["raw_jd_count"],
            "highlight": "样本覆盖境内外招聘来源和各工作地点。日期仅精确到年份的记录纳入年度统计。技能提及率按提及该技术的 JD 权重合计除以同期有效 JD 权重合计，同一 JD 内同一技能只计一次。",
        }]
        return {
            "job_id": job.id, "role_name": job.name, "industry": job.industry, "periods": periods,
            "recommended_comparison": history["recommended_comparison"],
            "shared_evidence": job.id in AI_PRODUCT_MANAGER_ROLE_IDS,
            "previous_period": previous["id"], "current_period": current["id"],
            "calendar_period": history["calendar_period"], "annual_periods": history["annual_periods"],
            "year_only_jd_count": history["year_only_jd_count"], "matched_record_count": history["matched_record_count"],
            "comparison": comparison, "skills": skills, "diffs": diffs,
            "events": [_event(diff, index) for index, diff in enumerate(diffs)], "trend": trend,
            "annual_trend": annual_trend, "skill_options": skill_options, "segments": segments,
        }

    def quarter_evidences(
        self, job_id: str, previous_period: str | None, current_period: str | None, skill_id: str
    ) -> list[dict[str, Any]]:
        history = self._quarter_analysis(self._role(job_id), previous_period, current_period)
        result = []
        for which in ("previous", "current"):
            period = history[which]
            skill = period["skills"].get(skill_id)
            if not skill:
                continue
            for item in self.temporal.evidences(set(skill["evidence_ids"]), skill_name=skill["name"]):
                result.append(dict(item, period_id=period["id"], window=which))
        return result

    def job_detail(self, job_id: str) -> dict[str, Any]:
        if job_id.startswith("radar_"):
            from app.services.emerging_role_radar.candidate_catalog import (
                EmergingRoleCandidateCatalog,
            )

            catalog = EmergingRoleCandidateCatalog.from_path(
                settings.governed_jds_path,
                cutoff=datetime.strptime(
                    settings.emerging_role_cutoff_date,
                    "%Y-%m-%d",
                ).date(),
            )
            candidate = catalog.get(job_id)
            if candidate is not None:
                return candidate.detail()

        job = self._role(job_id)
        analysis = self._analysis(job)
        current_skills = analysis["current"]["skills"]
        observed_skills = {**analysis["previous"]["skills"], **current_skills}
        skills: list[dict[str, Any]] = []
        for observed in observed_skills.values():
            if observed["weight"] < 0.15:
                continue
            skills.append({
                "id": observed["skill_id"],
                "name": observed["name"],
                "category": "岗位能力",
                "skill_type": "skill_point",
                "tech_stack": "治理 JD 新增能力",
                "parent_skill": None,
                "prerequisites": [],
                "related_tools": [],
                "importance": observed["weight"],
                "is_must": observed["weight"] >= 0.5,
                "frequency": observed["frequency"],
                "growth_rate": 0.0,
                "confidence": min(0.95, 0.5 + observed["evidence_count"] * 0.06),
                "evidence_count": observed["evidence_count"],
            })
        temporal_evidences = self.temporal.evidences({
            evidence_id
            for item in analysis["changes"]
            for evidence_id in item["evidence_ids"]
        })
        return {
            "id": job.id,
            "name": job.name,
            "status": "active",
            "stage": "emerging",
            "confidence": 0.86 if analysis["available"] else 0.65,
            "first_seen_at": analysis["previous"]["start"] or analysis["current"]["start"] or "—",
            "updated_at": analysis["anchor_date"] or "—",
            "company_count": analysis["current"]["company_count"],
            "jd_count": analysis["current"]["raw_jd_count"],
            "current_version": "当前窗口",
            "audit_status": "pending",
            "definition": job.description,
            "responsibilities": [],
            "skills": skills,
            "tech_stacks": _tech_stacks(skills),
            "evidences": temporal_evidences,
            "temporal_summary": analysis,
        }

    def versions(self, job_id: str) -> list[dict[str, Any]]:
        job = self._role(job_id)
        analysis = self._analysis(job)
        return [self._window_version(job, key, analysis[key]) for key in ("previous", "current")]

    def version(self, job_id: str, version_id: str) -> dict[str, Any]:
        selected = next((item for item in self.versions(job_id) if item["id"] == version_id), None)
        if selected is None:
            raise RoleEvolutionServiceError("Job version not found", 404202, 404)
        return selected

    def evidences(self, role_or_event_id: str) -> list[dict[str, Any]]:
        for job in self._roles():
            diffs = self._temporal_diffs(job)
            if role_or_event_id == job.id:
                evidence_ids = {value for item in diffs for value in item.get("evidence_ids", [])}
                temporal_evidences = self.temporal.evidences(evidence_ids)
                return temporal_evidences or self._recruitment_evidences(role_or_event_id)
            event = next((item for item in diffs if item["related_event_id"] == role_or_event_id), None)
            if event:
                return self.temporal.evidences(set(event.get("evidence_ids", [])))
        return self._recruitment_evidences(role_or_event_id)

    def _recruitment_evidences(self, role_id: str) -> list[dict[str, Any]]:
        """Return governed JD evidence matched to this role, never a shared fixture."""

        from app.services.emerging_role_radar.recruitment_evidence import (
            build_recruitment_evidence,
        )

        try:
            job = _job(self.session, role_id)
            version = _latest_version(self.session, role_id)
        except RoleEvolutionServiceError:
            return []
        candidate = {
            "id": role_id,
            "name": job.name,
            "core_skills": [
                _skill(self.session, item)["name"]
                for item in (version.requirements or [])
            ],
            "core_responsibilities": [
                str(item) for item in (version.responsibilities or []) if item
            ],
        }
        recruitment = build_recruitment_evidence(
            settings.governed_jds_path,
            candidate,
        )
        result: list[dict[str, Any]] = []
        for posting in recruitment["job_postings"]:
            dimensions = posting["match_dimensions"]
            if posting["association_type"] == "direct_title":
                evidence_type = "same_title_direct"
                evidence_type_label = "同名直接招聘证据"
                stance = "support"
            elif (
                dimensions["name"] >= 0.75
                and max(dimensions["responsibility"], dimensions["capability"]) < 0.25
            ):
                evidence_type = "against_or_conflict"
                evidence_type_label = "反对或冲突证据"
                stance = "conflict"
            elif dimensions["responsibility"] >= dimensions["capability"]:
                evidence_type = "responsibility_related"
                evidence_type_label = "职责相关证据"
                stance = "support"
            else:
                evidence_type = "capability_related"
                evidence_type_label = "能力相关证据"
                stance = "support"
            result.append(
                {
                    "id": posting["id"],
                    "role_id": role_id,
                    "title": posting["title"],
                    "source": posting["source"],
                    "source_url": posting["source_url"],
                    "company": posting["company"],
                    "date": posting["published_at"] or "日期未披露",
                    "date_status": posting["date_status"],
                    "excerpt": posting["excerpt"],
                    "stance": stance,
                    "evidence_type": evidence_type,
                    "evidence_type_label": evidence_type_label,
                    "association_type": posting["association_type"],
                    "confidence": posting["match_score"],
                    "match_dimensions": dimensions,
                    "responsibilities": posting["responsibilities"],
                    "requirements": posting["requirements"],
                    "capabilities": posting["capabilities"],
                }
            )
        return result

    def temporal_summary(self, job_id: str) -> dict[str, Any]:
        return self._analysis(self._role(job_id))

    def recompute(self, job_id: str) -> dict[str, Any]:
        job = self._role(job_id)
        summary = self._analysis(job)
        diffs = self._temporal_diffs(job, summary)
        run_id = None
        if self.evolution_storage is not None:
            try:
                run_id = self.evolution_storage.persist_candidate(
                    role_id=job.id,
                    summary=summary,
                    changes=summary["changes"],
                )
            except SQLAlchemyError as error:
                raise RoleEvolutionServiceError(
                    "演化候选写入 PostgreSQL 失败，请确认已执行 007 号迁移。",
                    503204,
                    503,
                ) from error
        from app.services.role_evolution.confidence_routing import assess_change, AUTO_CONFIDENCE_THRESHOLD
        routing_preview = [assess_change(change, summary, summary["sample_assessment"]) for change in summary["changes"]]
        from app.services.role_evolution.evolution_review import EvolutionReviewService
        evidence_ids = {evidence_id for change in summary["changes"] for evidence_id in change.get("evidence_ids", [])}
        candidates = EvolutionReviewService(self.session).record(
            role_id=job.id, role_name=job.name, run_id=run_id, summary=summary,
            routing=routing_preview, evidences=self.temporal.evidences(evidence_ids, include_raw=True),
        )
        from app.services.role_evolution.evolution_auto_apply import apply_candidate
        for candidate in candidates:
            if candidate.snapshot.get("eligible_for_automation") and candidate.status in {"pending", "applying", "apply_failed"}:
                apply_candidate(self.session, candidate.id)
        self.session.expire_all()
        candidates = [self.session.get(type(candidate), candidate.id) for candidate in candidates]
        auto_count = sum(candidate.status == "auto_applied" for candidate in candidates)
        pending_count = sum(candidate.status in {"pending", "applying", "apply_failed"} for candidate in candidates)
        by_skill = {candidate.snapshot["change"]["skill_id"]: candidate for candidate in candidates}
        for decision in routing_preview:
            candidate = by_skill[decision["skill_id"]]
            decision["actual_action"] = candidate.status
            decision["graph_id"] = candidate.graph_id
            decision["reasons"] = candidate.reasons
        return {
            "job_id": job.id,
            "run_id": run_id,
            "routing_preview": {"threshold": AUTO_CONFIDENCE_THRESHOLD, "execution_enabled": True, "changes": routing_preview},
            "auto_updated_count": auto_count,
            "review_pending_count": pending_count,
            "review_candidate_ids": [item.id for item in candidates],
            "status": "candidate" if diffs else "insufficient_signal",
            "persisted": run_id is not None,
            "review_required": pending_count > 0,
            "summary": summary,
            "diffs": diffs,
            "events": [_event(item, index) for index, item in enumerate(diffs)],
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "publish_note": f"已自动写入 {auto_count} 条市场观测，{pending_count} 条待人工处理；岗位要求权重保持不变。",
        }

    def emerging_roles(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for item in self.list_jobs():
            detail = self.job_detail(item["id"])
            result.append({
                "id": item["id"],
                "name": item["name"],
                "status": item["status"],
                "current_version": item["current_version"],
                "updated_at": item["updated_at"],
                "core_skills": [skill["name"] for skill in detail["skills"][:6]],
            })
        return result

    def emerging_role(self, role_id: str) -> dict[str, Any]:
        role = next((item for item in self.emerging_roles() if item["id"] == role_id), None)
        if role is None:
            raise RoleEvolutionServiceError("Emerging role not found", 404301, 404)
        return role

    def diff(self, job_id: str, previous_id: str | None = None, current_id: str | None = None) -> list[dict[str, Any]]:
        return self._temporal_diffs(self._role(job_id))

    def timeline(self, job_id: str, granularity: str = "auto") -> list[dict[str, Any]]:
        job = self._role(job_id)
        analysis = self._analysis(job)
        if analysis["available"]:
            windows = self._trend_windows(analysis, granularity)
            result: list[dict[str, Any]] = []
            previous_observed: dict[str, Any] | None = None
            for index, item in enumerate(windows):
                has_sample = bool(item["skills"]) and item["effective_jd_count"] > 0
                structure_change = (
                    self._skill_structure_change(previous_observed, item)
                    if has_sample and previous_observed is not None
                    else None
                )
                confidence = self._timeline_sample_confidence(item) if has_sample else None
                result.append({
                    "version_id": f"{granularity}_{item['label']}",
                    "label": item["label"],
                    "period": f"{item['start']}~{item['end']}",
                    # Compatibility fields remain available for older clients,
                    # but are no longer interpreted as market demand.
                    "total_score": structure_change,
                    "evidence_count": item["raw_jd_count"] if has_sample else None,
                    "structure_change_index": structure_change,
                    "sample_confidence": confidence,
                    "confidence_level": self._confidence_level(confidence),
                    "jd_count": int(item["raw_jd_count"]),
                    "effective_jd_count": round(float(item["effective_jd_count"]), 1),
                    "company_count": int(item["company_count"]),
                    "source_count": int(item["source_count"]),
                    "skill_coverage_rate": float(item.get("skill_coverage_rate", 0)),
                    "change_count": len(analysis["changes"]) if index == len(windows) - 1 else 0,
                    "must_skill_count": sum(value["weight"] >= 0.5 for value in item["skills"].values()),
                    "optional_skill_count": sum(value["weight"] < 0.5 for value in item["skills"].values()),
                    "status_migration_count": len(analysis["changes"]) if index == len(windows) - 1 else 0,
                })
                if has_sample:
                    previous_observed = item
            return result
        return []

    @staticmethod
    def _skill_structure_change(previous: dict[str, Any], current: dict[str, Any]) -> float:
        before = {
            str(skill_id): float(value.get("frequency", 0))
            for skill_id, value in previous.get("skills", {}).items()
        }
        after = {
            str(skill_id): float(value.get("frequency", 0))
            for skill_id, value in current.get("skills", {}).items()
        }
        keys = set(before) | set(after)
        denominator = sum(max(before.get(key, 0), after.get(key, 0)) for key in keys)
        if denominator <= 0:
            return 0.0
        return round(
            sum(abs(before.get(key, 0) - after.get(key, 0)) for key in keys) / denominator,
            4,
        )

    @staticmethod
    def _timeline_sample_confidence(window: dict[str, Any]) -> float:
        jd_score = min(float(window.get("raw_jd_count", 0)) / 20, 1.0)
        company_score = min(float(window.get("company_count", 0)) / 10, 1.0)
        source_score = min(float(window.get("source_count", 0)) / 3, 1.0)
        skill_score = max(0.0, min(float(window.get("skill_coverage_rate", 0)), 1.0))
        return round(0.3 * jd_score + 0.3 * company_score + 0.25 * source_score + 0.15 * skill_score, 4)

    @staticmethod
    def _confidence_level(confidence: float | None) -> str:
        if confidence is None:
            return "none"
        if confidence >= 0.75:
            return "high"
        if confidence >= 0.5:
            return "medium"
        return "low"

    @staticmethod
    def _trend_windows(analysis: dict[str, Any], granularity: str) -> list[dict[str, Any]]:
        if granularity == "auto":
            return list(analysis.get("adaptive", []))
        if granularity == "week":
            return list(analysis.get("weekly", []))
        if granularity == "month":
            return list(analysis.get("monthly", []))
        if granularity == "year":
            return list(analysis.get("yearly", []))
        return list(analysis.get("quarterly", []))

    def events(self, job_id: str) -> list[dict[str, Any]]:
        diffs = self.diff(job_id)
        return [_event(item, index) for index, item in enumerate(diffs)]

    def skill_trend(self, job_id: str, skill_id: str, granularity: str = "auto") -> dict[str, Any]:
        job = self._role(job_id)
        analysis = self._analysis(job)
        windows = self._trend_windows(analysis, granularity)
        return self._trend_payload(analysis, windows, skill_id, granularity)

    @staticmethod
    def _trend_payload(
        analysis: dict[str, Any], windows: list[dict[str, Any]], skill_id: str, granularity: str,
        selected_ids: list[str] | None = None, limit: int = 8
    ) -> dict[str, Any]:
        ranked_skills: dict[str, dict[str, Any]] = {}
        for window in windows:
            for candidate_id, candidate in window["skills"].items():
                row = ranked_skills.setdefault(candidate_id, {"name": candidate["name"], "peak": 0.0})
                row["peak"] = max(float(row["peak"]), float(candidate.get("frequency", 0)))
        if selected_ids is None:
            selected_ids = (
                sorted(ranked_skills, key=lambda key: (-ranked_skills[key]["peak"], key))[:limit]
                if skill_id == "all" else [skill_id]
            )
        series = []
        for selected_id in selected_ids:
            metadata = ranked_skills.get(selected_id, {"name": selected_id})
            points = []
            for window in windows:
                skill = window["skills"].get(selected_id, {})
                frequency = skill_frequency(window, selected_id)
                points.append({
                    "period": window.get("label") or f"{window['start']}~{window['end']}",
                    "range": f"{window['start']}~{window['end']}",
                    "weight": frequency,
                    "evidence_count": int(skill.get("evidence_count", 0)),
                    "jd_count": window["raw_jd_count"],
                    "note": None if frequency is not None else "当期无可用技能观测",
                })
            series.append({"skill_id": selected_id, "skill": str(metadata["name"]), "points": points})
        primary = series[0] if series else {"skill_id": skill_id, "skill": skill_id, "points": []}
        previous_frequency = skill_frequency(analysis["previous"], primary["skill_id"])
        current_frequency = skill_frequency(analysis["current"], primary["skill_id"])
        return {
            "skill_id": skill_id,
            "skill": f"全部技能（Top {limit}）" if skill_id == "all" else primary["skill"],
            "unit": "技能提及率（占当期有效 JD）",
            "granularity": analysis.get("adaptive_granularity") if granularity == "auto" else granularity,
            "previous_weight": previous_frequency,
            "current_weight": current_frequency,
            "delta": current_frequency - previous_frequency if current_frequency is not None and previous_frequency is not None else None,
            "points": primary["points"],
            "series": series,
        }

    def lineage(self, job_id: str) -> dict[str, Any]:
        job = self._role(job_id)
        analysis = self._analysis(job)
        nodes = [{"id": f"{job.id}_root", "label": job.name, "type": "role", "period": "标准岗位", "description": "当前归一化岗位"}]
        for key in ("previous", "current"):
            window = analysis[key]
            label = window.get("label") or ("上一窗口" if key == "previous" else "当前窗口")
            nodes.append({
                "id": f"{job.id}_window_{key}", "label": label, "type": "window",
                "period": f"{window['start']}~{window['end']}",
                "description": f"{window['raw_jd_count']} 条 JD · {window['company_count']} 家企业 · {window['source_count']} 个来源",
            })
        changes = self._temporal_diffs(job, analysis)
        nodes.append({
            "id": f"{job.id}_changes", "label": "技能变化结论", "type": "change",
            "period": f"{len(changes)} 项变化", "description": "；".join(item["title"] if "title" in item else f"{item['skill']}：{item['change_label']}" for item in changes[:4]) or (analysis["sample_assessment"]["message"] if not analysis["sample_assessment"]["sufficient"] else "未发现达到阈值的变化"),
        })
        evidence_count = sum(int(item["evidence_count"]) for item in changes)
        nodes.append({
            "id": f"{job.id}_evidence", "label": "可核验 JD 证据", "type": "evidence",
            "period": f"{evidence_count} 条关联证据", "description": "点击左侧变化项查看企业、发布时间和 JD 原文片段",
        })
        edge_labels = ["形成基线", "进行对比", "产生变化", "由证据支撑"]
        edges = [{"id": f"lineage_{index}", "source": nodes[index]["id"], "target": nodes[index + 1]["id"], "type": "SUPPORTED_BY", "label": edge_labels[index], "confidence": 1.0} for index in range(len(nodes) - 1)]
        return {"nodes": nodes, "edges": edges}

    def segment_comparison(self, job_id: str) -> list[dict[str, Any]]:
        job = self._role(job_id)
        analysis = self._analysis(job)
        if analysis["available"]:
            return [{
                "segment": "治理 JD 时间窗口",
                "region": "全部地区",
                "industry": job.industry,
                "previous_period": f"{analysis['previous']['start']}~{analysis['previous']['end']}",
                "current_period": f"{analysis['current']['start']}~{analysis['current']['end']}",
                "growth_rate": analysis["growth_rate"],
                "company_count": analysis["current"]["company_count"],
                "evidence_count": analysis["current"]["raw_jd_count"],
                "highlight": analysis["metric_note"],
            }]
        return [{
            "segment": "治理 JD 时间窗口",
            "region": "全部地区",
            "industry": job.industry,
            "previous_period": "—",
            "current_period": "—",
            "growth_rate": None,
            "company_count": 0,
            "evidence_count": 0,
            "highlight": "当前没有可用于时间窗口计算的 PostgreSQL 治理 JD，不展示 SQLite 演示版本。",
        }]

    def event_causes(self, event_id: str) -> list[dict[str, Any]]:
        evidence = self.evidences(event_id)
        if evidence:
            return [{
                "id": f"cause_{event_id}",
                "kind": "fact",
                "title": "治理 JD 时间窗口共同指向",
                "description": "该变化由去重、时效和来源独立性治理后的招聘记录聚合得到；原因关系仍需结合外部 Evidence 和专家审核。",
                "evidence_count": len(evidence),
                "confidence": round(sum(float(item["confidence"]) for item in evidence) / len(evidence), 4),
                "evidence_ids": [item["id"] for item in evidence],
            }]
        return [{
            "id": f"cause_{event_id}",
            "kind": "inference",
            "title": "尚无可核验的 JD 证据",
            "description": "当前变化仅来自已发布版本差异，不能据此确认市场原因；请补充治理 JD 或外部 Evidence 后复核。",
            "evidence_count": 0,
            "confidence": 0.45,
            "evidence_ids": [],
        }]

    def _report_workspace(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if payload.get("scope_mode") == "quarter" or any(
            "-Q" in str(payload.get(key, "")) for key in ("previous_period", "current_period")
        ):
            return self.quarter_workspace(str(payload["job_id"]), payload.get("previous_period"), payload.get("current_period"))
        return None

    def report(self, payload: dict[str, Any]) -> dict[str, Any]:
        workspace = self._report_workspace(payload)
        if workspace is not None:
            return quarter_report(workspace, self._role(str(payload["job_id"])).name, payload.get("focus_skill_id"))
        job = self._role(str(payload.get("job_id")))
        analysis = self._analysis(job)
        assessment = analysis["sample_assessment"]
        diffs = self._temporal_diffs(job, analysis)
        evidence_count = len(self.evidences(job.id))
        focus = next((item for item in diffs if item["skill_id"] == payload.get("focus_skill_id")), diffs[0] if diffs else None)
        focus_name = focus["skill"] if focus else "岗位核心能力"
        sections = [
            {"id": "scope", "title": "一、分析范围与数据口径", "content": f"本报告分析 {job.name} 的岗位版本、能力权重和证据变化，当前重点为 {focus_name}。", "bullets": ["版本变化来自岗位版本快照，而不是单条 JD。", "证据、推断和专家判断分开记录。"]},
            {"id": "capability", "title": "二、能力结构变化", "content": "岗位要求由单点工具掌握转向任务链路和可验证项目证据。", "bullets": [item["description"] for item in diffs]},
            {"id": "candidate", "title": "三、对应聘者的适应要求", "content": f"应聘者需要围绕 {focus_name} 提供场景、过程、指标和结果完整的项目证据。", "bullets": ["把技能清单改写为可验证项目证据。", "优先补齐高影响变化项并形成可复现作品。"]},
            {"id": "manager", "title": "四、企业管理者的眼光变化", "content": "企业需要从静态关键词筛选转向动态能力模型、证据强度和迁移能力判断。", "bullets": ["岗位画像按版本维护。", "面试增加场景追问和证据核验。"]},
        ]
        if not assessment["sufficient"]:
            note = assessment["message"]
            return {"id": f"evo_report_{job.id}_{int(datetime.now(timezone.utc).timestamp())}",
                    "title": f"{job.name}动态演化报告", "status": "ready",
                    "generated_at": datetime.now(timezone.utc).isoformat(), "summary": note,
                    "highlights": [note], "sections": [{"id": "scope", "title": "季度样本覆盖",
                    "content": note, "bullets": [f"{label}：{analysis[key]['raw_jd_count']} 条 JD"
                    for key, label in (("previous", "上一窗口"), ("current", "当前窗口"))]}],
                    "key_findings": [note], "evidence_notes": [note],
                    "action_items": ["补充对应季度的岗位 JD 后重新比较。"], "evidence_count": evidence_count,
                    "export_status": "ready", "sample_sufficient": False}
        findings = [item["description"] for item in diffs[:5]] or ["当前版本暂无显著能力变化。"]
        return {"id": f"evo_report_{job.id}_{int(datetime.now(timezone.utc).timestamp())}", "title": f"{job.name}动态演化报告", "status": "ready", "generated_at": datetime.now(timezone.utc).isoformat(), "summary": "岗位变化报告已生成。", "highlights": findings, "sections": sections, "key_findings": findings, "evidence_notes": ["证据来自治理 JD 时间窗口；外部原因仍需 Evidence 交叉验证。", "低置信度结论需要专家复核。"], "action_items": ["将高影响变化提交专家审核。", "按新版本重算匹配结果。"], "evidence_count": evidence_count, "export_status": "ready"}

    def _fallback_ai_analysis(self, payload: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        if payload.get("scope_mode") == "quarter":
            return {"id": report["id"].replace("evo_report_", "evo_ai_", 1),
                    "provider": "mock", "model": "rule-based-evolution", "status": "ready",
                    "generated_at": report["generated_at"], "scope_summary": report["title"],
                    "confidence": 0.0, "evidence_count": report["evidence_count"],
                    "executive_opinion": report["summary"], "insights": [
                        {"id": f"quarter_{index}", "title": "季度观测", "content": value, "severity": "info", "evidence_ids": []}
                        for index, value in enumerate(report["highlights"])],
                    "risks": [], "recommendations": [], "review_required": True,
                    "disclaimer": "当前显示依据所选季度数据生成的统计摘要。"}
        focus = report["highlights"][0]
        evidence_items = self.evidences(str(payload.get("job_id")))
        evidence_ids = [item["id"] for item in evidence_items[:2]]
        return {
            "id": f"evo_ai_{payload.get('job_id')}_{int(datetime.now(timezone.utc).timestamp())}",
            "provider": "mock",
            "model": "rule-based-evolution-1.0",
            "status": "ready",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "scope_summary": f"岗位 {payload.get('job_id')} 的版本变化分析",
            "confidence": 0.82,
            "evidence_count": len(evidence_items),
            "executive_opinion": f"岗位能力正在从工具熟练度转向可验证的业务闭环。当前最重要信号是：{focus}。应聘者应补充真实项目证据，管理者应更新岗位版本和面试评价标准。",
            "insights": [{
                "id": "ai_insight_001",
                "title": "应聘者需要补足场景证据",
                "content": "简历应说明数据来源、处理流程、评测指标和迭代结果，而不只罗列技能名称。",
                "severity": "warning",
                "evidence_ids": evidence_ids,
            }],
            "risks": ["部分岗位可能只是名称变化，发布前需保留冲突证据。"],
            "recommendations": [
                {"id": "ai_candidate", "title": "补齐可验证项目", "owner": "candidate", "priority": "P0", "action": "围绕最高影响技能完成一个可复现项目。"},
                {"id": "ai_hr", "title": "更新岗位评价标准", "owner": "hr", "priority": "P0", "action": "从关键词命中升级为任务链路和证据强度评估。"},
            ],
            "review_required": True,
            "disclaimer": "该分析是审核辅助，不替代专家对原始证据的判断。",
        }

    @staticmethod
    def _list_of_strings(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()]

    def _normalize_spark_analysis(
        self,
        payload: dict[str, Any],
        report: dict[str, Any],
        generated: dict[str, Any],
    ) -> dict[str, Any]:
        raw_confidence = generated.get("confidence", 0.82)
        try:
            confidence = float(raw_confidence)
        except (TypeError, ValueError):
            confidence = 0.82
        if confidence > 1:
            confidence /= 100

        insights: list[dict[str, Any]] = []
        raw_insights = generated.get("insights", [])
        for index, item in enumerate(raw_insights if isinstance(raw_insights, list) else []):
            if not isinstance(item, dict):
                continue
            severity = str(item.get("severity", "warning"))
            if severity not in {"info", "warning", "critical"}:
                severity = "warning"
            insights.append({
                "id": str(item.get("id") or f"spark_insight_{index + 1}"),
                "title": str(item.get("title") or "岗位变化洞察"),
                "content": str(item.get("content") or "暂无详细说明。"),
                "severity": severity,
                "evidence_ids": self._list_of_strings(item.get("evidence_ids")),
            })

        recommendations: list[dict[str, Any]] = []
        raw_recommendations = generated.get("recommendations", [])
        for index, item in enumerate(raw_recommendations if isinstance(raw_recommendations, list) else []):
            if not isinstance(item, dict):
                continue
            priority = str(item.get("priority", "P1"))
            if priority not in {"P0", "P1", "P2"}:
                priority = "P1"
            owner = str(item.get("owner") or "candidate")
            if owner not in {"expert", "backend", "frontend", "hr", "candidate"}:
                owner = "candidate"
            recommendations.append({
                "id": str(item.get("id") or f"spark_rec_{index + 1}"),
                "title": str(item.get("title") or "补充岗位适应证据"),
                "owner": owner,
                "priority": priority,
                "action": str(item.get("action") or "围绕高影响变化项补充可验证项目证据。"),
            })

        raw_evidence_count = generated.get("evidence_count")
        try:
            evidence_count = int(raw_evidence_count or report["evidence_count"])
        except (TypeError, ValueError):
            evidence_count = report["evidence_count"]
        fallback = self._fallback_ai_analysis(payload, report)

        return {
            "id": f"evo_spark_{payload.get('job_id')}_{int(datetime.now(timezone.utc).timestamp())}",
            "provider": settings.llm_provider,
            "model": settings.generation_model,
            "status": "ready",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "scope_summary": str(generated.get("scope_summary") or f"岗位 {payload.get('job_id')} 的版本变化分析"),
            "confidence": max(0.0, min(confidence, 1.0)),
            "evidence_count": evidence_count,
            "executive_opinion": str(generated.get("executive_opinion") or report["summary"]),
            "insights": insights or fallback["insights"],
            "risks": self._list_of_strings(generated.get("risks")) or fallback["risks"],
            "recommendations": recommendations or fallback["recommendations"],
            "review_required": True,
            "disclaimer": f"由{settings.generation_label}大模型生成的 AI 辅助意见；岗位版本发布仍以证据审计和专家审核为准。",
        }

    async def ai_analysis(self, payload: dict[str, Any]) -> dict[str, Any]:
        workspace = self._report_workspace(payload)
        if workspace is None:
            report = self.report(payload)
        else:
            payload = {**payload, "scope_mode": "quarter", "previous_period": workspace["previous_period"],
                       "current_period": workspace["current_period"]}
            report = quarter_report(workspace, self._role(str(payload["job_id"])).name, payload.get("focus_skill_id"))
        if report.get("sample_sufficient") is False:
            return {"id": report["id"].replace("evo_report_", "evo_ai_", 1),
                    "provider": "mock", "model": "rule-based-evolution-1.0", "status": "ready",
                    "generated_at": report["generated_at"], "scope_summary": report["title"],
                    "confidence": 0.0, "evidence_count": report["evidence_count"],
                    "executive_opinion": report["summary"], "insights": [], "risks": report["highlights"],
                    "recommendations": [{"id": "coverage", "title": "补充季度样本", "owner": "hr",
                                         "priority": "P0", "action": report["action_items"][0]}],
                    "review_required": True, "disclaimer": report["summary"]}
        client = build_spark_client(settings)
        if client is None:
            return self._fallback_ai_analysis(payload, report)

        if workspace is None:
            diff_items = self.diff(str(payload.get("job_id")), payload.get("previous_period"), payload.get("current_period"))
            event_items = self.events(str(payload.get("job_id")))
            evidence_ids = set(self._list_of_strings(payload.get("evidence_ids")))
            evidence_items = [item for item in self.evidences(str(payload.get("job_id")))
                              if not evidence_ids or item["id"] in evidence_ids]
        else:
            focus = payload.get("focus_skill_id")
            diff_items = [item for item in workspace["diffs"] if not focus or item["skill_id"] == focus]
            event_ids = {item["related_event_id"] for item in diff_items}
            event_items = [item for item in workspace["events"] if item["id"] in event_ids]
            evidence_ids = {ev for item in diff_items for ev in item["evidence_ids"]}
            evidence_items = self.temporal.evidences(evidence_ids)
        system_prompt = (
            "你是岗位能力演化审计助手。只能根据输入的岗位版本差异、变化事件和证据摘要生成辅助意见，"
            "不能把推断当成事实，不能虚构证据。必须输出 JSON 对象，包含 scope_summary、confidence、"
            "evidence_count、executive_opinion、insights、risks、recommendations。"
            "insights 必须同时覆盖应聘者适应要求和企业管理者判断变化。所有结论都需要保留人工审核入口。"
        )
        user_prompt = json.dumps({
            "scope": {
                "job_id": payload.get("job_id"),
                "previous_period": payload.get("previous_period"),
                "current_period": payload.get("current_period"),
                "industry": payload.get("industry"),
                "region": payload.get("region"),
            },
            "quarter_report": report["sections"] if workspace is not None else None,
            "user_question": payload.get("user_question"),
            "diffs": diff_items,
            "events": event_items,
            "evidences": evidence_items,
        }, ensure_ascii=False)
        try:
            generated = await client.generate_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
            )
        except (SparkApiError, SparkConfigurationError, OSError) as error:
            raise RoleEvolutionServiceError(
                f"{settings.generation_label} AI 分析暂时不可用，请检查模型权限或稍后重试。",
                502901,
                502,
            ) from error
        return self._normalize_spark_analysis(payload, report, generated)

    def version_comparison(self, payload: dict[str, Any]) -> dict[str, Any]:
        job_id = str(payload.get("role_id"))
        job = self._role(job_id)
        analysis = self._analysis(job)
        diffs = self._temporal_diffs(job, analysis)
        comparison = self._comparison_for_analysis(job.id, analysis, diffs)
        comparison["evidence_count"] = len(self.evidences(job.id))
        return comparison

    @staticmethod
    def _comparison_for_analysis(job_id: str, analysis: dict[str, Any], diffs: list[dict[str, Any]]) -> dict[str, Any]:
        previous = analysis["previous"]
        current = analysis["current"]
        sample = analysis["sample_assessment"]
        change_counts = {kind: sum(item["change_kind"] == kind for item in diffs) for kind in ("add", "enhance", "decrease", "remove")}
        return {
            "comparison_id": f"comparison_{job_id}_jd_windows",
            "role_id": job_id,
            "previous_version": "上一窗口",
            "current_version": "当前窗口",
            "previous_score": round(float(previous["effective_jd_count"]), 1),
            "current_score": round(float(current["effective_jd_count"]), 1),
            "delta": round(float(current["effective_jd_count"]) - float(previous["effective_jd_count"]), 1),
            "impacted_skills": [item["skill"] for item in diffs],
            "critical_changes": [item["description"] for item in diffs],
            "suggestions": ["仅发布有多企业、多证据支持的变化。"],
            "evidence_count": len({record_id for w in (previous, current) for skill in w["skills"].values() for record_id in skill.get("evidence_record_ids", {}).values()}),
            "sample_assessment": sample,
            "previous_sample": {"jd_count": previous["raw_jd_count"], "effective_jd_count": previous["effective_jd_count"], "company_count": previous["company_count"], "source_count": previous["source_count"], "period": f"{previous['start']}~{previous['end']}" if previous["start"] else "—"},
            "current_sample": {"jd_count": current["raw_jd_count"], "effective_jd_count": current["effective_jd_count"], "company_count": current["company_count"], "source_count": current["source_count"], "period": f"{current['start']}~{current['end']}"},
            "change_counts": change_counts,
            "summary": sample["message"],
        }
