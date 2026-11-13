from dataclasses import asdict, dataclass, field
from typing import Any


DETECTOR_VERSION = "duplicate_v2"

EXACT_DUPLICATE = "EXACT_DUPLICATE"
NEAR_DUPLICATE = "NEAR_DUPLICATE"
CROSS_SOURCE_REPOST = "CROSS_SOURCE_REPOST"
CONTENT_REUSE = "CONTENT_REUSE"
TEMPLATE_REUSE = "TEMPLATE_REUSE"
DERIVED_SOURCE = "DERIVED_SOURCE"
INDEPENDENT = "INDEPENDENT"

RELATION_PRIORITY = {
    EXACT_DUPLICATE: 60,
    CROSS_SOURCE_REPOST: 50,
    DERIVED_SOURCE: 50,
    NEAR_DUPLICATE: 40,
    CONTENT_REUSE: 30,
    TEMPLATE_REUSE: 20,
    INDEPENDENT: 0,
}

DISCARDING_RELATIONS = {
    EXACT_DUPLICATE,
    NEAR_DUPLICATE,
    CROSS_SOURCE_REPOST,
}


@dataclass
class SimilarityBreakdown:
    title_score: float | None = None
    company_score: float | None = None
    city_score: float | None = None
    responsibility_score: float | None = None
    requirement_score: float | None = None
    skill_score: float | None = None
    full_text_score: float | None = None
    responsibility_token_score: float | None = None
    requirement_token_score: float | None = None
    paragraph_order_score: float | None = None
    paragraph_reorder_bonus: float | None = None
    semantic_score: float | None = None
    simhash_distance: int | None = None
    simhash_score: float | None = None
    minhash_score: float | None = None
    structured_score: float | None = None
    fingerprint_score: float | None = None
    structure_score: float | None = None
    identity_score: float | None = None
    duplicate_score: float | None = None
    weighted_copy_ratio: float | None = None
    responsibility_copy_ratio: float | None = None
    requirement_copy_ratio: float | None = None
    rare_sentence_overlap: float | None = None
    template_equal: bool = False
    identity_conflict: bool = False
    conflict_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DuplicateRelation:
    record_id: str
    matched_record_id: str
    entity_kind: str
    relation_type: str
    final_score: float | None
    reason_code: str
    evidence: dict[str, Any]
    primary_record_id: str | None = None
    independence_cluster_id: str | None = None
    probable_direction: str | None = None
    detector_stage: str = "batch"
    detector_version: str = DETECTOR_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def external_duplicate_type(relation_type: str) -> str:
    if relation_type == EXACT_DUPLICATE:
        return "exact_duplicate"
    if relation_type in {NEAR_DUPLICATE, CROSS_SOURCE_REPOST}:
        return "near_duplicate"
    return relation_type.lower()
