from dataclasses import dataclass, field


FreshnessBucket = tuple[int | None, float, str]


@dataclass(frozen=True)
class FreshnessConfig:
    rule_version: str = "freshness_v1"
    jd_buckets: list[FreshnessBucket] = field(
        default_factory=lambda: [
            (30, 1.00, "fresh"),
            (90, 0.85, "fresh"),
            (180, 0.65, "aging"),
            (365, 0.40, "stale"),
            (None, 0.15, "expired"),
        ]
    )
    technical_evidence_buckets: list[FreshnessBucket] = field(
        default_factory=lambda: [
            (90, 1.00, "fresh"),
            (180, 0.85, "fresh"),
            (365, 0.65, "aging"),
            (730, 0.40, "stale"),
            (None, 0.20, "expired"),
        ]
    )
    unknown_time_weight: float = 0.50
    future_tolerance_days: int = 1
    default_source_category: str = "technical_evidence"


DEFAULT_FRESHNESS_CONFIG = FreshnessConfig()
