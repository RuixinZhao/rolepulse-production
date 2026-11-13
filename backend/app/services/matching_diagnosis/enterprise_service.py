from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.matching_diagnosis.models import (
    CapabilityModel,
    JdAnalysis,
    Job,
    TalentReport,
)
from app.domain.talent_profile.profile import ResumeProfile, SkillCatalog
from app.domain.talent_profile.resume import Resume
from app.services.matching_diagnosis.matching_service import MatchEngine, MatchServiceError


class EnterpriseService:
    def __init__(self, session: Session, owner_id: str = "demo_enterprise") -> None:
        self.session = session
        self.owner_id = owner_id
        self.engine = MatchEngine(session)

    def analyze_jd(self, payload: dict) -> dict:
        text = payload["text"]
        normalized = text.lower()
        skills = list(self.session.scalars(select(SkillCatalog)).all())
        detected = [skill for skill in skills if any(
            term.lower() in normalized for term in [skill.name, *(skill.aliases or [])]
        )]
        required, optional = [], []
        for skill in detected:
            position = normalized.find(skill.name.lower())
            context = normalized[max(0, position - 30): position + len(skill.name) + 30]
            target = required if any(word in context for word in ("必须", "必备", "精通", "required")) else optional
            target.append(skill.name)
        role_name = payload.get("role_name") or next(
            (job.name for job in self.session.scalars(select(Job)).all() if job.name in text),
            "待标准化岗位",
        )
        analysis_id = f"jd_analysis_{uuid4().hex}"
        result = {
            "id": analysis_id, "role_name": role_name, "normalized_title": role_name,
            "industry": payload.get("industry") or "待确认",
            "required_skills": required,
            "optional_skills": [name for name in optional if name not in required],
            "responsibilities": [line.strip() for line in text.splitlines() if len(line.strip()) >= 8][:6],
            "standardization_score": round(min(0.95, 0.55 + len(detected) * 0.04), 2),
            "duplicate_risk": 0.0,
            "evidence_gate_status": "passed" if detected else "needs_evidence",
            "source_type": "system_inference",
        }
        self.session.add(JdAnalysis(id=analysis_id, owner_id=self.owner_id, payload=result))
        self.session.commit()
        return result

    def candidate_ranking(self, job_id: str) -> list[dict]:
        job, version = self.engine.resolve_job_version(job_id)
        profiles = list(self.session.scalars(
            select(ResumeProfile)
            .join(Resume, Resume.id == ResumeProfile.resume_id)
            .where(
                ResumeProfile.confirmed.is_(True),
                Resume.talent_pool_visible.is_(True),
            )
        ))
        ranking = []
        for profile in profiles:
            result = self.engine.evaluate(profile, job, version)
            basic = profile.basic_info or {}
            ranking.append({
                "id": profile.id,
                "resume_id": profile.resume_id,
                "name": basic.get("name", "匿名候选人"),
                "current_title": basic.get("title", "待确认"),
                "match_score": result["score"],
                "required_coverage": result["dimensions"]["required_skill_coverage"],
                "evidence_strength": result["dimensions"]["project_evidence"],
                "critical_gaps": result["critical_gaps"],
                "transferable_skills": [item["name"] for item in result["transferable_skills"]],
                "privacy_status": "本人已授权人才库",
            })
        return sorted(ranking, key=lambda item: item["match_score"], reverse=True)

    def get_capability_model(self, identifier: str) -> CapabilityModel:
        model = self.session.get(CapabilityModel, identifier)
        if model is None:
            model = self.session.scalar(select(CapabilityModel).where(CapabilityModel.role_id == identifier))
        if model is None:
            raise MatchServiceError("Capability model not found", 404204, 404)
        return model

    def update_capability_model(self, model_id: str, payload: dict) -> CapabilityModel:
        model = self.get_capability_model(model_id)
        current = dict(model.payload)
        current.update({key: value for key, value in payload.items() if value is not None})
        current["status"] = "草稿"
        model.payload, model.status = current, "draft"
        self.session.commit()
        self.session.refresh(model)
        return model

    def submit_review(self, model_id: str) -> CapabilityModel:
        model = self.get_capability_model(model_id)
        model.status = "pending_review"
        model.payload = {**model.payload, "status": "待专家审核"}
        self.session.commit()
        self.session.refresh(model)
        return model

    def create_report(self, payload: dict) -> TalentReport:
        job_id = payload.get("job_id") or "role_001"
        ranking = self.candidate_ranking(job_id)
        report_id = f"report_{uuid4().hex}"
        report_payload = {
            "report_id": report_id, "job_id": job_id,
            "candidate_count": len(ranking), "ranking": ranking,
            "summary": {
                "average_match_score": round(sum(row["match_score"] for row in ranking) / len(ranking), 1) if ranking else 0,
                "high_potential_count": sum(row["match_score"] >= 75 for row in ranking),
            },
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "format": "json",
        }
        report = TalentReport(id=report_id, owner_id=self.owner_id, payload=report_payload)
        self.session.add(report)
        self.session.commit()
        self.session.refresh(report)
        return report

    def get_report(self, report_id: str) -> TalentReport:
        report = self.session.get(TalentReport, report_id)
        if report is None or report.owner_id != self.owner_id:
            raise MatchServiceError("Talent report not found", 404205, 404)
        return report
