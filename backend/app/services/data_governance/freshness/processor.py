from datetime import datetime
from typing import Any

from app.services.data_governance.freshness.config import (
    DEFAULT_FRESHNESS_CONFIG,
    FreshnessConfig,
)
from app.services.data_governance.freshness.service import FreshnessService
from app.services.data_governance.freshness.time_resolver import FreshnessTimeResolver


class FreshnessProcessor:
    """Compatibility facade for 4.1.4 data freshness governance."""

    def __init__(self, config: FreshnessConfig | None = None) -> None:
        self.config = config or DEFAULT_FRESHNESS_CONFIG
        self.service = FreshnessService(self.config)
        self.time_resolver = FreshnessTimeResolver()

    def apply_freshness_rules(
        self,
        record: dict[str, Any],
        analysis_time: datetime | None = None,
    ) -> None:
        result = self.service.apply_to_record(record, analysis_time=analysis_time)
        record["published_at_parsed"] = (
            result.reference_time.isoformat()
            if result.reference_time_source == "published_at" and result.reference_time
            else None
        )

    def quality_score(self, record: dict[str, Any]) -> float:
        completeness_fields = [
            "source_name",
            "company_name",
            "job_title",
            "raw_text",
            "source_url",
        ]
        completeness = sum(bool(record.get(field)) for field in completeness_fields) / len(
            completeness_fields
        )
        parse_confidence = 1.0 if record["responsibilities"] or record["requirements"] else 0.55
        source_reliability = 0.9 if record["source_domain"] else 0.55
        recency = float(record.get("freshness_weight") or self.freshness_weight(record))
        technical_density = min(1.0, len(record["skills"]) / 6)
        duplicate_penalty = 0.2 if record["cleaning_status"] in {"exact_duplicate", "near_duplicate"} else 1
        source_independence = float(record.get("source_independence_weight") or 1)
        score = (
            0.20 * completeness
            + 0.20 * parse_confidence
            + 0.20 * source_reliability
            + 0.15 * recency
            + 0.15 * technical_density
            + 0.05 * duplicate_penalty
            + 0.05 * source_independence
        )
        return round(score, 4)

    def is_expired(
        self,
        record: dict[str, Any],
        analysis_time: datetime | None = None,
    ) -> bool:
        result = self.service.process(record, analysis_time=analysis_time)
        return result.freshness_status == "expired"

    def freshness_weight(
        self,
        record: dict[str, Any],
        analysis_time: datetime | None = None,
    ) -> float:
        return self.service.process(record, analysis_time=analysis_time).freshness_weight

    def age_days(
        self,
        record: dict[str, Any],
        analysis_time: datetime | None = None,
    ) -> int | None:
        return self.service.process(record, analysis_time=analysis_time).age_days

    def validity_days(self, record: dict[str, Any]) -> int:
        source_category = self.service.calculator.source_classifier.classify(record).source_category
        if source_category == "technical_evidence":
            return 730
        if source_category == "standard_policy":
            return 0
        return 365

    def time_window_stats(
        self,
        records: list[dict[str, Any]],
        custom_start: str | None = None,
        custom_end: str | None = None,
        analysis_time: datetime | None = None,
    ) -> dict[str, Any]:
        stats: dict[str, Any] = {}
        for window in ("30d", "90d", "180d", "365d"):
            items = [
                record
                for record in records
                if window in self.service.process(record, analysis_time=analysis_time).matched_windows
            ]
            stats[f"last_{window[:-1]}_days"] = self._window_item(items)

        start = self.parse_date(custom_start or "") if custom_start else None
        end = self.parse_date(custom_end or "") if custom_end else None
        if start or end:
            items = []
            for record in records:
                result = self.service.process(record, analysis_time=analysis_time)
                if self.service.calculator.in_custom_range(
                    result.reference_time,
                    start,
                    end,
                ):
                    items.append(record)
            stats["custom"] = {
                **self._window_item(items),
                "start": custom_start,
                "end": custom_end,
            }
        else:
            stats["custom"] = None
        return stats

    def parse_date(self, value: str) -> datetime | None:
        return self.time_resolver.parse_datetime(value)

    def _window_item(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        valid = sum(1 for record in records if record.get("cleaning_status") == "valid")
        expired = sum(1 for record in records if record.get("freshness_status") == "expired")
        return {
            "raw_count": len(records),
            "valid_count": valid,
            "expired_count": expired,
        }
