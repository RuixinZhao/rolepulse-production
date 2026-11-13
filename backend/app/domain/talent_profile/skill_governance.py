from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SkillSyncBatch(Base):
    __tablename__ = "skill_sync_batches"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_task_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="running", index=True)
    observed_count: Mapped[int] = mapped_column(Integer, default=0)
    matched_count: Mapped[int] = mapped_column(Integer, default=0)
    candidate_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SkillCandidate(Base):
    __tablename__ = "skill_candidates"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    normalized_key: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    proposed_name: Mapped[str] = mapped_column(String(255))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    proposed_category: Mapped[str] = mapped_column(String(64), default="domain")
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    matched_skill_id: Mapped[str | None] = mapped_column(
        ForeignKey("skill_catalog.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    observation_count: Mapped[int] = mapped_column(Integer, default=0)
    independent_company_count: Mapped[int] = mapped_column(Integer, default=0)
    independent_source_count: Mapped[int] = mapped_column(Integer, default=0)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SkillObservation(Base):
    __tablename__ = "skill_observations"
    __table_args__ = (
        UniqueConstraint("candidate_id", "source_ref", "raw_term", name="uq_skill_observation"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    candidate_id: Mapped[str] = mapped_column(
        ForeignKey("skill_candidates.id", ondelete="CASCADE"), index=True
    )
    source_task_id: Mapped[str] = mapped_column(String(64), index=True)
    raw_term: Mapped[str] = mapped_column(String(255))
    source_ref: Mapped[str] = mapped_column(String(512))
    source_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    company: Mapped[str | None] = mapped_column(String(255), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

