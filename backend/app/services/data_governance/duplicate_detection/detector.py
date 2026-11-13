import hashlib
import re
from collections.abc import Callable
from difflib import SequenceMatcher
from typing import Any

from app.services.data_governance.duplicate_detection.config import (
    DEFAULT_DUPLICATE_CONFIG,
    DuplicateDetectionConfig,
)
from app.services.data_governance.duplicate_detection.models import (
    CONTENT_REUSE,
    CROSS_SOURCE_REPOST,
    DERIVED_SOURCE,
    DISCARDING_RELATIONS,
    EXACT_DUPLICATE,
    NEAR_DUPLICATE,
    TEMPLATE_REUSE,
    DuplicateRelation,
    SimilarityBreakdown,
    external_duplicate_type,
)
from app.services.data_governance.duplicate_detection.semantic import SemanticSimilarityScorer
from app.services.data_governance.duplicate_detection.sentence_reuse import (
    SentenceReuseAnalyzer,
)
from app.services.data_governance.duplicate_detection.source_independence import (
    SourceIndependenceAnalyzer,
)
from app.services.data_governance.duplicate_detection.text_normalization import (
    normalize_text,
    sha256_text,
)
from app.services.data_governance.duplicate_detection.url_company import UrlCompanyMatcher


SIMHASH_BITS = 64
MINHASH_SIGNATURE_SIZE = 64
MINHASH_SHINGLE_SIZE = 5


class DuplicateDetector:
    """4.1.3 JD duplicate, repost and content-reuse governance."""

    def __init__(
        self,
        new_id: Callable[[str], str],
        config: DuplicateDetectionConfig | None = None,
    ) -> None:
        self._new_id = new_id
        self.config = config or DEFAULT_DUPLICATE_CONFIG
        self.url_company_matcher = UrlCompanyMatcher()
        self.semantic_scorer = SemanticSimilarityScorer()
        self.source_analyzer = SourceIndependenceAnalyzer()
        self.sentence_reuse = SentenceReuseAnalyzer(self.config)

    def detect(
        self,
        dataset_id: str,
        records: list[dict[str, Any]],
        record_lookup: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        groups: list[dict[str, Any]] = []
        grouped_ids: set[str] = set()
        prepared = []

        for record in records:
            if record.get("cleaning_status") == "invalid_format":
                continue
            self.prepare_record(record)
            prepared.append(record)

        groups.extend(
            self._detect_batch_strong_duplicates(
                dataset_id,
                prepared,
                record_lookup,
                grouped_ids,
            )
        )

        candidates = [
            record
            for record in prepared
            if record.get("cleaning_status") not in {"invalid_format", "exact_duplicate", "near_duplicate"}
        ]
        for index, left in enumerate(candidates):
            if left["id"] in grouped_ids:
                continue
            for right in candidates[index + 1 :]:
                if right["id"] in grouped_ids:
                    continue
                relation = self.classify_relation(left, right, stage="batch")
                if relation is None:
                    continue
                group = self._group_from_relation(dataset_id, relation, record_lookup)
                groups.append(group)
                self._apply_relation_to_records(relation, left, right, group, grouped_ids, "batch")
                if relation.relation_type in DISCARDING_RELATIONS:
                    break
        return groups

    def prepare_record(self, record: dict[str, Any]) -> None:
        text = str(record.get("normalized_text") or record.get("raw_text") or "")
        normalized_text = normalize_text(text)
        hash_text = normalize_text(text, mode="hash")
        record.setdefault("normalized_text", normalized_text)
        record["normalized_text_for_hash"] = hash_text
        if not record.get("normalized_hash"):
            record["normalized_hash"] = sha256_text(hash_text)
        if not record.get("content_hash"):
            record["content_hash"] = sha256_text(hash_text)
        self._ensure_fingerprints(record)
        self.url_company_matcher.prepare_record(record)
        self.semantic_scorer.prepare_record(record)
        self.source_analyzer.prepare_record(record)

    def classify_relation(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
        *,
        stage: str,
    ) -> DuplicateRelation | None:
        self.prepare_record(left)
        self.prepare_record(right)
        exact = self._strong_exact_relation(left, right, stage)
        if exact is not None:
            return exact

        breakdown = self.jd_similarity_breakdown(left, right)
        if self._is_cross_source_repost(left, right, breakdown):
            return self._relation(
                left,
                right,
                CROSS_SOURCE_REPOST,
                max(breakdown.duplicate_score or 0, breakdown.full_text_score or 0),
                "cross_source_repost",
                breakdown,
                stage,
            )

        if (
            not breakdown.identity_conflict
            and (
                (
                    breakdown.simhash_distance is not None
                    and breakdown.simhash_distance <= self.config.exact_simhash_distance
                    and (breakdown.minhash_score or 0) >= self.config.exact_minhash_similarity
                )
                or (breakdown.minhash_score or 0) >= self.config.exact_minhash_only_similarity
            )
        ):
            return self._relation(
                left,
                right,
                EXACT_DUPLICATE,
                max(breakdown.simhash_score or 0, breakdown.minhash_score or 0),
                "ultra_high_fingerprint",
                breakdown,
                stage,
            )

        if self._is_content_reuse(breakdown):
            return self._relation(
                left,
                right,
                CONTENT_REUSE,
                max(breakdown.weighted_copy_ratio or 0, breakdown.minhash_score or 0),
                "content_reuse",
                breakdown,
                stage,
            )

        if (
            not breakdown.identity_conflict
            and (breakdown.duplicate_score or 0) >= self.config.duplicate_score_threshold
        ):
            return self._relation(
                left,
                right,
                NEAR_DUPLICATE,
                breakdown.duplicate_score,
                "weighted_jd_similarity",
                breakdown,
                stage,
            )

        if breakdown.template_equal:
            return self._relation(
                left,
                right,
                TEMPLATE_REUSE,
                0.0,
                "template_signature_reuse",
                breakdown,
                stage,
            )
        return None

    def fingerprint_duplicate_result(
        self, left: dict[str, Any], right: dict[str, Any]
    ) -> tuple[str, float, str] | None:
        breakdown = self.jd_similarity_breakdown(left, right)
        if (
            not breakdown.identity_conflict
            and (
                (
                    breakdown.simhash_distance is not None
                    and breakdown.simhash_distance <= self.config.exact_simhash_distance
                    and (breakdown.minhash_score or 0) >= self.config.exact_minhash_similarity
                )
                or (breakdown.minhash_score or 0) >= self.config.exact_minhash_only_similarity
            )
        ):
            return (
                "exact_duplicate",
                max(breakdown.simhash_score or 0, breakdown.minhash_score or 0),
                f"SimHash distance {breakdown.simhash_distance}, MinHash similarity {(breakdown.minhash_score or 0):.2f}",
            )
        if (
            not breakdown.identity_conflict
            and (
                (
                    breakdown.simhash_distance is not None
                    and breakdown.simhash_distance <= self.config.near_simhash_distance
                    and (breakdown.minhash_score or 0) >= self.config.candidate_minhash_floor
                )
                or (breakdown.minhash_score or 0) >= self.config.near_minhash_similarity
            )
        ):
            return (
                "near_duplicate",
                max(breakdown.simhash_score or 0, breakdown.minhash_score or 0),
                f"SimHash distance {breakdown.simhash_distance}, MinHash similarity {(breakdown.minhash_score or 0):.2f}",
            )
        return None

    def jd_similarity(self, left: dict[str, Any], right: dict[str, Any]) -> float:
        return float(self.jd_similarity_breakdown(left, right).duplicate_score or 0)

    def jd_similarity_breakdown(
        self, left: dict[str, Any], right: dict[str, Any]
    ) -> SimilarityBreakdown:
        self.prepare_record(left)
        self.prepare_record(right)
        title = self._ratio(str(left.get("normalized_title") or ""), str(right.get("normalized_title") or ""))
        left_company = self._company_key(left)
        right_company = self._company_key(right)
        company = 1.0 if left_company and left_company == right_company else (0.0 if left_company and right_company else None)
        left_city = str(left.get("normalized_city") or left.get("city") or "")
        right_city = str(right.get("normalized_city") or right.get("city") or "")
        city = 1.0 if left_city and right_city and left_city == right_city else (0.0 if left_city and right_city else None)
        responsibilities = self._ratio(
            " ".join(left.get("responsibilities") or []),
            " ".join(right.get("responsibilities") or []),
        )
        requirements = self._ratio(
            " ".join(left.get("requirements") or []),
            " ".join(right.get("requirements") or []),
        )
        left_skills = set(left.get("skills") or [])
        right_skills = set(right.get("skills") or [])
        skill_similarity = (
            len(left_skills & right_skills) / len(left_skills | right_skills)
            if left_skills or right_skills
            else None
        )
        full_text = self.semantic_scorer.sentence_similarity(left, right)
        responsibility_tokens = self.semantic_scorer.module_similarity(
            left, right, "responsibility"
        )
        requirement_tokens = self.semantic_scorer.module_similarity(
            left, right, "requirement"
        )
        paragraph_order = self.semantic_scorer.paragraph_order_similarity(left, right)
        paragraph_bonus = 0.05 if self.semantic_scorer.paragraph_reordered(left, right) else 0.0
        simhash_distance = self.hamming_distance(int(left.get("simhash") or 0), int(right.get("simhash") or 0))
        simhash_score = max(0.0, min(1.0, 1.0 - simhash_distance / 16.0))
        minhash_score = self.minhash_similarity(
            left.get("minhash_signature") or [],
            right.get("minhash_signature") or [],
        )
        reuse = self.sentence_reuse.reuse_evidence(left, right)
        conflict_reasons = self.identity_conflicts(left, right, title)

        structured_score = self._effective_weighted(
            [
                (title, 0.20),
                (company, 0.15),
                (city, 0.10),
                (responsibilities, 0.20),
                (requirements, 0.15),
                (skill_similarity, 0.20),
            ]
        )
        fingerprint_score = self._effective_weighted(
            [
                (minhash_score, 0.45),
                (simhash_score, 0.35),
                (full_text, 0.20),
            ]
        )
        structure_score = self._effective_weighted(
            [
                (paragraph_order, 0.75),
                (paragraph_bonus, 0.25),
            ]
        )
        identity_score = self._effective_weighted(
            [
                (company, 0.40),
                (title, 0.35),
                (city, 0.25),
            ]
        )
        duplicate_score = self._effective_weighted(
            [
                (fingerprint_score, 0.25),
                (None, 0.20),  # Optional semantic embeddings are disabled by default.
                (structured_score, 0.35),
                (structure_score, 0.10),
                (identity_score, 0.10),
            ]
        )

        return SimilarityBreakdown(
            title_score=title,
            company_score=company,
            city_score=city,
            responsibility_score=responsibilities,
            requirement_score=requirements,
            skill_score=skill_similarity,
            full_text_score=full_text,
            responsibility_token_score=responsibility_tokens,
            requirement_token_score=requirement_tokens,
            paragraph_order_score=paragraph_order,
            paragraph_reorder_bonus=paragraph_bonus,
            semantic_score=None,
            simhash_distance=simhash_distance,
            simhash_score=simhash_score,
            minhash_score=minhash_score,
            structured_score=structured_score,
            fingerprint_score=fingerprint_score,
            structure_score=structure_score,
            identity_score=identity_score,
            duplicate_score=duplicate_score,
            weighted_copy_ratio=reuse["weighted_copy_ratio"],
            responsibility_copy_ratio=reuse["responsibility_copy_ratio"],
            requirement_copy_ratio=reuse["requirement_copy_ratio"],
            rare_sentence_overlap=reuse["rare_sentence_overlap"],
            template_equal=self.semantic_scorer.same_template_signature(left, right),
            identity_conflict=bool(conflict_reasons),
            conflict_reasons=conflict_reasons,
        )

    def identity_conflicts(
        self, left: dict[str, Any], right: dict[str, Any], title_similarity: float
    ) -> list[str]:
        reasons = []
        left_company = self._company_key(left)
        right_company = self._company_key(right)
        if left_company and right_company and left_company != right_company:
            reasons.append("different_company")
        if (
            left.get("normalized_title")
            and right.get("normalized_title")
            and title_similarity < 0.30
        ):
            reasons.append("different_title")
        return reasons

    def diff_blocks(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(records) < 2:
            return []
        left = records[0].get("normalized_text") or ""
        right = records[1].get("normalized_text") or ""
        if left == right:
            return [{"type": "same", "text": left[:500]}]
        return [
            {"type": "primary", "text": left[:500]},
            {"type": "duplicate", "text": right[:500]},
        ]

    def _detect_batch_strong_duplicates(
        self,
        dataset_id: str,
        records: list[dict[str, Any]],
        record_lookup: dict[str, dict[str, Any]],
        grouped_ids: set[str],
    ) -> list[dict[str, Any]]:
        groups: list[dict[str, Any]] = []
        maps: dict[str, dict[str, str]] = {
            "normalized_hash": {},
            "content_hash": {},
            "normalized_source_url": {},
            "source_job_key": {},
            "source_object_key": {},
        }
        for record in records:
            if record.get("cleaning_status") == "invalid_format":
                continue
            for field, values in maps.items():
                value = str(record.get(field) or "")
                if not value:
                    continue
                if field == "normalized_source_url" and not self.url_company_matcher._looks_like_job_detail_url(value):
                    continue
                existing_id = values.get(value)
                if not existing_id:
                    values[value] = record["id"]
                    continue
                existing = record_lookup.get(existing_id)
                if not existing:
                    continue
                primary = self.choose_primary(existing, record)
                duplicate = record if primary is existing else existing
                if duplicate["id"] in grouped_ids:
                    continue
                relation = self._relation(
                    primary,
                    duplicate,
                    EXACT_DUPLICATE,
                    1.0 if field in {"normalized_hash", "normalized_source_url"} else 0.98,
                    f"same_{field}",
                    self.jd_similarity_breakdown(primary, duplicate),
                    "batch",
                )
                group = self._group_from_relation(dataset_id, relation, record_lookup)
                groups.append(group)
                self._apply_relation_to_records(
                    relation,
                    primary,
                    duplicate,
                    group,
                    grouped_ids,
                    "batch",
                )
                values[value] = primary["id"]
                break
        return groups

    def _strong_exact_relation(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
        stage: str,
    ) -> DuplicateRelation | None:
        for field in ("normalized_hash", "content_hash"):
            if left.get(field) and left.get(field) == right.get(field):
                return self._relation(
                    left,
                    right,
                    EXACT_DUPLICATE,
                    1.0,
                    f"same_{field}",
                    self.jd_similarity_breakdown(left, right),
                    stage,
                )
        result = self.url_company_matcher.duplicate_result(
            left,
            right,
            include_company_match=False,
        )
        if result is None:
            return None
        return self._relation(
            left,
            right,
            EXACT_DUPLICATE,
            result.score,
            "same_source_identity",
            self.jd_similarity_breakdown(left, right),
            stage,
        )

    def _is_cross_source_repost(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
        breakdown: SimilarityBreakdown,
    ) -> bool:
        same_company = (breakdown.company_score or 0) >= 1.0
        title_ok = (breakdown.title_score or 0) >= 0.72
        city_ok = breakdown.city_score is None or breakdown.city_score >= 1.0
        different_domain = not self.source_analyzer.same_domain(left, right)
        token_ok = (breakdown.full_text_score or 0) >= self.config.cross_source_jaccard_threshold
        score_ok = (breakdown.duplicate_score or 0) >= self.config.duplicate_score_threshold
        return same_company and title_ok and city_ok and different_domain and (token_ok or score_ok)

    def _is_content_reuse(self, breakdown: SimilarityBreakdown) -> bool:
        if not breakdown.identity_conflict:
            return False
        return (
            (breakdown.minhash_score or 0) >= self.config.near_minhash_similarity
            or (breakdown.responsibility_copy_ratio or 0) >= self.config.content_reuse_ratio_threshold
            or (
                (breakdown.weighted_copy_ratio or 0) >= self.config.content_reuse_ratio_threshold
                and (breakdown.full_text_score or 0) >= self.config.content_reuse_full_text_floor
            )
        )

    def _relation(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
        relation_type: str,
        score: float | None,
        reason_code: str,
        breakdown: SimilarityBreakdown,
        stage: str,
    ) -> DuplicateRelation:
        primary = self.choose_primary(left, right) if relation_type in DISCARDING_RELATIONS else left
        matched = right if primary is left else left
        return DuplicateRelation(
            record_id=matched["id"],
            matched_record_id=primary["id"],
            entity_kind="jd",
            relation_type=relation_type,
            final_score=round(float(score), 4) if score is not None else None,
            reason_code=reason_code,
            evidence=breakdown.to_dict(),
            primary_record_id=primary["id"],
            independence_cluster_id=self._independence_cluster_id(relation_type, primary, matched),
            probable_direction=self.source_analyzer.probable_direction(primary, matched),
            detector_stage=stage,
        )

    def _group_from_relation(
        self,
        dataset_id: str,
        relation: DuplicateRelation,
        record_lookup: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        group_id = self._new_id("dup")
        record_ids = [relation.primary_record_id or relation.matched_record_id, relation.record_id]
        record_ids = [record_id for record_id in record_ids if record_id]
        return {
            "group_id": group_id,
            "id": group_id,
            "report_id": "",
            "dataset_id": dataset_id,
            "duplicate_type": external_duplicate_type(relation.relation_type),
            "relation_type": relation.relation_type,
            "similarity": round(float(relation.final_score or 0), 4),
            "final_score": relation.final_score,
            "primary_record_id": relation.primary_record_id,
            "record_ids": record_ids,
            "record_count": len(record_ids),
            "detection_stage": relation.detector_stage,
            "reason": relation.reason_code,
            "reason_code": relation.reason_code,
            "evidence": relation.evidence,
            "detector_version": relation.detector_version,
            "independence_cluster_id": relation.independence_cluster_id,
            "probable_direction": relation.probable_direction,
            "source_names": sorted(
                {
                    record_lookup[record_id].get("source_name") or "unknown"
                    for record_id in record_ids
                    if record_id in record_lookup
                }
            ),
            "independence_weight": 1 / len(record_ids) if record_ids else 1,
        }

    def _apply_relation_to_records(
        self,
        relation: DuplicateRelation,
        left: dict[str, Any],
        right: dict[str, Any],
        group: dict[str, Any],
        grouped_ids: set[str],
        stage: str,
    ) -> None:
        target = left if left["id"] == relation.record_id else right
        target.setdefault("duplicate_relations", []).append(relation.to_dict())
        if relation.relation_type not in DISCARDING_RELATIONS:
            target.setdefault("governance_relations", []).append(relation.to_dict())
            target.setdefault("reuse_relation_ids", []).append(group["group_id"])
            return
        target["cleaning_status"] = external_duplicate_type(relation.relation_type)
        target["duplicate_group_id"] = group["group_id"]
        if stage == "database_incremental":
            target["discard_reason"] = f"db_duplicate_of:{relation.primary_record_id}"
        elif relation.relation_type == CROSS_SOURCE_REPOST:
            target["discard_reason"] = f"cross_source_repost_of:{relation.primary_record_id}"
            target["copy_chain"] = self.source_analyzer.copy_chain_reason(
                left if left["id"] == relation.primary_record_id else right,
                target,
            )
        elif relation.reason_code.startswith("same_normalized_source_url"):
            target["discard_reason"] = f"same_normalized_url:{relation.primary_record_id}"
        else:
            target["discard_reason"] = f"batch_duplicate_of:{relation.primary_record_id}"
        grouped_ids.add(target["id"])

    def choose_primary(self, left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
        return max((left, right), key=self._primary_rank)

    def _primary_rank(self, record: dict[str, Any]) -> tuple[int, int, int, int, str]:
        observed_ts = self._observed_rank(record)
        return (
            1 if record.get("source_job_key") or record.get("source_object_key") else 0,
            1 if record.get("normalized_source_url") else 0,
            len(str(record.get("normalized_text") or record.get("raw_text") or "")),
            -observed_ts,
            str(record.get("id") or record.get("record_id") or ""),
        )

    def _observed_rank(self, record: dict[str, Any]) -> int:
        value = record.get("published_at") or record.get("observed_at") or record.get("crawled_at") or ""
        if not value:
            return 0
        digits = re.sub(r"\D", "", str(value))[:14]
        return int(digits) if digits else 0

    def _independence_cluster_id(
        self,
        relation_type: str,
        primary: dict[str, Any],
        matched: dict[str, Any],
    ) -> str | None:
        if relation_type == TEMPLATE_REUSE:
            signature = str(primary.get("template_signature") or matched.get("template_signature") or "")
            return f"template:{hashlib.blake2b(signature.encode('utf-8'), digest_size=8).hexdigest()}" if signature else None
        if relation_type in {EXACT_DUPLICATE, NEAR_DUPLICATE, CROSS_SOURCE_REPOST, CONTENT_REUSE, DERIVED_SOURCE}:
            key = (
                primary.get("source_cluster_key")
                or primary.get("source_object_key")
                or primary.get("normalized_source_url")
                or primary.get("id")
            )
            return f"independence:{key}" if key else None
        return None

    def _ensure_fingerprints(self, record: dict[str, Any]) -> None:
        text = record.get("normalized_text") or record.get("raw_text") or ""
        if not isinstance(record.get("simhash"), int):
            record["simhash"] = self.simhash(text)
        if not record.get("minhash_signature"):
            record["minhash_signature"] = self.minhash_signature(text)

    def simhash(self, text: str) -> int:
        tokens = self._tokens(text)
        if not tokens:
            return 0
        weights = [0] * SIMHASH_BITS
        for token in tokens:
            token_hash = self._stable_hash(token)
            for bit in range(SIMHASH_BITS):
                if token_hash & (1 << bit):
                    weights[bit] += 1
                else:
                    weights[bit] -= 1
        fingerprint = 0
        for bit, weight in enumerate(weights):
            if weight >= 0:
                fingerprint |= 1 << bit
        return fingerprint

    def minhash_signature(self, text: str) -> list[int]:
        shingles = self._shingles(text)
        if not shingles:
            return [0] * MINHASH_SIGNATURE_SIZE
        signature = []
        for seed in range(MINHASH_SIGNATURE_SIZE):
            signature.append(
                min(self._stable_hash(f"{seed}:{shingle}") for shingle in shingles)
            )
        return signature

    def minhash_similarity(self, left: list[int], right: list[int]) -> float:
        if not left or not right or len(left) != len(right):
            return 0
        same = sum(1 for left_value, right_value in zip(left, right) if left_value == right_value)
        return same / len(left)

    def hamming_distance(self, left: int, right: int) -> int:
        return (left ^ right).bit_count()

    def _company_key(self, record: dict[str, Any]) -> str:
        return str(
            record.get("company_group")
            or record.get("normalized_company_name")
            or record.get("company_name")
            or ""
        )

    def _ratio(self, left: str, right: str) -> float:
        if not left or not right:
            return 0
        return SequenceMatcher(None, left, right).ratio()

    def _effective_weighted(self, values: list[tuple[float | None, float]]) -> float | None:
        usable = [(value, weight) for value, weight in values if value is not None]
        total = sum(weight for _, weight in usable)
        if total <= 0:
            return None
        return sum(float(value) * weight for value, weight in usable) / total

    def _tokens(self, text: str) -> list[str]:
        text = str(text or "").lower()
        tokens: list[str] = []
        for part in re.findall(r"[a-z0-9+#.]+|[\u4e00-\u9fa5]+", text):
            if re.fullmatch(r"[\u4e00-\u9fa5]+", part):
                if len(part) == 1:
                    tokens.append(part)
                else:
                    tokens.extend(part[index : index + 2] for index in range(len(part) - 1))
            else:
                tokens.append(part)
        if len(tokens) >= 5:
            return tokens
        compact = re.sub(r"\s+", "", text)
        return [compact[index : index + 2] for index in range(max(len(compact) - 1, 0))]

    def _shingles(self, text: str) -> set[str]:
        compact = re.sub(r"\s+", "", str(text or "").lower())
        if not compact:
            return set()
        if len(compact) <= MINHASH_SHINGLE_SIZE:
            return {compact}
        return {
            compact[index : index + MINHASH_SHINGLE_SIZE]
            for index in range(len(compact) - MINHASH_SHINGLE_SIZE + 1)
        }

    def _stable_hash(self, value: str) -> int:
        digest = hashlib.blake2b(value.encode("utf-8"), digest_size=8).digest()
        return int.from_bytes(digest, "big", signed=False)
