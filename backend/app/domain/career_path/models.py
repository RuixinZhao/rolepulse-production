from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.talent_profile.profile import utc_now


class SkillRelation(Base):
    __tablename__ = "skill_relations"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    source_skill_id: Mapped[str] = mapped_column(ForeignKey("skill_catalog.id"), index=True)
    target_skill_id: Mapped[str] = mapped_column(ForeignKey("skill_catalog.id"), index=True)
    relation_type: Mapped[str] = mapped_column(String(32), default="prerequisite")
    weight: Mapped[float] = mapped_column(default=1.0)


class LearningResource(Base):
    __tablename__ = "learning_resources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    skill_id: Mapped[str] = mapped_column(ForeignKey("skill_catalog.id"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    provider: Mapped[str] = mapped_column(String(128), default="官方文档")
    resource_type: Mapped[str] = mapped_column(String(32), default="course")
    url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    estimated_hours: Mapped[int] = mapped_column(default=20)
    cost_level: Mapped[str] = mapped_column(String(16), default="free")
    difficulty: Mapped[str] = mapped_column(String(16), default="medium")
    project_template: Mapped[str] = mapped_column(String(1024), default="完成可验证的技能实践项目")
    # RAG metadata. Defaults keep existing seed files and deployments valid.
    description: Mapped[str] = mapped_column(String(2000), default="")
    covered_skill_ids: Mapped[list] = mapped_column(JSON, default=list)
    prerequisite_skill_ids: Mapped[list] = mapped_column(JSON, default=list)
    quality_score: Mapped[float] = mapped_column(default=0.5)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PathPlan(Base):
    __tablename__ = "path_plans"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    resume_id: Mapped[str] = mapped_column(ForeignKey("resumes.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("talent_jobs.id"), index=True)
    plan_weeks: Mapped[int]
    hours_per_week: Mapped[int]
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    payload: Mapped[dict] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    algorithm_version: Mapped[str] = mapped_column(String(32), default="dag-beam-1.0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class PathSimulation(Base):
    __tablename__ = "path_simulations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("path_plans.id", ondelete="CASCADE"), index=True)
    skill_id: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
