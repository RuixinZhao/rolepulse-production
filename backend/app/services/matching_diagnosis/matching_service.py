from __future__ import annotations

import math
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.domain.career_path.models import SkillRelation
from app.domain.matching_diagnosis.models import Job, JobVersion, MatchResult
from app.domain.talent_profile.profile import ResumeProfile, SkillCatalog
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.services.role_evolution.evolution_service import (
    RoleEvolutionService,
    RoleEvolutionServiceError,
)


WEIGHTS = {
    "required_skill_coverage": 0.35,
    "optional_skill_coverage": 0.08,
    "proficiency": 0.15,
    "project_evidence": 0.20,
    "freshness": 0.05,
    "industry_experience": 0.08,
    "development_potential": 0.05,
    "parse_confidence": 0.04,
}
ALGORITHM_VERSION = "hybrid-match-2.2"
LEVELS = {"foundation": 1, "beginner": 1, "intermediate": 2, "advanced": 3, "expert": 4,
          "aware": 1, "familiar": 2,
          "入门": 1, "初级": 1, "了解": 1, "中级": 2, "熟悉": 2,
          "高级": 3, "专家": 4, "精通": 4}


class MatchServiceError(Exception):
    def __init__(self, message: str, code: int, http_status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _freshness(last_used: str | None) -> float:
    if not last_used:
        return 0.55
    try:
        year, month = (int(value) for value in last_used[:7].split("-"))
        now = datetime.now(timezone.utc)
        months = max(0, (now.year - year) * 12 + now.month - month)
        return math.exp(-math.log(2) * months / 36)
    except (ValueError, TypeError):
        return 0.55


def _level_ratio(user_level: str | None, required_level: str | None) -> float:
    user = LEVELS.get(user_level or "", 1)
    required = LEVELS.get(required_level or "intermediate", 2)
    return min(1.0, user / required)


def _weighted_average(values: list[tuple[float, float]], default: float = 0.0) -> float:
    total = sum(weight for _, weight in values)
    return sum(value * weight for value, weight in values) / total if total else default


def _skill_review_status(skill: dict) -> str:
    return str(
        skill.get("review_status")
        or skill.get("verification_status")
        or skill.get("status")
        or ""
    ).lower()


def _skill_is_rejected(skill: dict) -> bool:
    return _skill_review_status(skill) in {"rejected", "user_rejected"}


def _effective_evidence_strength(skill: dict) -> float:
    evidence = float(skill.get("evidence_strength", 0.4))
    if _skill_review_status(skill) in {"pending", "self_reported", "unverified"}:
        return min(evidence, 0.35)
    return evidence


def _project_evidence(skill: dict, projects: list[dict]) -> float:
    """Score evidence anchored in extracted project text, responsibilities and outcomes."""
    name = str(skill.get("name") or "").lower()
    if not name:
        return 0.0
    scores: list[float] = []
    for project in projects:
        text = " ".join(str(project.get(key) or "") for key in
                         ("name", "description", "role", "technologies", "responsibilities", "outcomes", "achievements")).lower()
        if name not in text and str(skill.get("skill_id") or "").lower() not in text:
            continue
        score = 0.45
        responsibilities = " ".join(str(project.get(key) or "") for key in ("responsibilities", "description", "role"))
        if responsibilities:
            score = 0.70
        if any(token in responsibilities for token in ("主导", "架构", "优化", "选型", "指导")):
            score = 0.85
        if project.get("outcomes") or project.get("achievements") or any(token in responsibilities for token in ("提升", "降低", "%", "准确率", "性能")):
            score = 1.0
        scores.append(score)
    if not scores:
        return 0.20 if skill.get("evidence") else 0.0
    return min(1.0, max(scores) + (sum(scores) / len(scores)) * 0.3)


def _medium_ceiling_from_skill_gaps(
    score: float,
    assessments: list[dict],
    *,
    hard_gate_failed: bool,
) -> tuple[float, list[str]]:
    """Apply conservative score ceilings for non-fatal but material gaps.

    The weighted score can otherwise over-promote candidates whose hard gates
    pass but who still have several missing non-core skills, or candidates whose
    skill names are present while project/verification evidence is weak.  Those
    profiles are useful shortlist candidates, but should remain in the medium
    band until the gaps are resolved.
    """

    if hard_gate_failed:
        return min(score, 59.0), ["硬门槛未通过，最终分数封顶为低匹配"]

    total_count = len(assessments)
    missing_count = sum(1 for item in assessments if item["category"] == "missing")
    partial_without_transfer_count = sum(
        1
        for item in assessments
        if item["category"] == "partial" and not item.get("transfer_applied")
    )
    material_gap_count = missing_count + partial_without_transfer_count
    material_gap_ratio = material_gap_count / total_count if total_count else 0.0
    penalties: list[str] = []
    ceiling: float | None = None

    if missing_count >= 2 or material_gap_ratio >= 0.25:
        ceiling = 74.0
        penalties.append("存在多个非硬门槛能力缺口，最高按中匹配处理")
    if partial_without_transfer_count >= 2:
        ceiling = min(ceiling or 74.0, 74.0)
        penalties.append("存在多个非迁移型部分满足技能，最高按中匹配处理")

    return (min(score, ceiling), penalties) if ceiling is not None else (score, penalties)


def _dataset_scope(payload: dict, job: Job) -> dict:
    raw_scope = payload.get("dataset_scope") or {}
    industries = list(dict.fromkeys([
        *(raw_scope.get("industries") or []),
        *([payload["industry"]] if payload.get("industry") else []),
        job.industry,
    ]))
    regions = list(dict.fromkeys([
        *(raw_scope.get("regions") or []),
        *([payload["region"]] if payload.get("region") else []),
    ]))
    return {
        "industries": industries,
        "regions": regions,
        "include_emerging_roles": bool(raw_scope.get("include_emerging_roles", True)),
        "include_knowledge_graph": bool(raw_scope.get("include_knowledge_graph", True)),
        "include_historical_benchmarks": bool(raw_scope.get("include_historical_benchmarks", True)),
    }


class MatchEngine:
    def __init__(self, session: Session) -> None:
        self.session = session
        self._transfer_map_cache: dict[str, list[tuple[str, float]]] | None = None

    def transfer_map(self) -> dict[str, list[tuple[str, float]]]:
        """Return skill-transfer edges once per matching service instance.

        Top-N ranking evaluates every active job.  Querying the same transfer
        table for each candidate role is pure repeated work, so keep it in
        memory for the lifetime of the request.
        """
        if self._transfer_map_cache is None:
            transfers = list(self.session.scalars(
                select(SkillRelation).where(SkillRelation.relation_type == "transfer")
            ))
            transfer_map: dict[str, list[tuple[str, float]]] = {}
            for relation in transfers:
                transfer_map.setdefault(relation.target_skill_id, []).append((
                    relation.source_skill_id,
                    relation.weight,
                ))
            self._transfer_map_cache = transfer_map
        return self._transfer_map_cache

    def resolve_job_version(self, job_id: str, version_id: str | None = None) -> tuple[Job, JobVersion]:
        job = self.session.get(Job, job_id)
        if job is None:
            raise MatchServiceError("Job not found", 404201, 404)
        if version_id:
            version = self.session.get(JobVersion, version_id)
            if version is None or version.job_id != job_id:
                raise MatchServiceError("Job version not found", 404202, 404)
        else:
            version = self.session.scalar(
                select(JobVersion).where(JobVersion.job_id == job_id)
                .order_by(JobVersion.published_at.desc())
            )
        if version is None:
            raise MatchServiceError("Job has no published version", 409201, 409)
        return job, version

    def dataset_context(
        self,
        job: Job,
        payload: dict,
        *,
        emerging_roles: list[dict] | None = None,
    ) -> dict:
        scope = _dataset_scope(payload, job)
        knowledge_graphs = []
        if scope["include_knowledge_graph"]:
            repository = FileKnowledgeGraphRepository(settings.knowledge_graph_store_path)
            for graph in repository.latest():
                role_name = graph.role.name
                related = (
                    role_name in job.name
                    or job.name in role_name
                    or bool(set(graph.role.industries) & set(scope["industries"]))
                )
                knowledge_graphs.append({
                    "graph_id": graph.graph_id,
                    "role_name": role_name,
                    "related": related,
                    "skill_count": len(graph.skills),
                    "evidence_count": len(graph.evidences),
                    "skills": [{"id": skill.id, "name": skill.name} for skill in graph.skills],
                })
            if not any(item["related"] for item in knowledge_graphs):
                for item in knowledge_graphs[:3]:
                    item["related"] = True
        selected_graphs = [item for item in knowledge_graphs if item["related"]]
        skill_catalog_count = len(list(self.session.scalars(select(SkillCatalog.id))))
        resume_profile_count = len(list(self.session.scalars(select(ResumeProfile.id))))
        historical_match_count = len(list(self.session.scalars(select(MatchResult.id))))
        job_count = len(list(self.session.scalars(select(Job.id).where(Job.active))))
        version_count = len(list(self.session.scalars(select(JobVersion.id))))
        emerging_roles = []
        if scope["include_emerging_roles"]:
            try:
                emerging_roles = RoleEvolutionService(self.session).emerging_roles()
            except RoleEvolutionServiceError:
                emerging_roles = []
        return {
            "scope": scope,
            "source_summary": [
                {"dataset": "job_versions", "label": "岗位版本库", "count": version_count},
                {"dataset": "skill_catalog", "label": "技能词典", "count": skill_catalog_count},
                {"dataset": "resume_profiles", "label": "已确认人才画像", "count": resume_profile_count},
                {"dataset": "knowledge_graphs", "label": "岗位知识图谱", "count": len(selected_graphs)},
                {"dataset": "emerging_roles", "label": "新岗位雷达", "count": len(emerging_roles)},
                {"dataset": "historical_matches", "label": "历史匹配样本", "count": historical_match_count},
            ],
            "selected_knowledge_graphs": [
                {
                    "graph_id": item["graph_id"],
                    "role_name": item["role_name"],
                    "skill_count": item["skill_count"],
                    "evidence_count": item["evidence_count"],
                }
                for item in selected_graphs
            ],
            "knowledge_graph_skills": [
                skill
                for graph in selected_graphs
                for skill in graph["skills"]
            ],
            "job_dataset_count": job_count,
        }

    def evaluate(self, profile: ResumeProfile | dict, job: Job, version: JobVersion, dataset_context: dict | None = None) -> dict:
        profile_data = profile if isinstance(profile, dict) else {
            "skills": profile.skills, "projects": profile.projects, "industries": profile.industries
        }
        projects = profile_data.get("projects", []) or []
        profile_skills = [
            item
            for item in profile_data.get("skills", [])
            if not _skill_is_rejected(item)
        ]
        excluded_skill_count = len(profile_data.get("skills", [])) - len(profile_skills)
        user_skills = {
            (item.get("skill_id") or item.get("name")): item
            for item in profile_skills
        }
        by_name = {item.get("name"): item for item in profile_skills}
        transfer_map = self.transfer_map()
        graph_skills_by_name: dict[str, list[dict]] = {}
        for graph_skill in (dataset_context or {}).get("knowledge_graph_skills", []):
            graph_skills_by_name.setdefault(graph_skill["name"], []).append(graph_skill)

        assessments = []
        required_values: list[tuple[float, float]] = []
        optional_values: list[tuple[float, float]] = []
        proficiency_values = []
        evidence_values = []
        project_evidence_values = []
        parse_confidence_values = []
        freshness_values = []
        hard_gate_failed = False
        transferable = []
        for requirement in version.requirements or []:
            skill_id = requirement["skill_id"]
            user_skill = user_skills.get(skill_id) or by_name.get(requirement.get("name"))
            transfer_source = None
            transfer_credit = 0.0
            if user_skill is None:
                for source_id, weight in transfer_map.get(skill_id, []):
                    if source_id in user_skills and weight > transfer_credit:
                        transfer_source, transfer_credit = user_skills[source_id], weight
            if user_skill:
                level = _level_ratio(user_skill.get("proficiency") or user_skill.get("level"), requirement.get("level_required"))
                evidence = _effective_evidence_strength(user_skill)
                project_evidence = _project_evidence(user_skill, projects)
                parse_confidence = min(1.0, max(0.0, float(user_skill.get("confidence", 0.7))))
                fresh = _freshness(user_skill.get("last_used"))
                satisfaction = min(1.0, level * (0.6 + 0.4 * max(evidence, project_evidence)) * (0.85 + 0.15 * fresh) * (0.85 + 0.15 * parse_confidence))
            elif transfer_source:
                level = _level_ratio(transfer_source.get("proficiency") or transfer_source.get("level"), requirement.get("level_required"))
                evidence = _effective_evidence_strength(transfer_source)
                project_evidence = _project_evidence(transfer_source, projects)
                parse_confidence = min(1.0, max(0.0, float(transfer_source.get("confidence", 0.7))))
                fresh = _freshness(transfer_source.get("last_used"))
                satisfaction = min(0.79, level * evidence * fresh * transfer_credit)
            else:
                level = evidence = satisfaction = 0.0
                fresh = 0.0
                project_evidence = 0.0
                parse_confidence = 0.0
            if user_skill and evidence < 0.4:
                category = "insufficient_evidence"
            elif satisfaction >= 0.8:
                category = "matched"
            elif satisfaction >= 0.4:
                category = "partial"
            else:
                category = "missing"
            if transfer_source:
                transferable.append({
                    "name": requirement["name"], "from_skill": transfer_source.get("name"),
                    "transfer_credit": round(transfer_credit, 2),
                    "requirement": requirement["requirement"],
                    "level_required": requirement.get("level_required", "intermediate"),
                    "user_level": transfer_source.get("level"),
                    "evidence": f"可由 {transfer_source.get('name')} 迁移，折算系数 {transfer_credit:.2f}",
                    "priority": "medium", "graph_node_id": skill_id,
                })
            weight = float(requirement.get("importance", 1.0))
            target = required_values if requirement["requirement"] == "required" else optional_values
            target.append((satisfaction, weight))
            if user_skill:
                proficiency_values.append((level, weight))
                evidence_values.append((evidence, weight))
                project_evidence_values.append((max(evidence, project_evidence), weight))
                parse_confidence_values.append((parse_confidence, weight))
                freshness_values.append((fresh, weight))
            if requirement.get("hard_gate") and satisfaction < 0.4:
                hard_gate_failed = True
            priority = "high" if requirement["requirement"] == "required" and satisfaction < 0.8 else "medium"
            graph_matches = graph_skills_by_name.get(requirement["name"], [])
            assessments.append({
                "name": requirement["name"], "skill_id": skill_id,
                "requirement": requirement["requirement"],
                "level_required": requirement.get("level_required", "intermediate"),
                "user_level": user_skill.get("level") if user_skill else None,
                "evidence": user_skill.get("evidence", "简历中未发现直接证据") if user_skill else "简历中未发现直接证据",
                "evidence_items": user_skill.get("evidence_items", []) if user_skill else [],
                "evidence_analysis": user_skill.get("evidence_analysis") if user_skill else None,
                "evidence_grade": user_skill.get("evidence_grade", "D") if user_skill else "D",
                "verification_status": user_skill.get("verification_status", "self_reported") if user_skill else "unverified",
                "evidence_strength": round(evidence, 3), "project_evidence": round(project_evidence, 3), "parse_confidence": round(parse_confidence, 3), "freshness": round(fresh, 3),
                "satisfaction": round(satisfaction, 3), "category": category,
                "transfer_applied": bool(transfer_source),
                "priority": priority, "graph_node_id": skill_id,
                "importance": weight, "hard_gate": bool(requirement.get("hard_gate")),
                "dataset_sources": [
                    "resume_profile",
                    "job_version",
                    *(["knowledge_graph"] if graph_matches else []),
                    *(["skill_transfer"] if transfer_source else []),
                ],
                "graph_evidence_count": len(graph_matches),
            })

        required_score = _weighted_average(required_values) * 100
        optional_score = _weighted_average(optional_values, 1.0) * 100
        proficiency_score = _weighted_average(proficiency_values) * 100
        evidence_score = _weighted_average(project_evidence_values) * 100
        parse_confidence_score = _weighted_average(parse_confidence_values, 0.7) * 100
        freshness_score = _weighted_average(freshness_values) * 100
        industries = profile_data.get("industries", [])
        industry_score = 100.0 if job.industry in industries else (40.0 if not industries else 20.0)
        missing_count = sum(1 for item in assessments if item["category"] == "missing")
        development_score = min(100.0, 45 + len(transferable) * 12 + max(0, 5 - missing_count) * 5)
        dimensions = {
            "required_skill_coverage": round(required_score, 1),
            "optional_skill_coverage": round(optional_score, 1),
            "proficiency": round(proficiency_score, 1),
            "project_evidence": round(evidence_score, 1),
            "freshness": round(freshness_score, 1),
            "industry_experience": round(industry_score, 1),
            "development_potential": round(development_score, 1),
            "parse_confidence": round(parse_confidence_score, 1),
        }
        raw_score = sum(dimensions[key] * WEIGHTS[key] for key in WEIGHTS)
        score, score_penalties = _medium_ceiling_from_skill_gaps(
            raw_score,
            assessments,
            hard_gate_failed=hard_gate_failed,
        )
        grouped = {category: [item for item in assessments if item["category"] == category]
                   for category in ("matched", "partial", "missing", "insufficient_evidence")}
        critical = [f"{item['name']} 为硬性必备技能且当前未满足" for item in assessments if item["hard_gate"] and item["satisfaction"] < 0.4]
        risks = [f"必备技能 {item['name']} 的证据或熟练度不足" for item in assessments if item["requirement"] == "required" and item["satisfaction"] < 0.8]
        risks.extend(score_penalties)
        recommendations = [f"优先补齐 {item['name']}，并用可运行项目形成证据" for item in assessments if item["priority"] == "high"][:5]
        if dataset_context and dataset_context.get("selected_knowledge_graphs"):
            recommendations.append("结合知识图谱中的岗位-职责-技能证据，复核缺口是否属于跨岗位可迁移能力。")
        return {
            "score": round(score, 1), "raw_score": round(raw_score, 1),
            "dimensions": dimensions,
            "matched_skills": grouped["matched"], "partial_skills": grouped["partial"],
            "missing_skills": grouped["missing"],
            "insufficient_evidence_skills": grouped["insufficient_evidence"],
            "critical_gaps": critical, "transferable_skills": transferable,
            "score_penalties": score_penalties,
            "risks": risks, "recommendations": recommendations,
            "hard_gate_passed": not hard_gate_failed,
            "algorithm_version": ALGORITHM_VERSION,
            "weights": WEIGHTS,
            "assessments": assessments,
            "dataset_context": dataset_context or {},
            "data_quality": {
                "excluded_skill_count": excluded_skill_count,
            },
        }

    def evaluate_with_ai(self, profile, job, version, *, complete, dataset_context=None):
        """Explicit AI route; caller must authorize and supply the model transport."""
        from app.services.matching_diagnosis.semantic_review import evaluate_with_review
        return evaluate_with_review(self, profile, job, version, complete=complete, dataset_context=dataset_context)

    def graph_overlay(self, result: dict, job: Job) -> dict:
        nodes = [{"id": job.id, "name": job.name, "type": "job", "status": "target"}]
        edges = []
        for item in result["assessments"]:
            nodes.append({
                "id": item["skill_id"], "name": item["name"], "type": "skill",
                "status": item["category"], "importance": item["importance"],
            })
            edges.append({
                "id": f"overlay_{job.id}_{item['skill_id']}", "source": job.id,
                "target": item["skill_id"], "type": "REQUIRES" if item["requirement"] == "required" else "PREFERS",
                "status": item["category"], "confidence": item["satisfaction"],
            })
        for graph in result.get("dataset_context", {}).get("selected_knowledge_graphs", []):
            graph_node_id = f"kg:{graph['graph_id']}"
            nodes.append({
                "id": graph_node_id,
                "name": graph["role_name"],
                "type": "knowledge_graph",
                "status": "reference_dataset",
                "skill_count": graph["skill_count"],
                "evidence_count": graph["evidence_count"],
            })
            edges.append({
                "id": f"overlay_{job.id}_{graph['graph_id']}",
                "source": job.id,
                "target": graph_node_id,
                "type": "BENCHMARKED_BY",
                "status": "reference_dataset",
                "confidence": 0.72,
            })
        return {"nodes": nodes, "edges": edges}

    def benchmark_summary(self, job: Job, score: float) -> dict:
        same_job_scores = list(
            self.session.scalars(select(MatchResult.score).where(MatchResult.job_id == job.id))
        )
        all_scores = list(self.session.scalars(select(MatchResult.score)))
        if same_job_scores:
            lower_or_equal = sum(1 for item in same_job_scores if item <= score)
            percentile = round(lower_or_equal / len(same_job_scores) * 100, 1)
        else:
            percentile = None
        return {
            "same_job_match_count": len(same_job_scores),
            "all_match_count": len(all_scores),
            "same_job_average_score": round(sum(same_job_scores) / len(same_job_scores), 1) if same_job_scores else None,
            "score_percentile_in_same_job": percentile,
        }


class MatchingService:
    def __init__(self, session: Session, owner_id: str) -> None:
        self.session = session
        self.owner_id = owner_id
        self.engine = MatchEngine(session)

    def create(self, payload: dict) -> MatchResult:
        profile = self.session.scalar(select(ResumeProfile).where(
            ResumeProfile.resume_id == payload["resume_id"],
            ResumeProfile.owner_id == self.owner_id,
        ))
        if profile is None:
            raise MatchServiceError("Resume not found", 404204, 404)
        if not profile.confirmed:
            raise MatchServiceError("Resume profile must be confirmed before matching", 409203, 409)
        job, version = self.engine.resolve_job_version(payload["job_id"], payload.get("job_version_id"))
        dataset_context = self.engine.dataset_context(job, payload)
        result_payload = self.engine.evaluate(profile, job, version, dataset_context)
        match_id = f"match_{uuid4().hex}"
        result_payload.update({
            "match_id": match_id, "resume_id": payload["resume_id"], "job_id": job.id,
            "job_version_id": version.id, "job_name": job.name,
        })
        result_payload["benchmark_summary"] = self.engine.benchmark_summary(job, result_payload["score"])
        result_payload["graph_overlay"] = self.engine.graph_overlay(result_payload, job)
        record = MatchResult(
            id=match_id, owner_id=self.owner_id,
            resume_id=payload["resume_id"], job_id=job.id, job_version_id=version.id,
            score=result_payload["score"], payload=result_payload,
            algorithm_version=ALGORITHM_VERSION,
        )
        self.session.add(record)
        self.session.commit()
        self.session.refresh(record)
        return record

    def rank(self, payload: dict, limit: int = 6) -> dict:
        """Evaluate active database jobs and return a Top-N ranking.

        Ranking intentionally does not create ``MatchResult`` rows. A row is
        only persisted after the user chooses a target role for the detailed
        one-click diagnosis.
        """
        profile = self.session.scalar(select(ResumeProfile).where(
            ResumeProfile.resume_id == payload["resume_id"],
            ResumeProfile.owner_id == self.owner_id,
        ))
        if profile is None:
            raise MatchServiceError("Resume not found", 404204, 404)
        if not profile.confirmed:
            raise MatchServiceError("Resume profile must be confirmed before matching", 409203, 409)

        jobs = list(self.session.scalars(select(Job).where(Job.active).order_by(Job.name)))
        ranking_context = {
            "scope": _dataset_scope(payload, jobs[0]) if jobs else (payload.get("dataset_scope") or {}),
            "source_summary": [],
            "selected_knowledge_graphs": [],
            "knowledge_graph_skills": [],
            "job_dataset_count": len(jobs),
        }
        ranked: list[dict] = []
        for job in jobs:
            try:
                _, version = self.engine.resolve_job_version(job.id, payload.get("job_version_id"))
            except MatchServiceError:
                continue
            evaluated = self.engine.evaluate(profile, job, version, ranking_context)
            dimensions = evaluated.get("dimensions", {})
            strongest = max(dimensions, key=dimensions.get) if dimensions else "development_potential"
            ranked.append({
                "job_id": job.id,
                "job_name": job.name,
                "job_version_id": version.id,
                "score": evaluated["score"],
                "hard_gate_passed": evaluated["hard_gate_passed"],
                "matched_skill_count": len(evaluated["matched_skills"]),
                "critical_gap_count": len(evaluated["critical_gaps"]),
                "top_strength": strongest,
            })

        ranked.sort(key=lambda item: (-item["score"], item["job_name"]))
        items = [dict(item, rank=index + 1) for index, item in enumerate(ranked[:limit])]
        return {
            "resume_id": payload["resume_id"],
            "algorithm_version": ALGORITHM_VERSION,
            "evaluated_job_count": len(ranked),
            "items": items,
        }

    def get(self, match_id: str) -> MatchResult:
        result = self.session.scalar(select(MatchResult).where(
            MatchResult.id == match_id,
            MatchResult.owner_id == self.owner_id,
        ))
        if result is None:
            raise MatchServiceError("Match result not found", 404203, 404)
        return result

    def explanation(self, result: MatchResult) -> dict:
        payload = result.payload
        return {
            "match_id": result.id, "algorithm_version": result.algorithm_version,
            "formula": "weighted dimensions; hard-gate failures cap the final score at 59",
            "raw_score": payload["raw_score"], "score": payload["score"],
            "hard_gate_passed": payload["hard_gate_passed"],
            "dimensions": [
                {"key": key, "score": payload["dimensions"][key], "weight": weight,
                 "contribution": round(payload["dimensions"][key] * weight, 2)}
                for key, weight in WEIGHTS.items()
            ],
            "skill_rules": payload["assessments"],
            "penalties": payload["critical_gaps"],
            "recommendations": payload["recommendations"],
        }
