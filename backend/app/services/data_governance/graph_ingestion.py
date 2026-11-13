"""Map raw crawler output to an evidence-first knowledge graph."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Protocol
import unicodedata

from pydantic import BaseModel

from app.domain.job_posting_graph import (
    GraphWriteResult,
    JobPostingGraphBatch,
    PreparedJobPosting,
)
from app.schemas.data_governance.job_posting import ScrapedJobPosting


class JobPostingGraphRepository(Protocol):
    """Persistence boundary used by the crawler integration."""

    def store_batch(self, batch: JobPostingGraphBatch) -> GraphWriteResult: ...


def _normalize_identity(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _entity_id(prefix: str, normalized_value: str) -> str:
    return f"{prefix}_{_digest(normalized_value)}"


def _relation_id(relation_type: str, source_id: str, target_id: str) -> str:
    relation_key = "\0".join((relation_type, source_id, target_id))
    return f"rel_{_digest(relation_key)}"


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.utcoffset() is None:
        raise ValueError("observed_at must include a timezone")
    return value.astimezone(timezone.utc)


def _canonical_publish_date(value: datetime) -> str:
    if value.utcoffset() is None:
        return value.isoformat()
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _payloads(
    record: ScrapedJobPosting,
) -> tuple[dict[str, Any], str, str]:
    crawler_payload = record.model_dump(mode="json")
    canonical_payload = dict(crawler_payload)
    if record.publish_date is not None:
        canonical_payload["publish_date"] = _canonical_publish_date(
            record.publish_date
        )
    serialized_crawler_payload = json.dumps(
        crawler_payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    serialized_canonical_payload = json.dumps(
        canonical_payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return (
        canonical_payload,
        serialized_canonical_payload,
        serialized_crawler_payload,
    )


def _prepare_record(record: ScrapedJobPosting) -> PreparedJobPosting:
    payload, serialized_payload, serialized_crawler_payload = _payloads(record)
    normalized_source_value = (
        _normalize_identity(record.source) if record.source is not None else ""
    )
    normalized_source = normalized_source_value or None
    normalized_jd_id = _normalize_identity(record.jd_id)
    normalized_url = (
        unicodedata.normalize("NFKC", record.url).strip() if record.url else ""
    )
    if normalized_jd_id:
        posting_identity = "\0".join(
            ("jd_id", normalized_source or "", normalized_jd_id)
        )
    elif normalized_url:
        posting_identity = "\0".join(
            ("url", normalized_source or "", normalized_url)
        )
    else:
        posting_identity = "\0".join(("payload", serialized_payload))
    posting_key = f"posting_{_digest(posting_identity)}"
    content_hash = _digest(serialized_payload)
    evidence_key = "\0".join((posting_key, content_hash))
    evidence_id = f"evidence_{_digest(evidence_key)}"

    normalized_title = _normalize_identity(record.title)
    normalized_company = _normalize_identity(record.company)
    job_id = _entity_id("job", normalized_title) if normalized_title else None
    company_id = (
        _entity_id("company", normalized_company) if normalized_company else None
    )
    source_id = (
        _entity_id("source", normalized_source) if normalized_source is not None else None
    )

    evidence_properties = {
        "record_type": "job_posting",
        "posting_key": posting_key,
        "content_hash": content_hash,
        "jd_id": record.jd_id,
        "title": record.title,
        "company": record.company,
        "description": record.description,
        "payload_json": serialized_payload,
    }
    for key in ("source", "city", "salary", "publish_date", "raw_text", "url"):
        value = payload.get(key)
        if value is not None:
            evidence_properties[key] = value
    if record.publish_date is not None:
        if record.publish_date.utcoffset() is None:
            evidence_properties["publish_date_local"] = record.publish_date
        else:
            evidence_properties["publish_date_utc"] = (
                record.publish_date.astimezone(timezone.utc)
            )

    return PreparedJobPosting(
        evidence_id=evidence_id,
        evidence_properties=evidence_properties,
        job_id=job_id,
        job_name=record.title if job_id else None,
        normalized_title=normalized_title or None,
        company_id=company_id,
        company_name=record.company if company_id else None,
        normalized_company=normalized_company or None,
        source_id=source_id,
        source_name=record.source,
        normalized_source=normalized_source,
        proved_by_id=(
            _relation_id("PROVED_BY", job_id, evidence_id) if job_id else None
        ),
        posted_id=(
            _relation_id("POSTED", company_id, evidence_id) if company_id else None
        ),
        from_source_id=(
            _relation_id("FROM_SOURCE", evidence_id, source_id) if source_id else None
        ),
        crawler_payloads_json=(serialized_crawler_payload,),
    )


def build_job_posting_graph_batch(
    records: Iterable[ScrapedJobPosting | Mapping[str, Any] | BaseModel],
    *,
    batch_id: str,
    observed_at: datetime | None = None,
    crawler_version: str | None = None,
) -> JobPostingGraphBatch:
    """Build deterministic graph rows without performing NLP or skill inference."""

    validated = []
    for item in records:
        if isinstance(item, ScrapedJobPosting):
            validated.append(item)
        elif isinstance(item, BaseModel):
            validated.append(ScrapedJobPosting.model_validate(item.model_dump()))
        else:
            validated.append(ScrapedJobPosting.model_validate(item))
    if not validated:
        raise ValueError("at least one scraped job posting is required")

    prepared = [_prepare_record(record) for record in validated]
    occurrences = Counter(row.evidence_id for row in prepared)
    crawler_payloads: dict[str, list[str]] = {}
    unique_rows: dict[str, PreparedJobPosting] = {}
    for row in prepared:
        unique_rows.setdefault(row.evidence_id, row)
        crawler_payloads.setdefault(row.evidence_id, []).extend(
            row.crawler_payloads_json
        )
    unique_rows = {
        evidence_id: replace(
            row,
            occurrence_count=occurrences[evidence_id],
            crawler_payloads_json=tuple(sorted(crawler_payloads[evidence_id])),
        )
        for evidence_id, row in unique_rows.items()
    }
    rows = tuple(unique_rows[key] for key in sorted(unique_rows))
    input_hash = _digest(
        "\n".join(
            sorted(
                _digest(payload)
                for row in prepared
                for payload in row.crawler_payloads_json
            )
        )
    )
    if not isinstance(batch_id, str):
        raise ValueError("batch_id must be a string")
    effective_batch_id = batch_id.strip()
    if not effective_batch_id:
        raise ValueError("batch_id must not be blank")

    return JobPostingGraphBatch(
        batch_id=effective_batch_id,
        input_hash=input_hash,
        observed_at=_as_utc(observed_at),
        crawler_version=crawler_version.strip() if crawler_version else None,
        record_count=len(validated),
        rows=rows,
    )


class KnowledgeGraphIngestionService:
    """Application service called after crawlers return ``List[JobPosting]``."""

    def __init__(self, repository: JobPostingGraphRepository) -> None:
        self._repository = repository

    def ingest(
        self,
        records: Iterable[ScrapedJobPosting | Mapping[str, Any] | BaseModel],
        *,
        batch_id: str,
        observed_at: datetime | None = None,
        crawler_version: str | None = None,
    ) -> GraphWriteResult:
        batch = build_job_posting_graph_batch(
            records,
            batch_id=batch_id,
            observed_at=observed_at,
            crawler_version=crawler_version,
        )
        return self._repository.store_batch(batch)
