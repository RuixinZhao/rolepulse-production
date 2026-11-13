from datetime import datetime, timezone
from sqlalchemy import DateTime, Float, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


def utc_now():
    return datetime.now(timezone.utc)


class EvolutionReviewCandidate(Base):
    """Durable, deduplicated evolution decision and immutable source snapshot."""
    __tablename__ = "evolution_review_candidate"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    role_id: Mapped[str] = mapped_column(String(128), index=True)
    role_name: Mapped[str] = mapped_column(String(255))
    skill_name: Mapped[str] = mapped_column(String(255))
    confidence: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    source_run_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    reasons: Mapped[list] = mapped_column(JSON)
    reviewer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewer_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    graph_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
