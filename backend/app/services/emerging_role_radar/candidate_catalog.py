"""Evidence-backed candidate catalog for the emerging-role radar.

The catalog deliberately separates two concepts:

* ``first_observed_at`` uses every dated historical record, including records
  later marked duplicate or expired.  Those records still prove that a title
  existed at that date.
* the displayed profile and recruitment counts use only governed, valid,
  latest records.  Duplicate/history rows therefore cannot inflate the radar.

"First observed" always means first observed in the local governed dataset;
it is not a claim about the title's birth in the whole labour market.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterable
import unicodedata
from urllib.parse import urlparse


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


def _search_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def _variant_is_grounded(
    variant: str,
    *,
    corpus_normalized: str,
    corpus_key: str,
) -> bool:
    normalized = unicodedata.normalize("NFKC", variant).casefold().strip()
    if re.fullmatch(r"[a-z0-9][a-z0-9+#./\s-]*", normalized):
        pattern = re.escape(normalized).replace(r"\ ", r"\s+")
        return re.search(
            rf"(?<![a-z0-9]){pattern}(?![a-z0-9])",
            corpus_normalized,
        ) is not None
    key = _search_key(normalized)
    return len(key) >= 2 and key in corpus_key


def _grounded_skills(record: dict[str, Any]) -> list[str]:
    corpus = "\n".join(
        [
            str(record.get("raw_text") or ""),
            *_strings(record.get("responsibilities")),
            *_strings(record.get("requirements")),
        ]
    )
    corpus_normalized = unicodedata.normalize("NFKC", corpus).casefold()
    corpus_key = _search_key(corpus)
    grounded: list[str] = []
    for skill in _strings(record.get("skills")):
        variants = {
            skill,
            re.sub(r"[（(][^）)]*[）)]", "", skill).strip(),
        }
        if any(
            _variant_is_grounded(
                variant,
                corpus_normalized=corpus_normalized,
                corpus_key=corpus_key,
            )
            for variant in variants
            if variant
        ):
            grounded.append(skill)
    return grounded


def _published_date(value: Any, *, today: date) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None
    return parsed if parsed <= today else None


def _title(record: dict[str, Any]) -> str:
    return str(record.get("normalized_title") or record.get("job_title") or "").strip()


def _source_ref(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    source_ref = value.strip()
    parsed = urlparse(source_ref)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    if parsed.netloc in {"...", "example.com"} or "..." in source_ref:
        return None
    return source_ref


def role_id_for_title(title: str) -> str:
    digest = hashlib.sha256(title.casefold().encode("utf-8")).hexdigest()[:16]
    return f"radar_{digest}"


def load_governed_records(path: Path, *, strict: bool = False) -> list[dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        values = payload.get("records") if isinstance(payload, dict) else payload
        if not isinstance(values, list):
            raise ValueError("Expected a governed JD record list")
        if strict and any(not isinstance(item, dict) for item in values):
            raise ValueError("Invalid governed JD record")
        return [item for item in values if isinstance(item, dict)]
    except (OSError, ValueError):
        if strict:
            raise
        return []


def _is_current_evidence(record: dict[str, Any], *, today: date) -> bool:
    return (
        record.get("cleaning_status") == "valid"
        and record.get("is_latest_version") is not False
        and _published_date(record.get("published_at"), today=today) is not None
    )


@dataclass(frozen=True, slots=True)
class CatalogRole:
    id: str
    name: str
    first_observed_at: date
    records: tuple[dict[str, Any], ...]

    @property
    def responsibilities(self) -> list[str]:
        return list(
            dict.fromkeys(
                value
                for record in self.records
                for value in _strings(record.get("responsibilities"))
            )
        )

    @property
    def skills(self) -> list[str]:
        return list(
            dict.fromkeys(
                value
                for record in self.records
                for value in _grounded_skills(record)
            )
        )

    @property
    def requirements(self) -> list[str]:
        return list(
            dict.fromkeys(
                value
                for record in self.records
                for value in _strings(record.get("requirements"))
            )
        )

    @property
    def evidence_ids(self) -> list[str]:
        return [
            str(record.get("record_id"))
            for record in self.records
            if record.get("record_id")
        ]

    @property
    def source_refs(self) -> set[str]:
        return {
            source_ref
            for record in self.records
            if (source_ref := _source_ref(record.get("source_url"))) is not None
        }

    def summary(self) -> dict[str, Any]:
        latest = max(
            _published_date(record.get("published_at"), today=date.max)
            for record in self.records
        )
        return {
            "id": self.id,
            "name": self.name,
            "status": "candidate",
            "current_version": "governed-jd",
            "updated_at": latest.isoformat(),
            "first_seen_at": self.first_observed_at.isoformat(),
            "core_skills": self.skills[:12],
        }

    def detail(self) -> dict[str, Any]:
        companies = list(
            dict.fromkeys(
                str(record.get("company_name")).strip()
                for record in self.records
                if record.get("company_name")
            )
        )
        sources = list(
            dict.fromkeys(
                str(record.get("source_name")).strip()
                for record in self.records
                if record.get("source_name")
            )
        )
        return {
            **self.summary(),
            "stage": "emerging_candidate",
            "definition": self.responsibilities[0] if self.responsibilities else self.name,
            "responsibilities": self.responsibilities,
            "skills": [
                {"id": f"{self.id}_skill_{index}", "name": name}
                for index, name in enumerate(self.skills, 1)
            ],
            "requirements": self.requirements,
            "company_count": len(companies),
            "jd_count": len(self.records),
            "source_count": len(sources),
            "companies": companies,
            "evidence_ids": self.evidence_ids,
            "first_seen_basis": "local_governed_dataset_min_published_at",
            "first_seen_note": (
                "首次观察日期取本地治理库同一标准化岗位名的最早有效发布日期，"
                "不代表该岗位在全市场的诞生日期。"
            ),
        }


class EmergingRoleCandidateCatalog:
    def __init__(
        self,
        records: Iterable[dict[str, Any]],
        *,
        cutoff: date,
        today: date,
    ) -> None:
        self.cutoff = cutoff
        self.today = today
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            title = _title(record)
            if title:
                grouped[title].append(record)

        candidates: list[CatalogRole] = []
        historical: list[CatalogRole] = []
        quarantined: list[dict[str, Any]] = []
        for title, title_records in grouped.items():
            observed_dates = [
                value
                for record in title_records
                if (value := _published_date(record.get("published_at"), today=today))
                is not None
            ]
            current = tuple(
                record
                for record in title_records
                if _is_current_evidence(record, today=today)
            )
            if not observed_dates or not current:
                quarantined.append(
                    {
                        "title": title,
                        "reason": (
                            "no_valid_historical_date"
                            if not observed_dates
                            else "no_current_valid_latest_jd"
                        ),
                        "record_count": len(title_records),
                    }
                )
                continue
            role = CatalogRole(
                id=role_id_for_title(title),
                name=title,
                first_observed_at=min(observed_dates),
                records=current,
            )
            if role.first_observed_at > cutoff:
                if not any(
                    str(record.get("company_name") or "").strip()
                    for record in current
                ):
                    quarantined.append(
                        {
                            "title": title,
                            "reason": "no_disclosed_company",
                            "record_count": len(title_records),
                        }
                    )
                    continue
                candidates.append(role)
            else:
                historical.append(role)

        self._candidates = tuple(
            sorted(candidates, key=lambda item: (item.first_observed_at, item.name), reverse=True)
        )
        self._historical = tuple(
            sorted(historical, key=lambda item: (item.first_observed_at, item.name))
        )
        self._quarantined = tuple(sorted(quarantined, key=lambda item: item["title"]))

    @classmethod
    def from_path(
        cls,
        path: Path,
        *,
        cutoff: date,
        today: date | None = None,
    ) -> "EmergingRoleCandidateCatalog":
        return cls(load_governed_records(path), cutoff=cutoff, today=today or date.today())

    @property
    def candidates(self) -> tuple[CatalogRole, ...]:
        return self._candidates

    @property
    def historical_roles(self) -> tuple[CatalogRole, ...]:
        return self._historical

    @property
    def historical_source_refs(self) -> set[str]:
        return {
            source_ref
            for role in self._historical
            for source_ref in role.source_refs
        }

    def get(self, role_id: str) -> CatalogRole | None:
        return next((item for item in self._candidates if item.id == role_id), None)

    def audit_summary(self) -> dict[str, Any]:
        return {
            "cutoff_exclusive": self.cutoff.isoformat(),
            "observation_date": self.today.isoformat(),
            "candidate_count": len(self._candidates),
            "historical_rag_role_count": len(self._historical),
            "quarantined_title_count": len(self._quarantined),
            "first_seen_semantics": "local_governed_dataset_min_published_at",
            "quarantined": list(self._quarantined),
        }


__all__ = [
    "CatalogRole",
    "EmergingRoleCandidateCatalog",
    "load_governed_records",
    "role_id_for_title",
]
