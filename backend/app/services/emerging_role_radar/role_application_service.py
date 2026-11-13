from __future__ import annotations

import hashlib
import json
from datetime import date
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.domain.auth.models import AuthUser
from app.domain.emerging_role_radar.models import RoleApplication, RoleApplicationEvent, utc_now
from app.repositories.data_governance.file_knowledge_graph import (
    FileKnowledgeGraphRepository,
)
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.schemas.emerging_role_radar.role_application import RoleApplicationCreate
from app.services.auth import ROLE_ADMIN, ROLE_EXPERT, ROLE_HR, AuthError
from app.services.emerging_role_radar.application_source_snapshot import capture_radar_source


def _json_list(value: str) -> list[str]:
    parsed = json.loads(value)
    return [str(item) for item in parsed]


def _stable_suffix(value: str, length: int = 10) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value.strip() for value in values if value.strip()))


def serialize_role_application(item: RoleApplication) -> dict[str, object]:
    return {
        "id": item.id,
        "role_name": item.role_name,
        "applicant_company": item.applicant_company,
        "applicant_name": item.applicant_name,
        "industry": item.industry,
        "scenario": item.scenario,
        "reason": item.reason,
        "responsibilities": _json_list(item.responsibilities_json),
        "tech_stacks": _json_list(item.tech_stacks_json),
        "skill_points": _json_list(item.skill_points_json),
        "evidence_summary": item.evidence_summary,
        "evidence_count": item.evidence_count,
        "source_candidate_id": item.source_candidate_id,
        "source_snapshot": json.loads(item.source_snapshot_json) if item.source_snapshot_json else None,
        "status": item.status,
        "submitted_at": item.submitted_at.isoformat(),
        "reviewer": item.reviewer_name,
        "review_note": item.review_note,
        "graph_id": item.graph_id,
    }


class RoleApplicationService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_for_user(self, user: AuthUser) -> list[RoleApplication]:
        query = select(RoleApplication).where(RoleApplication.status != "withdrawn").order_by(RoleApplication.submitted_at.desc())
        if user.role == ROLE_HR:
            query = query.where(RoleApplication.applicant_user_id == user.id)
        elif user.role not in {ROLE_EXPERT, ROLE_ADMIN}:
            raise AuthError("当前账号没有访问岗位申请的权限", 403204, 403)
        return list(self.session.scalars(query).all())

    def get_for_user(self, application_id: str, user: AuthUser) -> RoleApplication:
        item = self.session.get(RoleApplication, application_id)
        if item is None:
            raise AuthError("岗位申请不存在", 404301, 404)
        if user.role == ROLE_HR and item.applicant_user_id != user.id:
            raise AuthError("岗位申请不存在", 404301, 404)
        if user.role not in {ROLE_HR, ROLE_EXPERT, ROLE_ADMIN}:
            raise AuthError("当前账号没有访问岗位申请的权限", 403204, 403)
        return item

    def create(self, payload: RoleApplicationCreate, user: AuthUser) -> RoleApplication:
        if user.role != ROLE_HR:
            raise AuthError("只有企业 HR 可以提交新增岗位申请", 403205, 403)
        source_snapshot = capture_radar_source(settings, payload.source_candidate_id) if payload.source_candidate_id else None
        item = RoleApplication(
            id=str(uuid4()),
            applicant_user_id=user.id,
            enterprise_id=user.enterprise_id,
            role_name=payload.role_name.strip(),
            applicant_company=payload.applicant_company.strip(),
            applicant_name=user.display_name,
            industry=payload.industry.strip(),
            scenario=payload.scenario.strip(),
            reason=payload.reason.strip(),
            responsibilities_json=json.dumps(payload.responsibilities, ensure_ascii=False),
            tech_stacks_json=json.dumps(payload.tech_stacks, ensure_ascii=False),
            skill_points_json=json.dumps(payload.skill_points, ensure_ascii=False),
            evidence_summary=payload.evidence_summary.strip(),
            evidence_count=payload.evidence_count,
            source_candidate_id=payload.source_candidate_id,
            source_snapshot_json=json.dumps(source_snapshot, ensure_ascii=False) if source_snapshot else None,
            status="submitted",
        )
        self.session.add(item)
        self.session.flush()
        self._event(item, "submitted", None, user, snapshot=True)
        self.session.commit()
        self.session.refresh(item)
        return item

    def update_and_resubmit(
        self,
        application_id: str,
        payload: RoleApplicationCreate,
        user: AuthUser,
    ) -> RoleApplication:
        if user.role != ROLE_HR:
            raise AuthError("只有企业 HR 可以修改新增岗位申请", 403205, 403)
        item = self.get_for_user(application_id, user)
        if payload.source_candidate_id is not None and payload.source_candidate_id != item.source_candidate_id:
            raise AuthError("不能更换已提交申请的来源，请重新创建申请", 409303, 409)
        prior = item.status
        values = {
            "role_name": payload.role_name.strip(), "applicant_company": payload.applicant_company.strip(),
            "applicant_name": user.display_name, "industry": payload.industry.strip(),
            "scenario": payload.scenario.strip(), "reason": payload.reason.strip(),
            "responsibilities_json": json.dumps(payload.responsibilities, ensure_ascii=False),
            "tech_stacks_json": json.dumps(payload.tech_stacks, ensure_ascii=False),
            "skill_points_json": json.dumps(payload.skill_points, ensure_ascii=False),
            "evidence_summary": payload.evidence_summary.strip(), "evidence_count": payload.evidence_count,
            "submitted_at": utc_now(), "reviewer_user_id": None, "reviewer_name": None,
            "review_note": None, "graph_id": None,
        }
        self._transition(item, {"submitted", "needs_evidence", "rejected"}, "submitted", values)
        self._event(item, "resubmitted", prior, user, snapshot=True)
        self.session.commit()
        self.session.refresh(item)
        return item

    def resubmit(self, application_id: str, user: AuthUser, note: str | None = None) -> RoleApplication:
        if user.role != ROLE_HR:
            raise AuthError("只有企业 HR 可以重新提交申请", 403205, 403)
        item = self.get_for_user(application_id, user)
        prior = item.status
        self._transition(item, {"needs_evidence", "rejected"}, "submitted", {
            "submitted_at": utc_now(), "reviewer_user_id": None, "reviewer_name": None,
            "review_note": None, "graph_id": None,
        })
        self._event(item, "resubmitted", prior, user, note, snapshot=True)
        self.session.commit()
        self.session.refresh(item)
        return item

    def delete_for_user(self, application_id: str, user: AuthUser) -> None:
        if user.role != ROLE_HR:
            raise AuthError("只有企业 HR 可以撤回自己的岗位申请", 403207, 403)
        item = self.get_for_user(application_id, user)
        prior = item.status
        self._transition(item, {"submitted", "needs_evidence", "rejected"}, "withdrawn")
        self._event(item, "withdrawn", prior, user)
        self.session.commit()

    def _transition(self, item: RoleApplication, allowed: set[str], target: str, values: dict | None = None) -> None:
        prior = item.status
        if prior not in allowed:
            raise AuthError("当前申请状态不允许此操作，请刷新后重试", 409301, 409)
        result = self.session.execute(update(RoleApplication).where(
            RoleApplication.id == item.id, RoleApplication.status == prior
        ).values(status=target, **(values or {})), execution_options={"synchronize_session": False})
        if result.rowcount != 1:
            self.session.rollback()
            raise AuthError("申请状态已变化，请刷新后重试", 409304, 409)
        self.session.expire(item)
        self.session.refresh(item)

    def _event(self, item: RoleApplication, action: str, prior: str | None, user: AuthUser,
               note: str | None = None, snapshot: bool = False) -> None:
        data = serialize_role_application(item) if snapshot else None
        if data is not None:
            data.pop("source_snapshot", None)
        self.session.add(RoleApplicationEvent(
            id=str(uuid4()), application_id=item.id, action=action, prior_status=prior,
            next_status=item.status, actor_user_id=user.id, actor_name=user.display_name,
            actor_role=user.role, note=note.strip() if note else None,
            submission_snapshot_json=json.dumps(data, ensure_ascii=False) if data is not None else None,
        ))

    def history(self, application_id: str, user: AuthUser) -> list[dict]:
        self.get_for_user(application_id, user)
        events = self.session.scalars(select(RoleApplicationEvent).where(
            RoleApplicationEvent.application_id == application_id
        ).order_by(RoleApplicationEvent.created_at, RoleApplicationEvent.id)).all()
        return [{"id": event.id, "action": event.action, "prior_status": event.prior_status,
                 "next_status": event.next_status, "actor_name": event.actor_name,
                 "actor_role": event.actor_role, "note": event.note,
                 "submission_snapshot": json.loads(event.submission_snapshot_json) if event.submission_snapshot_json else None,
                 "created_at": event.created_at.isoformat()} for event in events]

    def review(self, application_id: str, status: str, user: AuthUser, review_note: str | None) -> RoleApplication:
        if user.role not in {ROLE_EXPERT, ROLE_ADMIN}:
            raise AuthError("只有专家或系统管理员可以审核新增岗位", 403206, 403)
        item = self.get_for_user(application_id, user)
        if status not in {"needs_evidence", "approved", "rejected"}:
            raise AuthError("不支持的岗位审核状态", 400301, 400)
        try:
            self._transition(item, {"submitted"}, status, {
                "reviewer_user_id": user.id, "reviewer_name": user.display_name,
                "review_note": review_note.strip() if review_note else None,
            })
            if status == "approved":
                item.graph_id = self._create_graph_draft(item)
            self._event(item, status, "submitted", user, review_note)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        self.session.refresh(item)
        return item

    def _create_graph_draft(self, item: RoleApplication) -> str:
        repository = FileKnowledgeGraphRepository(settings.knowledge_graph_store_path)
        application_suffix = _stable_suffix(item.id)
        graph_base = f"application_{application_suffix}"
        existing = repository.latest_by_role_name(item.role_name)
        if existing is not None:
            if existing.graph_id == f"{graph_base}_v1" and existing.role.id == f"role_{graph_base}":
                return existing.graph_id
            raise AuthError(f"已存在同名岗位图谱（{existing.graph_id}），请核对并修改申请后重新提交", 409305, 409)
        role_id = f"role_{graph_base}"
        responsibility_names = _unique(_json_list(item.responsibilities_json))
        required_skill_names = _unique(_json_list(item.skill_points_json))
        optional_skill_names = [
            name for name in _unique(_json_list(item.tech_stacks_json))
            if name not in required_skill_names
        ]
        skill_specs = [
            (name, "required") for name in required_skill_names
        ] + [
            (name, "optional") for name in optional_skill_names
        ]

        responsibilities = []
        for name in responsibility_names:
            responsibilities.append({
                "id": f"resp_{_stable_suffix(name)}",
                "type": "responsibility",
                "name": name,
                "description": name,
                "evidence_ids": [],
            })

        skills = []
        requirements = []
        for name, requirement_type in skill_specs:
            skill_suffix = _stable_suffix(name)
            skill_id = f"skill_{skill_suffix}"
            skills.append({
                "id": skill_id,
                "type": "skill",
                "name": name,
                "aliases": [],
                "category": "domain",
            })
            requirements.append({
                "id": f"req_{graph_base}_{skill_suffix}",
                "role_id": role_id,
                "skill_id": skill_id,
                "required_level": 2,
                "requirement_type": requirement_type,
                "weight": 0.8 if requirement_type == "required" else 0.5,
                "evidence_ids": [],
            })

        graph = JobKnowledgeGraph.model_validate({
            "schema_version": "2.0",
            "graph_id": f"{graph_base}_v1",
            "version_meta": {
                "content_version": 1,
                "based_on": None,
                "status": "draft",
                "created_at": date.today().isoformat(),
                "effective_from": None,
                "change_summary": [],
            },
            "role": {
                "id": role_id,
                "type": "role",
                "name": item.role_name,
                "definition": item.reason,
                "experience_years_min": None,
                "experience_years_max": None,
                "education_min": None,
                "industries": [item.industry],
            },
            "responsibilities": responsibilities,
            "skills": skills,
            "requirements": requirements,
            "prerequisites": [],
            "responsibility_skills": [],
            "related_roles": [],
            # Application text and its self-reported count remain in the
            # review record. The graph schema requires numeric confidence for
            # evidence, so it cannot represent an unverified claim as evidence.
            "evidences": [],
            "emerging_metrics": None,
        })
        graph.validate_semantics().raise_for_errors()
        repository.save(graph)
        return graph.graph_id
