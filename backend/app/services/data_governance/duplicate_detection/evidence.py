import re
from typing import Any

from app.services.data_governance.duplicate_detection.config import (
    DEFAULT_DUPLICATE_CONFIG,
    DuplicateDetectionConfig,
)
from app.services.data_governance.duplicate_detection.detector import DuplicateDetector
from app.services.data_governance.duplicate_detection.models import (
    CONTENT_REUSE,
    DERIVED_SOURCE,
    DISCARDING_RELATIONS,
    EXACT_DUPLICATE,
    NEAR_DUPLICATE,
    RELATION_PRIORITY,
    DuplicateRelation,
)
from app.services.data_governance.duplicate_detection.text_normalization import (
    normalize_text,
    sha256_text,
)
from app.services.data_governance.duplicate_detection.url_company import UrlCompanyMatcher


class EvidenceDuplicateAdapter:
    def __init__(self) -> None:
        self.url_matcher = UrlCompanyMatcher()

    def from_record(self, record: dict[str, Any]) -> dict[str, Any]:
        source_url = str(
            record.get("source_url")
            or record.get("url")
            or record.get("source_ref")
            or ""
        )
        text = str(
            record.get("content")
            or record.get("text")
            or record.get("body")
            or record.get("excerpt")
            or record.get("title")
            or ""
        )
        normalized_text = normalize_text(text)
        normalized_url = self.url_matcher.normalize_url(source_url)
        source_domain = (
            record.get("source_domain")
            or record.get("domain")
            or self.url_matcher.source_domain(normalized_url)
            or ""
        )
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        adapted = {
            "id": str(
                record.get("id")
                or record.get("record_id")
                or record.get("source_document_id")
                or record.get("evidence_id")
                or ""
            ),
            "record_id": str(
                record.get("record_id")
                or record.get("id")
                or record.get("source_document_id")
                or record.get("evidence_id")
                or ""
            ),
            "entity_kind": "evidence",
            "source_url": source_url,
            "normalized_source_url": normalized_url,
            "source_domain": str(source_domain).lower(),
            "source_object_key": "",
            "source_platform": self.source_platform(str(source_domain), normalized_url),
            "source_kind": str(record.get("source_kind") or record.get("source_type") or "other"),
            "source_metadata": metadata,
            "raw_text": text,
            "normalized_text": normalized_text,
            "normalized_text_for_hash": normalize_text(text, mode="hash"),
            "normalized_hash": record.get("normalized_hash") or sha256_text(normalize_text(text, mode="hash")),
            "content_hash": record.get("content_hash") or sha256_text(normalize_text(text, mode="hash")),
            "published_at": record.get("published_at") or record.get("observed_at"),
            "observed_at": record.get("observed_at") or record.get("published_at"),
            "cleaning_status": record.get("cleaning_status") or "valid",
            "title": record.get("title") or "",
            "metadata": metadata,
        }
        adapted["source_object_key"] = self.source_object_key(adapted)
        return adapted

    def source_platform(self, domain: str, normalized_url: str) -> str:
        value = f"{domain} {normalized_url}".lower()
        if "github.com" in value:
            return "github"
        if "stackoverflow.com" in value:
            return "stackoverflow"
        if "infoq.cn" in value or "infoq.com" in value:
            return "infoq"
        return "generic_web"

    def source_object_key(self, record: dict[str, Any]) -> str:
        platform = record.get("source_platform")
        normalized_url = str(record.get("normalized_source_url") or "")
        if platform == "stackoverflow":
            question_id = UrlCompanyMatcher().extract_stackoverflow_question_id(normalized_url)
            return f"stackoverflow:question:{question_id}" if question_id else ""
        if platform == "github":
            repo = UrlCompanyMatcher().extract_github_repo(normalized_url)
            return f"github:{repo}" if repo else ""
        return normalized_url


class EvidenceDuplicateDetector:
    def __init__(
        self,
        new_id,
        config: DuplicateDetectionConfig | None = None,
    ) -> None:
        self.config = config or DEFAULT_DUPLICATE_CONFIG
        self.adapter = EvidenceDuplicateAdapter()
        self.shared_detector = DuplicateDetector(new_id=new_id, config=self.config)

    def detect(
        self,
        records: list[dict[str, Any]],
        candidates: list[dict[str, Any]] | None = None,
        *,
        detector_stage: str = "evidence_batch",
    ) -> list[dict[str, Any]]:
        adapted_records = [self._prepare(self.adapter.from_record(record)) for record in records]
        if candidates is None:
            candidate_buckets: dict[str, list[int]] = {}
            relations: list[dict[str, Any]] = []
            for index, record in enumerate(adapted_records):
                candidate_indexes: set[int] = set()
                keys = self._candidate_keys(record)
                for key in keys:
                    candidate_indexes.update(candidate_buckets.get(key, []))
                best = None
                for candidate_index in sorted(candidate_indexes)[-self.config.max_candidates :]:
                    candidate = adapted_records[candidate_index]
                    relation = self.classify(
                        record,
                        candidate,
                        detector_stage=detector_stage,
                    )
                    if relation is None:
                        continue
                    rank = (
                        RELATION_PRIORITY.get(relation.relation_type, 0),
                        float(relation.final_score or 0),
                    )
                    best_rank = (
                        RELATION_PRIORITY.get(best.relation_type, 0),
                        float(best.final_score or 0),
                    ) if best else (-1, -1.0)
                    if rank > best_rank:
                        best = relation
                if best is not None:
                    relations.append(best.to_dict())
                for key in keys:
                    candidate_buckets.setdefault(key, []).append(index)
            return relations

        adapted_candidates = [self._prepare(self.adapter.from_record(record)) for record in candidates]
        relations: list[dict[str, Any]] = []
        for record in adapted_records:
            best = None
            for candidate in adapted_candidates:
                if candidate["id"] == record["id"]:
                    continue
                relation = self.classify(
                    record,
                    candidate,
                    detector_stage=detector_stage,
                )
                if relation is None:
                    continue
                if relation.relation_type in DISCARDING_RELATIONS:
                    relation.record_id = record["id"]
                    relation.matched_record_id = candidate["id"]
                    relation.primary_record_id = candidate["id"]
                if best is None or (relation.final_score or 0) > (best.final_score or 0):
                    best = relation
            if best is not None:
                relations.append(best.to_dict())
        return relations

    def _candidate_keys(self, record: dict[str, Any]) -> set[str]:
        keys: set[str] = set()
        for field in (
            "normalized_source_url",
            "source_object_key",
            "normalized_hash",
            "content_hash",
        ):
            value = str(record.get(field) or "")
            if value:
                keys.add(f"{field}:{value}")
        signature = record.get("minhash_signature") or []
        for start in range(0, len(signature), 4):
            band = signature[start : start + 4]
            if len(band) == 4:
                keys.add(f"minhash:{start // 4}:{','.join(str(item) for item in band)}")
        metadata = record.get("metadata") or record.get("source_metadata") or {}
        if record.get("source_platform") == "github" and isinstance(metadata, dict):
            parent = str(metadata.get("parent") or metadata.get("upstream") or "").lower()
            if parent:
                keys.add(f"source_object_key:github:{parent}")
        return keys

    def classify(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
        *,
        detector_stage: str = "evidence_batch",
    ) -> DuplicateRelation | None:
        same_object = bool(left.get("source_object_key") and left.get("source_object_key") == right.get("source_object_key"))
        same_url = bool(left.get("normalized_source_url") and left.get("normalized_source_url") == right.get("normalized_source_url"))
        same_hash = bool(left.get("normalized_hash") and left.get("normalized_hash") == right.get("normalized_hash"))
        breakdown = self.shared_detector.jd_similarity_breakdown(left, right)

        if self._github_known_derived(left, right):
            return self._relation(left, right, DERIVED_SOURCE, 0.98, "github_fork_or_mirror", breakdown, detector_stage)
        if same_object or same_url or same_hash:
            return self._relation(left, right, EXACT_DUPLICATE, 1.0, "same_evidence_identity", breakdown, detector_stage)
        different_domain = left.get("source_domain") and right.get("source_domain") and left.get("source_domain") != right.get("source_domain")
        if different_domain and (
            (breakdown.minhash_score or 0) >= 0.90
            or (breakdown.weighted_copy_ratio or 0) >= self.config.derived_content_ratio_threshold
        ):
            return self._relation(left, right, DERIVED_SOURCE, max(breakdown.minhash_score or 0, breakdown.weighted_copy_ratio or 0), "cross_domain_derived_content", breakdown, detector_stage)
        if (breakdown.weighted_copy_ratio or 0) >= self.config.content_reuse_ratio_threshold:
            return self._relation(left, right, CONTENT_REUSE, breakdown.weighted_copy_ratio, "evidence_content_reuse", breakdown, detector_stage)
        if (breakdown.duplicate_score or 0) >= self.config.duplicate_score_threshold:
            return self._relation(left, right, NEAR_DUPLICATE, breakdown.duplicate_score, "evidence_near_duplicate", breakdown, detector_stage)
        return None

    def _prepare(self, record: dict[str, Any]) -> dict[str, Any]:
        record.setdefault("responsibilities", [])
        record.setdefault("requirements", [])
        record.setdefault("skills", [])
        record.setdefault("normalized_title", record.get("title") or "")
        record.setdefault("company_name", "")
        self.shared_detector.prepare_record(record)
        return record

    def _github_known_derived(self, left: dict[str, Any], right: dict[str, Any]) -> bool:
        if left.get("source_platform") != "github" or right.get("source_platform") != "github":
            return False
        for record, other in ((left, right), (right, left)):
            metadata = record.get("metadata") or record.get("source_metadata") or {}
            if not isinstance(metadata, dict):
                continue
            parent = str(metadata.get("parent") or metadata.get("upstream") or "").lower()
            fork = metadata.get("fork") is True or str(metadata.get("fork")).lower() == "true"
            other_repo = re.sub(r"^github:", "", str(other.get("source_object_key") or "")).lower()
            if fork and parent and parent == other_repo:
                return True
        return False

    def _relation(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
        relation_type: str,
        score: float | None,
        reason_code: str,
        breakdown,
        detector_stage: str,
    ) -> DuplicateRelation:
        primary = self.shared_detector.choose_primary(left, right)
        matched = right if primary is left else left
        return DuplicateRelation(
            record_id=matched["id"],
            matched_record_id=primary["id"],
            entity_kind="evidence",
            relation_type=relation_type,
            final_score=round(float(score), 4) if score is not None else None,
            reason_code=reason_code,
            evidence=breakdown.to_dict(),
            primary_record_id=primary["id"],
            independence_cluster_id=f"independence:{primary.get('source_object_key') or primary.get('normalized_source_url') or primary['id']}",
            probable_direction=self.shared_detector.source_analyzer.probable_direction(primary, matched),
            detector_stage=detector_stage,
        )
