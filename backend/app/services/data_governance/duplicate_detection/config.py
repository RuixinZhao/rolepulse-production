from dataclasses import dataclass


@dataclass(frozen=True)
class DuplicateDetectionConfig:
    exact_simhash_distance: int = 2
    exact_minhash_similarity: float = 0.90
    exact_minhash_only_similarity: float = 0.98

    near_simhash_distance: int = 8
    near_minhash_similarity: float = 0.82
    candidate_minhash_floor: float = 0.35

    duplicate_score_threshold: float = 0.88
    possible_duplicate_threshold: float = 0.78
    cross_source_jaccard_threshold: float = 0.82

    sentence_jaccard_threshold: float = 0.85
    sentence_semantic_threshold: float = 0.92
    min_sentence_length: int = 12

    content_reuse_ratio_threshold: float = 0.60
    content_reuse_full_text_floor: float = 0.75
    derived_content_ratio_threshold: float = 0.70

    max_candidates: int = 100
    semantic_enabled: bool = False


DEFAULT_DUPLICATE_CONFIG = DuplicateDetectionConfig()
