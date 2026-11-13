from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


def utc_now():
    return datetime.now(timezone.utc)


class PrototypeDefinition(Base):
    __tablename__ = "prototype_definition"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    source_candidate_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    source_snapshot: Mapped[dict] = mapped_column(JSON)
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    overrides: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class PrototypeDefinitionRevision(Base):
    __tablename__ = "prototype_definition_revision"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    prototype_id: Mapped[str] = mapped_column(String(80), ForeignKey("prototype_definition.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
