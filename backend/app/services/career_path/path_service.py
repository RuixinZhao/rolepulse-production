from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
from time import perf_counter
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.domain.career_path.models import (
    LearningResource,
    PathPlan,
    PathSimulation,
    SkillRelation,
)
from app.domain.matching_diagnosis.models import Job, JobVersion
from app.domain.talent_profile.profile import ResumeProfile, SkillCatalog
from app.core.config import settings
from app.integrations.spark import SparkApiError, SparkConfigurationError
from app.integrations.spark_factory import build_spark_client
from app.services.matching_diagnosis.matching_service import MatchEngine, MatchServiceError


class PathServiceError(Exception):
    def __init__(self, message: str, code: int, http_status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


@dataclass(frozen=True)
class Action:
    skill_id: str
    name: str
    hours: int
    gain: float
    difficulty: int
    prerequisites: tuple[str, ...]
    project: str
    resource_title: str
    resource_provider: str
    resource_type: str
    resource_id: str | None = None


class CareerPathService:
    def __init__(self, session: Session, owner_id: str) -> None:
        self.session = session
        self.owner_id = owner_id
        self.engine = MatchEngine(session)

    def _profile(self, resume_id: str) -> ResumeProfile:
        profile = self.session.scalar(select(ResumeProfile).where(
            ResumeProfile.resume_id == resume_id,
            ResumeProfile.owner_id == self.owner_id,
        ))
        if profile is None:
            raise PathServiceError("Resume not found", 404304, 404)
        if not profile.confirmed:
            raise PathServiceError("Confirmed resume profile required", 409301, 409)
        return profile

    @staticmethod
    def _profile_dict(profile: ResumeProfile) -> dict:
        return {"skills": [dict(item) for item in profile.skills if item.get("status") != "rejected" and item.get("review_status") != "rejected"], "projects": profile.projects, "industries": profile.industries}

    def _projected_result(self, profile: ResumeProfile, job: Job, version: JobVersion, skill_ids: set[str]) -> dict:
        data = self._profile_dict(profile)
        existing = {item.get("skill_id") for item in data["skills"]}
        catalog = {skill.id: skill for skill in self.session.scalars(select(SkillCatalog).where(SkillCatalog.id.in_(skill_ids))).all()}
        now = datetime.now(timezone.utc).strftime("%Y-%m")
        for skill_id in skill_ids - existing:
            skill = catalog.get(skill_id)
            if skill:
                data["skills"].append({
                    "skill_id": skill.id, "name": skill.name,
                    "proficiency": "intermediate", "level": "中级", "years": 0.2,
                    "last_used": now, "evidence_strength": 0.8, "confidence": 0.75,
                    "alignment_status": "candidate", "status": "needs_evidence",
                    "evidence": "完成规划中的能力验证项目后形成的预测证据",
                })
        return self.engine.evaluate(data, job, version)

    def _actions(
        self,
        profile: ResumeProfile,
        job: Job,
        version: JobVersion,
        current: dict,
        preferences: dict,
    ) -> list[Action]:
        # A growth plan addresses only skills that are absent, not skills the
        # candidate partly knows or still needs to substantiate with evidence.
        gaps = [item for item in current["assessments"] if item["category"] == "missing"]
        skill_ids = {item["skill_id"] for item in gaps}
        catalog = {skill.id: skill for skill in self.session.scalars(
            select(SkillCatalog).where(SkillCatalog.id.in_(skill_ids))
        ).all()}
        relations = list(self.session.scalars(
            select(SkillRelation).where(
                SkillRelation.target_skill_id.in_(skill_ids),
                SkillRelation.relation_type == "prerequisite",
            )
        ))
        prereq_map: dict[str, list[str]] = {}
        for relation in relations:
            prereq_map.setdefault(relation.target_skill_id, []).append(relation.source_skill_id)
        resource_rows = list(self.session.scalars(
            select(LearningResource).where(LearningResource.skill_id.in_(skill_ids))
        ).all())
        resources: dict[str, list[LearningResource]] = {}
        for resource in resource_rows:
            resources.setdefault(resource.skill_id, []).append(resource)
        actions = []
        for gap in gaps:
            skill = catalog.get(gap["skill_id"])
            if not skill:
                continue
            projected = self._projected_result(profile, job, version, {skill.id})
            gain = max(0.1, projected["score"] - current["score"])
            candidates = resources.get(skill.id, [])
            affordable = [item for item in candidates if preferences.get("cost_preference") != "low" or item.cost_level == "free"]
            # Lightweight deterministic RAG ranking: exact skill coverage,
            # user constraints, quality and freshness are all considered.
            pool = affordable or candidates
            resource = (sorted(pool, key=lambda value: (
                skill.id in (value.covered_skill_ids or [value.skill_id]),
                float(value.quality_score or 0),
                value.last_verified_at or datetime.min.replace(tzinfo=timezone.utc),
            ), reverse=True) or [None])[0]
            project = (
                resource.project_template if resource and preferences.get("accept_projects", True)
                else f"完成 {skill.name} 的可复现练习，并记录关键结论和验证结果"
            )
            actions.append(Action(
                skill_id=skill.id, name=skill.name,
                hours=resource.estimated_hours if resource else skill.estimated_hours,
                gain=round(gain, 1), difficulty=skill.difficulty,
                prerequisites=tuple(prereq_map.get(skill.id, [])[:2]), project=project,
                resource_title=resource.title if resource else "暂无已验证课程",
                resource_provider=resource.provider if resource else "课程库",
                resource_type=resource.resource_type if resource else "unavailable",
                resource_id=resource.id if resource else None,
            ))
        return actions

    @staticmethod
    def _required_text_list(value: object, field: str) -> list[str]:
        if not isinstance(value, list) or not value:
            raise PathServiceError(f"LLM 返回的 {field} 不完整，请重新生成。", 502903, 502)
        # Providers occasionally serialize short list items as numbers or
        # other JSON scalar values. Coerce safe scalars while still rejecting
        # empty or nested structures.
        items = [str(entry).strip() for entry in value if isinstance(entry, (str, int, float)) and str(entry).strip()]
        if not items:
            raise PathServiceError(f"LLM 返回的 {field} 不完整，请重新生成。", 502903, 502)
        return items[:2]

    @staticmethod
    def _normalize_learning_guide(item: dict, generated: dict) -> dict:
        if not isinstance(generated, dict):
            raise PathServiceError("LLM 未返回有效学习计划，请重新生成。", 502903, 502)
        goal = generated.get("learning_goal")
        raw_stages = generated.get("stages")
        final_deliverables = generated.get("final_deliverables")
        expected_hours = max(3, int(item.get("estimated_hours") or 12))
        if not isinstance(goal, str) or not goal.strip() or not isinstance(raw_stages, list) or len(raw_stages) != 3:
            raise PathServiceError("LLM 返回的学习计划不完整，请重新生成。", 502903, 502)

        resources = [{
            "title": str(item.get("resource_title") or f"{item['skill']} 入门资料"),
            "provider": str(item.get("resource_provider") or "官方文档"),
            "type": str(item.get("resource_type") or "document"),
        }]
        # Courses are selected from the platform catalogue (RAG candidates),
        # never invented by the model. Keep this as a separate field so the
        # client can distinguish factual recommendations from AI advice.
        recommended_courses = []
        if item.get("resource_id") and resources[0]["type"] != "unavailable":
            recommended_courses.append({
                "course_id": str(item["resource_id"]),
                "title": resources[0]["title"],
                "provider": resources[0]["provider"],
                "type": resources[0]["type"],
                "reason": f"覆盖 {item['skill']}，且符合当前学习约束。",
            })
        stages = []
        for index, stage in enumerate(raw_stages):
            if not isinstance(stage, dict):
                raise PathServiceError("LLM 返回的阶段结构无效，请重新生成。", 502903, 502)
            title = stage.get("title")
            practice_task = stage.get("practice_task")
            raw_hours = stage.get("hours")
            hours: int | None = None
            if isinstance(raw_hours, int) and not isinstance(raw_hours, bool):
                hours = raw_hours
            elif isinstance(raw_hours, float) and raw_hours.is_integer():
                hours = int(raw_hours)
            elif isinstance(raw_hours, str) and raw_hours.strip().isdigit():
                hours = int(raw_hours.strip())
            if not isinstance(title, str) or not title.strip() or not isinstance(practice_task, str) or not practice_task.strip() or hours is None or hours <= 0:
                raise PathServiceError("LLM 返回的阶段内容不完整，请重新生成。", 502903, 502)
            stages.append({
                "title": title.strip(),
                "duration": f"第 {index + 1} 阶段 · {hours} 小时",
                "hours": hours,
                "learning_content": CareerPathService._required_text_list(stage.get("learning_content"), "学习内容"),
                # Resources are curated by the platform, never invented by the model.
                "resources": resources,
                "practice_task": practice_task.strip(),
                "stage_deliverables": CareerPathService._required_text_list(stage.get("stage_deliverables"), "阶段成果"),
                "acceptance_criteria": CareerPathService._required_text_list(stage.get("acceptance_criteria"), "验收标准"),
            })
        # The model is poor at exact integer bookkeeping. Keep the semantic
        # content, but make the server authoritative for the total budget.
        total_stage_hours = sum(stage["hours"] for stage in stages)
        if total_stage_hours != expected_hours:
            delta = expected_hours - total_stage_hours
            if delta > 0:
                stages[-1]["hours"] += delta
            else:
                remaining = -delta
                for stage in sorted(stages, key=lambda value: value["hours"], reverse=True):
                    reducible = max(0, stage["hours"] - 1)
                    reduction = min(reducible, remaining)
                    stage["hours"] -= reduction
                    remaining -= reduction
                    if remaining == 0:
                        break
                if remaining:
                    raise PathServiceError("LLM 返回的学习时长无法适配计划预算，请重新生成。", 502903, 502)
            for index, stage in enumerate(stages):
                stage["duration"] = f"第 {index + 1} 阶段 · {stage['hours']} 小时"
        return {
            "skill": str(item["skill"]),
            "skill_id": str(item["skill_id"]),
            "provider": settings.llm_provider,
            "model": settings.generation_model,
            "total_hours": expected_hours,
            "learning_goal": goal.strip(),
            "stages": stages,
            "recommended_courses": recommended_courses,
            "final_deliverables": CareerPathService._required_text_list(final_deliverables, "最终成果"),
            "disclaimer": "由 AI 根据当前岗位要求和学习约束生成；请结合个人基础执行。",
        }

    @staticmethod
    def _guide_metadata(guide: dict, *, elapsed_ms: int) -> dict:
        return {**guide, "generation_duration_ms": elapsed_ms}

    async def learning_guide(self, plan: PathPlan, request: dict) -> dict:
        started_at = perf_counter()
        simulations = plan.payload.get("simulations", [])
        item = next((
            value for value in simulations
            if (request.get("skill_id") and value.get("skill_id") == request["skill_id"]) or value.get("skill") == request.get("skill")
        ), None)
        if item is None:
            assessment = next((value for value in plan.payload.get("skill_assessments", [])
                               if value.get("category") in {"insufficient_evidence", "partial"}
                               and value.get("name") == request.get("skill")), None)
            if assessment:
                item = {"skill": assessment["name"], "skill_id": assessment.get("skill_id") or assessment["name"],
                        "category": assessment["category"], "estimated_hours": max(3, min(12, plan.hours_per_week))}
        if not isinstance(item, dict):
            raise PathServiceError("Skill is not part of this plan", 404305, 404)

        # Learning guides are deterministic for a plan/skill pair. Persist the
        # normalized result on the plan so reopening the dialog is immediate
        # and does not spend another model request.
        cache_key = str(item.get("skill_id"))
        cached_guides = plan.payload.get("learning_guides", {})
        if isinstance(cached_guides, dict):
            cached = cached_guides.get(cache_key)
            if isinstance(cached, dict) and cached.get("provider") == settings.llm_provider and cached.get("model") == settings.generation_model:
                return cached

        matching_step = next((
            value for value in plan.payload.get("steps", [])
            if isinstance(value, dict) and value.get("skill_id") == item.get("skill_id")
        ), {})
        source = {**item, **matching_step, "accept_projects": plan.preferences.get("accept_projects", True)}
        client = build_spark_client(
            settings,
            # Retry transient provider/network failures once; the endpoint
            # still has a single overall timeout and never loops indefinitely.
            max_retries=1,
            timeout_seconds=settings.spark_learning_guide_timeout_seconds,
        )
        if client is None:
            raise PathServiceError("AI 学习计划服务尚未配置，请联系管理员后重试。", 503901, 503)
        system_prompt = (
            "你是职业学习规划助手。针对输入技能和岗位职责设计三个循序渐进的阶段。缺失项安排入门、实践、综合交付；部分满足项安排进阶练习和自测；证据不足项安排作品整理、可复现验证和成果展示。"
            "不评价求职者能力，也不能编造课程、认证、链接或岗位事实。必须返回严格 JSON 对象，"
            "字段为 learning_goal、stages、final_deliverables。stages 必须恰好 3 项，且每项必须含 "
            "title、hours、learning_content、practice_task、stage_deliverables、acceptance_criteria。"
            "hours 必须为正整数且三项之和等于输入 estimated_hours。learning_content、stage_deliverables、"
            "acceptance_criteria 都必须是字符串数组。不要输出 resources，平台会统一提供可信学习资料。"
            "必须遵守 accept_projects：为 false 时不得要求产出项目仓库，而应安排可复现练习和验证记录。"
            "为保证可用性，每个数组最多 2 项、每项不超过 32 个汉字，final_deliverables 最多 3 项。"
        )
        user_prompt = json.dumps({
            "job_name": plan.payload.get("job_name"),
            "skill": source.get("skill"),
            "diagnosis": source.get("category", "missing"),
            "role_responsibilities": plan.payload.get("role_responsibilities", [])[:8],
            "estimated_hours": source.get("estimated_hours"),
            "difficulty": source.get("difficulty"),
            "resource_hint": source.get("resource_title"),
            "project_hint": source.get("project"),
            "prerequisites": source.get("dependencies", []),
            "plan_goal": plan.preferences.get("plan_goal", "close_gap"),
            "start_date": plan.preferences.get("start_date"),
            "plan_weeks": plan.plan_weeks,
            "hours_per_week": plan.hours_per_week,
            "course_type_preference": plan.preferences.get("course_type_preference"),
            "cost_preference": plan.preferences.get("cost_preference"),
            "accept_projects": plan.preferences.get("accept_projects"),
        }, ensure_ascii=False)
        try:
            generated = await asyncio.wait_for(
                client.generate_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    max_tokens=settings.spark_learning_guide_max_tokens,
                ),
                timeout=settings.spark_learning_guide_timeout_seconds,
            )
        except asyncio.TimeoutError as error:
            raise PathServiceError("AI 学习计划生成超时，请重新生成。", 504901, 504) from error
        except (SparkApiError, SparkConfigurationError, OSError) as error:
            raise PathServiceError("AI 学习计划生成失败，请重新生成。", 502902, 502) from error
        finally:
            close = getattr(client, "aclose", None)
            if close is not None:
                await close()
        guide = self._guide_metadata(
            self._normalize_learning_guide(source, generated),
            elapsed_ms=round((perf_counter() - started_at) * 1000),
        )
        self._cache_learning_guide(plan, cache_key, guide)
        return guide

    def _cache_learning_guide(self, plan: PathPlan, key: str, guide: dict) -> None:
        guides = plan.payload.get("learning_guides", {})
        if not isinstance(guides, dict):
            guides = {}
        plan.payload = {
            **plan.payload,
            "learning_guides": {**guides, key: guide},
        }
        self.session.commit()

    @staticmethod
    def _beam_select(actions: list[Action], budget: int, preference: str) -> list[Action]:
        states: list[tuple[tuple[Action, ...], int, float]] = [(tuple(), 0, 0.0)]
        difficulty_limit = 2 if preference in {"easy", "low"} else 5
        for action in sorted(actions, key=lambda item: item.gain / max(item.hours, 1), reverse=True):
            expanded = list(states)
            for selected, hours, objective in states:
                if action in selected or action.difficulty > difficulty_limit:
                    continue
                next_hours = hours + action.hours
                if next_hours <= budget:
                    verification_bonus = 0.15 * action.gain
                    expanded.append((selected + (action,), next_hours, objective + action.gain + verification_bonus))
            states = sorted(expanded, key=lambda state: (state[2], -state[1]), reverse=True)[:20]
        return list(states[0][0])

    def _adjacent_roles(self, profile: ResumeProfile, exclude_job_id: str) -> list[dict]:
        roles = []
        for job in self.session.scalars(select(Job).where(Job.id != exclude_job_id, Job.active.is_(True))).all():
            _, version = self.engine.resolve_job_version(job.id)
            result = self.engine.evaluate(profile, job, version)
            missing = [item["name"] for item in result["missing_skills"] if item["requirement"] == "required"][:3]
            roles.append({
                "id": job.id, "name": job.name,
                "distance": round(1 - result["score"] / 100, 2),
                "match_score": round(result["score"]),
                "missing_core_skills": missing,
                "migration_reason": "复用当前已确认技能，优先补齐：" + ("、".join(missing) if missing else "无高优先级缺口"),
            })
        return sorted(roles, key=lambda item: item["distance"])[:5]

    def _build_payload(self, request: dict) -> dict:
        return self.plan_for_profile(self._profile(request["resume_id"]), request)

    def plan_for_profile(self, profile: ResumeProfile, request: dict, *, organization_review: bool = False) -> dict:
        """Calculate a plan for an already authorized profile without saving personal history."""
        job, version = self.engine.resolve_job_version(request["job_id"], request.get("job_version_id"))
        current = self.engine.evaluate(profile, job, version)
        actions = self._actions(profile, job, version, current, request)
        budget = request["plan_weeks"] * request["hours_per_week"]
        selected = self._beam_select(actions, budget, request.get("difficulty_preference", "balanced"))
        selected_ids = {action.skill_id for action in selected}
        projected = self._projected_result(profile, job, version, selected_ids)
        selected_order = {action.skill_id: index for index, action in enumerate(selected)}
        ordered_actions = sorted(
            actions,
            key=lambda action: (
                selected_order.get(action.skill_id, len(selected_order)),
                -(action.gain / max(action.hours, 1)),
            ),
        )
        steps, elapsed_hours = [], 0
        raw_start_date = request.get("start_date")
        plan_start = date.fromisoformat(raw_start_date) if raw_start_date else date.today()
        for index, action in enumerate(selected, start=1):
            start_week = elapsed_hours // request["hours_per_week"] + 1
            elapsed_hours += action.hours
            end_week = min(request["plan_weeks"], max(start_week, (elapsed_hours - 1) // request["hours_per_week"] + 1))
            prereq_names = [
                skill.name for skill in self.session.scalars(
                    select(SkillCatalog).where(SkillCatalog.id.in_(action.prerequisites))
                ).all()
            ] if action.prerequisites else []
            week_start = plan_start + timedelta(days=(start_week - 1) * 7)
            week_end = plan_start + timedelta(days=end_week * 7 - 1)
            steps.append({
                "id": f"step_{index:02d}", "week": f"第 {start_week}-{end_week} 周 · {week_start:%m/%d}-{week_end:%m/%d}",
                "stage": index, "goal": f"掌握 {action.name} 并形成项目证据",
                "skill_id": action.skill_id, "skills": [action.name],
                "project": action.project, "impact": action.gain,
                "dependencies": prereq_names, "estimated_hours": action.hours,
                "difficulty": action.difficulty,
                "resource_title": action.resource_title,
                "resource_provider": action.resource_provider,
                "resource_type": action.resource_type,
                "resource_id": action.resource_id,
            })
        predictions = {}
        for weeks in (4, 8, 12):
            subset = self._beam_select(actions, weeks * request["hours_per_week"], request.get("difficulty_preference", "balanced"))
            predictions[str(weeks)] = self._projected_result(profile, job, version, {item.skill_id for item in subset})["score"]
        simulations = [{
            "skill": action.name, "skill_id": action.skill_id,
            "before_score": current["score"], "after_score": round(current["score"] + action.gain, 1),
            "delta": action.gain, "covered_roles": 1,
            "time_cost": f"{max(1, round(action.hours / request['hours_per_week']))} 周",
            "difficulty": {1: "低", 2: "低", 3: "中", 4: "高", 5: "高"}[action.difficulty],
            "estimated_hours": action.hours,
        } for action in ordered_actions]
        diagnostics = {
            "critical_gaps": current["critical_gaps"],
            "evidence": {row["skill_id"]: row["evidence"] for row in current["assessments"]},
        } if organization_review else {}
        return {
            **diagnostics,
            "resume_id": request["resume_id"], "job_id": job.id, "job_name": job.name,
            "job_version_id": version.id, "plan_weeks": request["plan_weeks"],
            "hours_per_week": request["hours_per_week"], "budget_hours": budget,
            "current_score": current["score"], "projected_score": projected["score"],
            "predictions": predictions, "steps": steps, "simulations": simulations,
            "role_responsibilities": [item for item in version.responsibilities or [] if isinstance(item, str)],
            "skill_assessments": [
                {"name": item["name"], "category": item["category"], "skill_id": item["skill_id"]}
                for item in current["assessments"]
            ],
            "adjacent_jobs": [] if organization_review else self._adjacent_roles(profile, job.id),
            "risks": [
                "学习结果为预测画像，完成项目并确认后才写入正式人才画像"
                if request.get("accept_projects", True)
                else "学习结果为预测画像，完成练习并补充验证记录后才写入正式人才画像"
            ],
            "algorithm_version": "dag-beam-1.0",
            "plan_goal": request.get("plan_goal", "close_gap"),
            "start_date": raw_start_date or plan_start.isoformat(),
        }

    def create(self, request: dict) -> PathPlan:
        payload = self._build_payload(request)
        self.session.execute(update(PathPlan).where(PathPlan.owner_id == self.owner_id).values(active=False))
        plan_id = f"plan_{uuid4().hex}"
        payload["plan_id"] = plan_id
        plan = PathPlan(
            id=plan_id, owner_id=self.owner_id, resume_id=request["resume_id"],
            job_id=request["job_id"], plan_weeks=request["plan_weeks"],
            hours_per_week=request["hours_per_week"],
            preferences={key: request.get(key) for key in (
            "difficulty_preference", "course_type_preference", "cost_preference", "industry", "accept_projects", "plan_goal", "start_date"
            )}, payload=payload, active=True,
        )
        self.session.add(plan)
        self.session.commit()
        self.session.refresh(plan)
        return plan

    def get(self, plan_id: str) -> PathPlan:
        plan = self.session.scalar(select(PathPlan).where(
            PathPlan.id == plan_id,
            PathPlan.owner_id == self.owner_id,
        ))
        if plan is None:
            raise PathServiceError("Path plan not found", 404301, 404)
        return plan

    def active(self) -> PathPlan:
        plan = self.session.scalar(
            select(PathPlan).where(PathPlan.owner_id == self.owner_id, PathPlan.active.is_(True))
            .order_by(PathPlan.created_at.desc())
        )
        if plan is None:
            raise PathServiceError("Active path plan not found", 404302, 404)
        return plan

    def simulate(self, plan: PathPlan, request: dict) -> dict:
        simulations = plan.payload.get("simulations", [])
        target = next((item for item in simulations if item["skill_id"] == request.get("skill_id") or item["skill"] == request.get("skill")), None)
        if target is None:
            raise PathServiceError("Skill is not part of this plan's gap set", 404303, 404)
        simulation = PathSimulation(
            id=f"simulation_{uuid4().hex}", plan_id=plan.id,
            skill_id=target["skill_id"], payload=target,
        )
        self.session.add(simulation)
        self.session.commit()
        return target

    def recalculate(self, plan: PathPlan, changes: dict) -> PathPlan:
        request = {
            "resume_id": plan.resume_id, "job_id": plan.job_id,
            "job_version_id": plan.payload.get("job_version_id"),
            "plan_weeks": changes.get("plan_weeks") or plan.plan_weeks,
            "hours_per_week": changes.get("hours_per_week") or plan.hours_per_week,
            **plan.preferences,
        }
        request.update({key: value for key, value in changes.items() if value is not None})
        plan.plan_weeks, plan.hours_per_week = request["plan_weeks"], request["hours_per_week"]
        plan.preferences = {key: request.get(key) for key in plan.preferences}
        plan.payload = {**self._build_payload(request), "plan_id": plan.id}
        self.session.commit()
        self.session.refresh(plan)
        return plan
