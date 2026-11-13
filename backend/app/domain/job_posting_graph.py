"""Domain objects for idempotent crawler-to-graph persistence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


class BatchConflictError(RuntimeError):
    """Raised when a batch id is reused for different crawler input."""


@dataclass(frozen=True)
class PreparedJobPosting:
    """A crawler record mapped to fixed, safe graph entities and relations."""

    evidence_id: str
    evidence_properties: dict[str, Any]
    job_id: str | None
    job_name: str | None
    normalized_title: str | None
    company_id: str | None
    company_name: str | None
    normalized_company: str | None
    source_id: str | None
    source_name: str | None
    normalized_source: str | None
    proved_by_id: str | None
    posted_id: str | None
    from_source_id: str | None
    crawler_payloads_json: tuple[str, ...]
    occurrence_count: int = 1

    def evidence_row(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "evidence_properties": self.evidence_properties,
        }

    def job_row(self) -> dict[str, Any] | None:
        if (
            not self.job_id
            or self.job_name is None
            or not self.normalized_title
            or not self.proved_by_id
        ):
            return None
        return {
            "evidence_id": self.evidence_id,
            "job": {
                "id": self.job_id,
                "name": self.job_name,
                "normalized_name": self.normalized_title,
            },
            "proved_by_id": self.proved_by_id,
        }

    def company_row(self) -> dict[str, Any] | None:
        if (
            not self.company_id
            or self.company_name is None
            or not self.normalized_company
            or not self.posted_id
        ):
            return None
        return {
            "evidence_id": self.evidence_id,
            "company": {
                "id": self.company_id,
                "name": self.company_name,
                "normalized_name": self.normalized_company,
            },
            "posted_id": self.posted_id,
        }

    def source_row(self) -> dict[str, Any] | None:
        if not self.source_id or not self.source_name or not self.normalized_source:
            return None
        return {
            "evidence_id": self.evidence_id,
            "source": {
                "id": self.source_id,
                "name": self.source_name,
                "normalized_name": self.normalized_source,
            },
            "from_source_id": self.from_source_id,
        }


@dataclass(frozen=True)
class JobPostingGraphBatch:
    """All graph rows written atomically for one crawler observation batch."""

    batch_id: str
    input_hash: str
    observed_at: datetime
    crawler_version: str | None
    record_count: int
    rows: tuple[PreparedJobPosting, ...]

    @property
    def evidence_count(self) -> int:
        return len(self.rows)

    @property
    def job_count(self) -> int:
        return len({row.job_id for row in self.rows if row.job_id})

    @property
    def company_count(self) -> int:
        return len({row.company_id for row in self.rows if row.company_id})

    @property
    def source_count(self) -> int:
        return len({row.source_id for row in self.rows if row.source_id})


@dataclass(frozen=True)
class GraphWriteResult:
    """Summary of a committed graph upsert."""

    batch_id: str
    input_hash: str
    record_count: int
    evidence_count: int
    job_count: int
    company_count: int
    source_count: int
    committed_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "input_hash": self.input_hash,
            "record_count": self.record_count,
            "evidence_count": self.evidence_count,
            "job_count": self.job_count,
            "company_count": self.company_count,
            "source_count": self.source_count,
            "committed_at": self.committed_at.isoformat(),
        }
