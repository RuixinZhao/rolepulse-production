from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RoleApplication(Base):
    __tablename__ = "role_application"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    applicant_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("auth_user.id"), index=True
    )
    enterprise_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    role_name: Mapped[str] = mapped_column(String(120))
    applicant_company: Mapped[str] = mapped_column(String(160))
    applicant_name: Mapped[str] = mapped_column(String(80))
    industry: Mapped[str] = mapped_column(String(120))
    scenario: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    responsibilities_json: Mapped[str] = mapped_column(Text)
    tech_stacks_json: Mapped[str] = mapped_column(Text)
    skill_points_json: Mapped[str] = mapped_column(Text)
    evidence_summary: Mapped[str] = mapped_column(Text)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)
    # A server-captured submission-time snapshot; null for legacy/manual requests.
    source_candidate_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="submitted", index=True)
    reviewer_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("auth_user.id"), nullable=True
    )
    reviewer_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    graph_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class RoleApplicationEvent(Base):
    __tablename__ = "role_application_event"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    application_id: Mapped[str] = mapped_column(String(36), ForeignKey("role_application.id"), index=True)
    action: Mapped[str] = mapped_column(String(24))
    prior_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    next_status: Mapped[str] = mapped_column(String(24))
    actor_user_id: Mapped[str] = mapped_column(String(36))
    actor_name: Mapped[str] = mapped_column(String(80))
    actor_role: Mapped[str] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    submission_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
