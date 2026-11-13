from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.talent_profile.profile import SkillCatalog
from app.domain.talent_profile.skill_governance import (
    SkillCandidate,
    SkillObservation,
    SkillSyncBatch,
)


def normalize_skill_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().casefold()
    return re.sub(r"[\s_\-\u00b7•/\\]+", "", normalized)


def _stable_id(prefix: str, *values: str) -> str:
    digest = hashlib.sha256("\x1f".join(values).encode("utf-8")).hexdigest()[:24]
    return f"{prefix}_{digest}"


def _text(record: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = record.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _skill_terms(record: dict[str, Any]) -> list[str]:
    value = record.get("skills") or record.get("extracted_skills") or []
    if isinstance(value, str):
        value = re.split(r"[,;，；、]", value)
    if not isinstance(value, list):
        return []
    terms: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name") or item.get("skill_name") or item.get("value")
        term = unicodedata.normalize("NFKC", str(item or "")).strip()
        if term and term not in terms:
            terms.append(term)
    return terms


def _valid_term(term: str) -> bool:
    if not term or len(term) > 100 or "\n" in term or "\r" in term:
        return False
    if len(term) == 1 and term.casefold() not in {"c", "r"}:
        return False
    return not bool(re.search(r"[。！？!?]", term))


class SkillCatalogSyncService:
    """Idempotently project governed JD skills into the operational catalogue."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def sync_records(
        self,
        *,
        source_task_id: str,
        records: Iterable[dict[str, Any]],
        dry_run: bool = False,
    ) -> dict[str, Any]:
        rows = [record for record in records if isinstance(record, dict)]
        catalog = list(self.session.scalars(select(SkillCatalog)).all())
        catalog_by_key: dict[str, SkillCatalog] = {}
        for skill in catalog:
            for term in [skill.name, *(skill.aliases or [])]:
                key = normalize_skill_key(str(term))
                if key:
                    catalog_by_key.setdefault(key, skill)

        grouped: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
        rejected_count = 0
        for record in rows:
            for term in _skill_terms(record):
                if not _valid_term(term):
                    rejected_count += 1
                    continue
                key = normalize_skill_key(term)
                if key:
                    grouped[key].append((term, record))

        preview = {
            "observed_count": sum(len(items) for items in grouped.values()),
            "unique_term_count": len(grouped),
            "matched_count": sum(key in catalog_by_key for key in grouped),
            "candidate_count": sum(key not in catalog_by_key for key in grouped),
            "published_count": sum(key not in catalog_by_key for key in grouped),
            "rejected_count": rejected_count,
        }
        if dry_run:
            return {"status": "dry_run", "idempotent": False, **preview}

        existing_batch = self.session.scalar(
            select(SkillSyncBatch).where(SkillSyncBatch.source_task_id == source_task_id)
        )
        if existing_batch is not None and existing_batch.status == "success":
            return {"status": "success", "idempotent": True, **existing_batch.details}

        now = datetime.now(timezone.utc)
        batch = existing_batch or SkillSyncBatch(
            id=_stable_id("skill_sync", source_task_id),
            source_task_id=source_task_id,
        )
        batch.status = "running"
        batch.error = None
        self.session.add(batch)
        published_count = 0

        for key, items in grouped.items():
            raw_names = list(dict.fromkeys(term for term, _ in items))
            matched = catalog_by_key.get(key)
            newly_published = matched is None
            if newly_published:
                matched = SkillCatalog(
                    id=_stable_id("catalog_skill", key),
                    name=raw_names[0],
                    aliases=raw_names[1:],
                    category="domain",
                    difficulty=2,
                    estimated_hours=20,
                    source_type="governed_jd_auto",
                    source_note=f"自动同步自治理 JD 任务 {source_task_id}",
                    version="governed-sync",
                )
                self.session.add(matched)
                self.session.flush()
                catalog_by_key[key] = matched
                published_count += 1
            candidate = self.session.scalar(
                select(SkillCandidate).where(SkillCandidate.normalized_key == key)
            )
            if candidate is None:
                candidate = SkillCandidate(
                    id=_stable_id("skill_candidate", key),
                    normalized_key=key,
                    proposed_name=matched.name if matched else raw_names[0],
                    aliases=raw_names,
                    proposed_category=matched.category if matched else "domain",
                )
                self.session.add(candidate)
                self.session.flush()
            else:
                candidate.aliases = list(dict.fromkeys([*(candidate.aliases or []), *raw_names]))
            candidate.status = "auto_published" if newly_published else "auto_matched"
            candidate.matched_skill_id = matched.id
            candidate.last_seen_at = now

            for raw_term, record in items:
                source_ref = _text(record, "source_ref", "source_record_id", "jd_id", "id", "url")
                if not source_ref:
                    source_ref = _stable_id("record", source_task_id, raw_term, str(record))
                observation_id = _stable_id("skill_obs", candidate.id, source_ref, raw_term)
                if self.session.get(SkillObservation, observation_id) is not None:
                    continue
                confidence = float(record.get("skill_confidence") or record.get("confidence") or 0.75)
                excerpt = _text(record, "normalized_text", "raw_text", "requirements")
                self.session.add(
                    SkillObservation(
                        id=observation_id,
                        candidate_id=candidate.id,
                        source_task_id=source_task_id,
                        raw_term=raw_term,
                        source_ref=source_ref[:512],
                        source_name=_text(record, "collection_source", "source", "source_name"),
                        company=_text(record, "normalized_company_name", "company_name", "company"),
                        excerpt=excerpt[:200] if excerpt else None,
                        confidence=max(0.0, min(1.0, confidence)),
                        observed_at=now,
                    )
                )

        self.session.flush()
        candidates = list(
            self.session.scalars(
                select(SkillCandidate).where(SkillCandidate.normalized_key.in_(grouped.keys()))
            ).all()
        ) if grouped else []
        for candidate in candidates:
            observations = list(
                self.session.scalars(
                    select(SkillObservation).where(SkillObservation.candidate_id == candidate.id)
                ).all()
            )
            candidate.observation_count = len(observations)
            candidate.independent_company_count = len({o.company for o in observations if o.company})
            candidate.independent_source_count = len({o.source_name for o in observations if o.source_name})
            candidate.confidence = (
                sum(o.confidence for o in observations) / len(observations) if observations else 0.0
            )

        batch.status = "success"
        batch.observed_count = preview["observed_count"]
        batch.matched_count = preview["matched_count"]
        batch.candidate_count = preview["candidate_count"]
        batch.rejected_count = preview["rejected_count"]
        preview["published_count"] = published_count
        batch.details = preview
        batch.completed_at = now
        self.session.commit()
        return {"status": "success", "idempotent": False, **preview}

    def publish_pending_candidates(self) -> dict[str, int]:
        """Promote previously collected skills after the auto-publish policy is enabled."""
        catalog_by_key: dict[str, SkillCatalog] = {}
        for skill in self.session.scalars(select(SkillCatalog)).all():
            for term in [skill.name, *(skill.aliases or [])]:
                key = normalize_skill_key(str(term))
                if key:
                    catalog_by_key.setdefault(key, skill)
        promoted = 0
        matched = 0
        candidates = list(
            self.session.scalars(
                select(SkillCandidate).where(SkillCandidate.status == "pending")
            ).all()
        )
        for candidate in candidates:
            catalog_skill = catalog_by_key.get(candidate.normalized_key)
            if catalog_skill is None:
                catalog_skill = SkillCatalog(
                    id=_stable_id("catalog_skill", candidate.normalized_key),
                    name=candidate.proposed_name,
                    aliases=list(candidate.aliases or []),
                    category=candidate.proposed_category or "domain",
                    difficulty=2,
                    estimated_hours=20,
                    source_type="governed_jd_auto",
                    source_note="由已收集治理 JD 自动回填",
                    version="governed-sync",
                )
                self.session.add(catalog_skill)
                catalog_by_key[candidate.normalized_key] = catalog_skill
                promoted += 1
                candidate.status = "auto_published"
            else:
                matched += 1
                candidate.status = "auto_matched"
            candidate.matched_skill_id = catalog_skill.id
        self.session.commit()
        return {"promoted_count": promoted, "matched_count": matched}


def load_governed_records(path: Path) -> list[dict[str, Any]]:
    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        records = payload.get("records") or []
        if isinstance(records, list):
            return [item for item in records if isinstance(item, dict)]
    raise ValueError(f"No governed JD records found in {path}")
